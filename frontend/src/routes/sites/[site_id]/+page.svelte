<script lang="ts">
	import { onMount, onDestroy } from 'svelte';
	import { page } from '$app/stores';
	import { api } from '$api/client';
	import {
		currentSite,
		currentSiteId,
		solarPotential,
		solarPotentialLoading,
		solarPotentialError,
		thermalAnomalies,
		mapCenter,
		mapZoom,
		showSolarOverlay,
		showShadeOverlay,
		showAnomalyMarkers,
		activeTab,
		googleMapsApiKey
	} from '$stores';
	import type { Site, SolarPotential, ThermalAnomaly, IrradianceData, ExternalLinks } from '$api/client';

	const BASE_URL = import.meta.env.VITE_BASE_URL || '';

	import Map from '$components/Map.svelte';
	import SolarPanelOverlay from '$components/SolarPanelOverlay.svelte';
	import ThermalAnomalyMarkers from '$components/ThermalAnomalyMarkers.svelte';
	import FinancialChart from '$components/FinancialChart.svelte';
	import NIWEMapEmbed from '$components/NIWEMapEmbed.svelte';

	let map: google.maps.Map | null = null;
	let loading = true;
	let error: string | null = null;

	// Irradiance data from Global Solar Atlas + Open-Meteo
	let irradianceData: IrradianceData | null = null;
	let irradianceLoading = false;
	let irradianceError: string | null = null;

	// External links (NIWE, Global Solar Atlas)
	let externalLinks: ExternalLinks | null = null;

	$: siteId = $page.params.site_id;

	onMount(async () => {
		currentSiteId.set(siteId);
		await loadSiteData();
	});

	onDestroy(() => {
		currentSite.set(null);
		currentSiteId.set(null);
		solarPotential.set(null);
		thermalAnomalies.set([]);
	});

	async function loadSiteData() {
		loading = true;
		error = null;
		solarPotentialLoading.set(true);
		irradianceLoading = true;

		try {
			// Load all data in parallel for better performance
			const [site, potential, anomalies, irradiance, links] = await Promise.allSettled([
				api.getSite(siteId),
				api.getSolarPotential(siteId),
				api.getThermalAnomalies(siteId),
				api.getIrradiance(siteId),
				api.getExternalLinks(siteId)
			]);

			// Handle site data (required)
			if (site.status === 'fulfilled') {
				currentSite.set(site.value);
				if (site.value.latitude && site.value.longitude) {
					mapCenter.set({ lat: site.value.latitude, lng: site.value.longitude });
				}
			} else {
				error = site.reason instanceof Error ? site.reason.message : 'Failed to load site';
				return;
			}

			// Handle solar potential (optional)
			if (potential.status === 'fulfilled') {
				solarPotential.set(potential.value);
			} else {
				solarPotentialError.set(
					potential.reason instanceof Error ? potential.reason.message : 'Failed to load solar potential'
				);
			}

			// Handle thermal anomalies (optional)
			if (anomalies.status === 'fulfilled') {
				thermalAnomalies.set(anomalies.value);
			}

			// Handle irradiance data (optional)
			if (irradiance.status === 'fulfilled') {
				irradianceData = irradiance.value;
			} else {
				irradianceError = irradiance.reason instanceof Error
					? irradiance.reason.message
					: 'Failed to load irradiance data';
			}

			// Handle external links (optional)
			if (links.status === 'fulfilled') {
				externalLinks = links.value;
			}
		} catch (e) {
			error = e instanceof Error ? e.message : 'Failed to load site data';
		} finally {
			loading = false;
			solarPotentialLoading.set(false);
			irradianceLoading = false;
		}
	}

	function handleMapReady(event: CustomEvent<google.maps.Map>) {
		map = event.detail;
	}

	function formatNumber(n: number | null | undefined, decimals = 0): string {
		if (n == null) return '-';
		return n.toLocaleString('en-US', { maximumFractionDigits: decimals });
	}

	function getSeverityColor(severity: string): string {
		switch (severity) {
			case 'critical': return 'text-red-600 bg-red-100';
			case 'high': return 'text-orange-600 bg-orange-100';
			case 'medium': return 'text-yellow-600 bg-yellow-100';
			default: return 'text-blue-600 bg-blue-100';
		}
	}
</script>

<svelte:head>
	<title>{$currentSite?.name || 'Site'} | Solar Analysis</title>
</svelte:head>

{#if loading}
	<div class="flex justify-center items-center h-screen">
		<div class="animate-spin rounded-full h-12 w-12 border-b-2 border-solar-500"></div>
	</div>
{:else if error}
	<div class="max-w-2xl mx-auto mt-12 px-4">
		<div class="card border-red-200 bg-red-50">
			<div class="flex items-center gap-3">
				<svg class="w-6 h-6 text-red-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
					<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/>
				</svg>
				<div>
					<div class="font-medium text-red-800">Error loading site</div>
					<div class="text-sm text-red-600">{error}</div>
				</div>
			</div>
			<a href="{BASE_URL}/" class="mt-4 btn btn-secondary">Back to sites</a>
		</div>
	</div>
{:else if $currentSite}
	<div class="flex h-[calc(100vh-64px)]">
		<!-- Sidebar -->
		<div class="w-96 bg-white border-r border-gray-200 overflow-y-auto">
			<!-- Site header -->
			<div class="p-6 border-b border-gray-200">
				<a href="{BASE_URL}/" class="text-sm text-gray-500 hover:text-gray-700 flex items-center gap-1 mb-2">
					<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
						<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/>
					</svg>
					Back to sites
				</a>
				<h1 class="text-xl font-bold text-gray-900">{$currentSite.name}</h1>
				<p class="text-sm text-gray-500 mt-1">
					{#if $currentSite.latitude && $currentSite.longitude}
						{$currentSite.latitude.toFixed(4)}°N, {$currentSite.longitude.toFixed(4)}°E
					{:else}
						Location not set
					{/if}
				</p>
			</div>

			<!-- Tabs -->
			<div class="flex border-b border-gray-200">
				{#each ['overview', 'solar', 'thermal', 'financial'] as tab}
					<button
						class="flex-1 py-3 text-sm font-medium border-b-2 transition-colors
							{$activeTab === tab
								? 'text-solar-600 border-solar-500'
								: 'text-gray-500 border-transparent hover:text-gray-700'}"
						on:click={() => activeTab.set(tab)}
					>
						{tab.charAt(0).toUpperCase() + tab.slice(1)}
					</button>
				{/each}
			</div>

			<!-- Tab content -->
			<div class="p-6">
				{#if $activeTab === 'overview'}
					<!-- Overview tab -->
					<div class="space-y-6">
						<!-- Quick stats -->
						<div class="grid grid-cols-2 gap-4">
							<div class="bg-gray-50 rounded-lg p-4">
								<div class="text-xs text-gray-500 uppercase tracking-wide">Capacity</div>
								<div class="text-xl font-bold text-gray-900">{$currentSite.capacity_kw || 'N/A'} kW</div>
							</div>
							<div class="bg-gray-50 rounded-lg p-4">
								<div class="text-xs text-gray-500 uppercase tracking-wide">Max Panels</div>
								<div class="text-xl font-bold text-gray-900">
									{formatNumber($solarPotential?.max_panels_count)}
								</div>
							</div>
							<div class="bg-gray-50 rounded-lg p-4">
								<div class="text-xs text-gray-500 uppercase tracking-wide">Solar Potential</div>
								<div class="text-xl font-bold text-gray-900">
									{formatNumber($solarPotential?.optimal_yearly_dc_kwh)} kWh/yr
								</div>
							</div>
							<div class="bg-gray-50 rounded-lg p-4">
								<div class="text-xs text-gray-500 uppercase tracking-wide">Anomalies</div>
								<div class="text-xl font-bold {$thermalAnomalies.length > 0 ? 'text-orange-600' : 'text-gray-900'}">
									{$thermalAnomalies.length}
								</div>
							</div>
						</div>

						<!-- Irradiance stats from Global Solar Atlas -->
						{#if irradianceData?.global_solar_atlas}
							<div>
								<h3 class="text-sm font-medium text-gray-700 mb-3">Solar Irradiance (Global Solar Atlas)</h3>
								<div class="grid grid-cols-2 gap-3">
									<div class="bg-amber-50 rounded-lg p-3 border border-amber-100">
										<div class="text-xs text-amber-700 uppercase tracking-wide">Annual GHI</div>
										<div class="text-lg font-bold text-amber-900">
											{formatNumber(irradianceData.global_solar_atlas.annual_ghi_kwh_m2)} kWh/m²
										</div>
									</div>
									<div class="bg-amber-50 rounded-lg p-3 border border-amber-100">
										<div class="text-xs text-amber-700 uppercase tracking-wide">PV Output</div>
										<div class="text-lg font-bold text-amber-900">
											{formatNumber(irradianceData.global_solar_atlas.pvout_kwh_kwp_year)} kWh/kWp/yr
										</div>
									</div>
									<div class="bg-amber-50 rounded-lg p-3 border border-amber-100">
										<div class="text-xs text-amber-700 uppercase tracking-wide">Optimal Tilt</div>
										<div class="text-lg font-bold text-amber-900">
											{formatNumber(irradianceData.global_solar_atlas.optimal_tilt_degrees, 1)}°
										</div>
									</div>
									<div class="bg-amber-50 rounded-lg p-3 border border-amber-100">
										<div class="text-xs text-amber-700 uppercase tracking-wide">Avg Temp</div>
										<div class="text-lg font-bold text-amber-900">
											{formatNumber(irradianceData.global_solar_atlas.avg_temp_c, 1)}°C
										</div>
									</div>
								</div>
							</div>
						{:else if irradianceLoading}
							<div class="flex items-center gap-2 text-sm text-gray-500">
								<div class="animate-spin rounded-full h-4 w-4 border-b-2 border-solar-500"></div>
								Loading irradiance data...
							</div>
						{/if}

						<!-- Map controls -->
						<div>
							<h3 class="text-sm font-medium text-gray-700 mb-3">Map Layers</h3>
							<div class="space-y-2">
								<label class="flex items-center gap-2 cursor-pointer">
									<input type="checkbox" bind:checked={$showSolarOverlay} class="rounded text-solar-500">
									<span class="text-sm text-gray-700">Solar panel overlay</span>
								</label>
								<label class="flex items-center gap-2 cursor-pointer">
									<input type="checkbox" bind:checked={$showShadeOverlay} class="rounded text-solar-500">
									<span class="text-sm text-gray-700">Shade visualization</span>
								</label>
								<label class="flex items-center gap-2 cursor-pointer">
									<input type="checkbox" bind:checked={$showAnomalyMarkers} class="rounded text-solar-500">
									<span class="text-sm text-gray-700">Thermal anomaly markers</span>
								</label>
							</div>
						</div>
					</div>

				{:else if $activeTab === 'solar'}
					<!-- Solar potential tab -->
					{#if $solarPotentialLoading}
						<div class="flex justify-center py-8">
							<div class="animate-spin rounded-full h-8 w-8 border-b-2 border-solar-500"></div>
						</div>
					{:else if $solarPotentialError}
						<div class="bg-yellow-50 border border-yellow-200 rounded-lg p-4">
							<p class="text-sm text-yellow-800">{$solarPotentialError}</p>
							<button class="mt-2 text-sm text-yellow-600 hover:text-yellow-800" on:click={() => loadSiteData()}>
								Retry
							</button>
						</div>
					{:else if $solarPotential}
						<div class="space-y-6">
							<div>
								<h3 class="text-sm font-medium text-gray-700 mb-3">Google Solar API Data</h3>
								<dl class="space-y-3">
									<div class="flex justify-between">
										<dt class="text-sm text-gray-500">Max Sunshine Hours</dt>
										<dd class="text-sm font-medium text-gray-900">
											{formatNumber($solarPotential.max_sunshine_hours, 1)} hrs/yr
										</dd>
									</div>
									<div class="flex justify-between">
										<dt class="text-sm text-gray-500">Roof Area</dt>
										<dd class="text-sm font-medium text-gray-900">
											{formatNumber($solarPotential.roof_area_m2, 1)} m²
										</dd>
									</div>
									<div class="flex justify-between">
										<dt class="text-sm text-gray-500">Optimal Yearly DC</dt>
										<dd class="text-sm font-medium text-gray-900">
											{formatNumber($solarPotential.optimal_yearly_dc_kwh)} kWh
										</dd>
									</div>
									<div class="flex justify-between">
										<dt class="text-sm text-gray-500">Carbon Offset</dt>
										<dd class="text-sm font-medium text-green-600">
											{formatNumber($solarPotential.carbon_offset_kg)} kg CO₂/yr
										</dd>
									</div>
								</dl>
							</div>

							{#if $solarPotential.panel_configs?.length > 0}
								<div>
									<h3 class="text-sm font-medium text-gray-700 mb-3">Panel Configurations</h3>
									<div class="space-y-2">
										{#each $solarPotential.panel_configs.slice(0, 3) as config, i}
											<div class="bg-gray-50 rounded-lg p-3 text-sm">
												<div class="font-medium text-gray-900">
													{config.panels_count} panels → {formatNumber(config.yearly_energy_dc_kwh)} kWh/yr
												</div>
												{#if config.roof_segment_summary}
													<div class="text-xs text-gray-500 mt-1">
														Azimuth: {config.roof_segment_summary.azimuth_degrees}° |
														Pitch: {config.roof_segment_summary.pitch_degrees}°
													</div>
												{/if}
											</div>
										{/each}
									</div>
								</div>
							{/if}

							<div class="text-xs text-gray-400">
								Data fetched: {new Date($solarPotential.fetched_at).toLocaleDateString()}
							</div>
						</div>
					{/if}

					<!-- Global Solar Atlas Data -->
					{#if irradianceData?.global_solar_atlas}
						<div class="space-y-6 mt-6 pt-6 border-t border-gray-200">
							<div>
								<h3 class="text-sm font-medium text-gray-700 mb-3">Global Solar Atlas (Long-term Averages)</h3>
								<dl class="space-y-3">
									<div class="flex justify-between">
										<dt class="text-sm text-gray-500">Annual GHI</dt>
										<dd class="text-sm font-medium text-gray-900">
											{formatNumber(irradianceData.global_solar_atlas.annual_ghi_kwh_m2)} kWh/m²
										</dd>
									</div>
									<div class="flex justify-between">
										<dt class="text-sm text-gray-500">Annual DNI</dt>
										<dd class="text-sm font-medium text-gray-900">
											{formatNumber(irradianceData.global_solar_atlas.annual_dni_kwh_m2)} kWh/m²
										</dd>
									</div>
									<div class="flex justify-between">
										<dt class="text-sm text-gray-500">Annual DHI</dt>
										<dd class="text-sm font-medium text-gray-900">
											{formatNumber(irradianceData.global_solar_atlas.annual_dhi_kwh_m2)} kWh/m²
										</dd>
									</div>
									<div class="flex justify-between">
										<dt class="text-sm text-gray-500">GTI (Optimal Tilt)</dt>
										<dd class="text-sm font-medium text-gray-900">
											{formatNumber(irradianceData.global_solar_atlas.annual_gti_optimal_kwh_m2)} kWh/m²
										</dd>
									</div>
									<div class="flex justify-between">
										<dt class="text-sm text-gray-500">Expected PV Output</dt>
										<dd class="text-sm font-medium text-amber-600">
											{formatNumber(irradianceData.global_solar_atlas.pvout_kwh_kwp_year)} kWh/kWp/yr
										</dd>
									</div>
									<div class="flex justify-between">
										<dt class="text-sm text-gray-500">Optimal Tilt Angle</dt>
										<dd class="text-sm font-medium text-gray-900">
											{formatNumber(irradianceData.global_solar_atlas.optimal_tilt_degrees, 1)}°
										</dd>
									</div>
									<div class="flex justify-between">
										<dt class="text-sm text-gray-500">Elevation</dt>
										<dd class="text-sm font-medium text-gray-900">
											{formatNumber(irradianceData.global_solar_atlas.elevation_m)} m
										</dd>
									</div>
								</dl>
							</div>

							<!-- Monthly GHI Chart (simple bar visualization) -->
							{#if irradianceData.global_solar_atlas.monthly_ghi?.length === 12}
								<div>
									<h4 class="text-xs font-medium text-gray-600 mb-2">Monthly GHI (kWh/m²)</h4>
									<div class="flex items-end gap-1 h-24">
										{#each irradianceData.global_solar_atlas.monthly_ghi as ghi, i}
											{@const maxGhi = Math.max(...irradianceData.global_solar_atlas.monthly_ghi)}
											{@const heightPct = (ghi / maxGhi) * 100}
											<div class="flex-1 flex flex-col items-center">
												<div
													class="w-full bg-amber-400 rounded-t"
													style="height: {heightPct}%"
													title="{['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][i]}: {ghi.toFixed(0)} kWh/m²"
												></div>
												<div class="text-[10px] text-gray-400 mt-1">
													{['J','F','M','A','M','J','J','A','S','O','N','D'][i]}
												</div>
											</div>
										{/each}
									</div>
								</div>
							{/if}
						</div>
					{:else if irradianceLoading}
						<div class="flex justify-center py-4">
							<div class="animate-spin rounded-full h-6 w-6 border-b-2 border-amber-500"></div>
						</div>
					{:else if irradianceError}
						<div class="text-sm text-gray-500 py-4">
							Could not load irradiance data: {irradianceError}
						</div>
					{/if}

					<!-- Open-Meteo Real-time Forecast -->
					{#if irradianceData?.open_meteo_forecast}
						<div class="mt-6 pt-6 border-t border-gray-200">
							<h3 class="text-sm font-medium text-gray-700 mb-3">Today's Forecast (Open-Meteo)</h3>
							<div class="grid grid-cols-2 gap-3">
								<div class="bg-blue-50 rounded-lg p-3">
									<div class="text-xs text-blue-600">Peak Radiation</div>
									<div class="text-lg font-bold text-blue-900">
										{formatNumber(irradianceData.open_meteo_forecast.peak_radiation_w_m2)} W/m²
									</div>
								</div>
								<div class="bg-blue-50 rounded-lg p-3">
									<div class="text-xs text-blue-600">Sunshine Hours</div>
									<div class="text-lg font-bold text-blue-900">
										{formatNumber(irradianceData.open_meteo_forecast.sunshine_hours_today, 1)} hrs
									</div>
								</div>
							</div>
						</div>
					{/if}

					<!-- NIWE Map Embed -->
					{#if $currentSite?.latitude && $currentSite?.longitude}
						<div class="mt-6 pt-6 border-t border-gray-200">
							<h3 class="text-sm font-medium text-gray-700 mb-3">NIWE Solar Resource Map</h3>
							<NIWEMapEmbed lat={$currentSite.latitude} lng={$currentSite.longitude} height={300} />
						</div>
					{/if}

					<!-- External Links -->
					{#if externalLinks}
						<div class="mt-6 pt-6 border-t border-gray-200">
							<h3 class="text-sm font-medium text-gray-700 mb-3">External Resources</h3>
							<div class="flex flex-wrap gap-2">
								<a
									href={externalLinks.links.global_solar_atlas}
									target="_blank"
									rel="noopener noreferrer"
									class="inline-flex items-center gap-2 px-3 py-2 bg-amber-100 text-amber-800 rounded-lg text-sm hover:bg-amber-200 transition-colors"
								>
									<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
										<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"/>
									</svg>
									Global Solar Atlas
								</a>
								<a
									href={externalLinks.links.niwe_map}
									target="_blank"
									rel="noopener noreferrer"
									class="inline-flex items-center gap-2 px-3 py-2 bg-green-100 text-green-800 rounded-lg text-sm hover:bg-green-200 transition-colors"
								>
									<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
										<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"/>
									</svg>
									NIWE Resource Portal
								</a>
							</div>
						</div>
					{/if}

				{:else if $activeTab === 'thermal'}
					<!-- Thermal anomalies tab -->
					{#if $thermalAnomalies.length === 0}
						<div class="text-center py-8 text-gray-500">
							<svg class="mx-auto h-12 w-12 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
								<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"/>
							</svg>
							<p class="mt-2">No thermal anomalies detected</p>
						</div>
					{:else}
						<div class="space-y-3">
							{#each $thermalAnomalies as anomaly (anomaly.id)}
								<div class="bg-gray-50 rounded-lg p-4">
									<div class="flex justify-between items-start">
										<div>
											<div class="font-medium text-gray-900">{anomaly.anomaly_type}</div>
											<div class="text-xs text-gray-500 mt-1">Panel: {anomaly.panel_id}</div>
										</div>
										<span class="badge {getSeverityColor(anomaly.severity)}">
											{anomaly.severity}
										</span>
									</div>
									<div class="mt-2 text-sm text-gray-600">
										<span>ΔT: {anomaly.temperature_delta.toFixed(1)}°C</span>
										<span class="mx-2">|</span>
										<span>Confidence: {(anomaly.confidence_score * 100).toFixed(0)}%</span>
									</div>
								</div>
							{/each}
						</div>
					{/if}

				{:else if $activeTab === 'financial'}
					<!-- Financial tab -->
					<FinancialChart siteId={siteId} />
				{/if}
			</div>
		</div>

		<!-- Map area -->
		<div class="flex-1 relative">
			{#if $googleMapsApiKey}
				<Map
					apiKey={$googleMapsApiKey}
					center={$mapCenter}
					zoom={$mapZoom}
					on:ready={handleMapReady}
				>
					{#if $showSolarOverlay && $solarPotential && map}
						<SolarPanelOverlay {map} solarPotential={$solarPotential} />
					{/if}
					{#if $showAnomalyMarkers && $thermalAnomalies.length > 0 && map}
						<ThermalAnomalyMarkers {map} anomalies={$thermalAnomalies} />
					{/if}
				</Map>
			{:else}
				<div class="flex items-center justify-center h-full bg-gray-100">
					<div class="text-center">
						<svg class="mx-auto h-16 w-16 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
							<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 20l-5.447-2.724A1 1 0 013 16.382V5.618a1 1 0 011.447-.894L9 7m0 13l6-3m-6 3V7m6 10l4.553 2.276A1 1 0 0021 18.382V7.618a1 1 0 00-.553-.894L15 4m0 13V4m0 0L9 7"/>
						</svg>
						<p class="mt-4 text-gray-500">Google Maps API key not configured</p>
						<p class="text-sm text-gray-400 mt-1">Set VITE_GOOGLE_MAPS_API_KEY in your environment</p>
					</div>
				</div>
			{/if}
		</div>
	</div>
{/if}
