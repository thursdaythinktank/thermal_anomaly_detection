<script lang="ts">
	import { onMount, onDestroy } from 'svelte';
	import { api, type ShadeAnalysis } from '$api/client';
	import { mapCenter } from '$stores';

	export let map: google.maps.Map;
	export let siteId: string;

	let shadeData: ShadeAnalysis | null = null;
	let selectedHour = 12;
	let selectedMonth = new Date().getMonth() + 1;
	let selectedDay = 15;
	let loading = false;

	let shadeOverlay: google.maps.GroundOverlay | null = null;
	let shadeRectangle: google.maps.Rectangle | null = null;

	const HOURS = Array.from({ length: 24 }, (_, i) => i);
	const MONTHS = [
		'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
		'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'
	];

	onMount(() => {
		loadShadeData();
	});

	onDestroy(() => {
		clearOverlay();
	});

	function clearOverlay() {
		if (shadeOverlay) {
			shadeOverlay.setMap(null);
			shadeOverlay = null;
		}
		if (shadeRectangle) {
			shadeRectangle.setMap(null);
			shadeRectangle = null;
		}
	}

	async function loadShadeData() {
		loading = true;
		try {
			shadeData = await api.getShadeAnalysis(siteId, selectedMonth, selectedDay);
			updateVisualization();
		} catch (e) {
			console.error('Failed to load shade data:', e);
		} finally {
			loading = false;
		}
	}

	function updateVisualization() {
		clearOverlay();

		if (!shadeData) return;

		const shadePct = shadeData.hourly_shade_pct[selectedHour] ?? 0;
		const center = $mapCenter;

		// Create a semi-transparent rectangle to show shade
		// Darker = more shade
		const opacity = shadePct / 100 * 0.7; // Max 70% opacity

		const bounds = {
			north: center.lat + 0.0002,
			south: center.lat - 0.0002,
			east: center.lng + 0.0003,
			west: center.lng - 0.0003
		};

		shadeRectangle = new google.maps.Rectangle({
			bounds,
			map,
			strokeColor: '#333333',
			strokeOpacity: 0.5,
			strokeWeight: 1,
			fillColor: '#000000',
			fillOpacity: opacity
		});
	}

	function getShadeColor(pct: number): string {
		if (pct < 10) return '#22c55e'; // Green - minimal shade
		if (pct < 30) return '#84cc16'; // Light green
		if (pct < 50) return '#eab308'; // Yellow
		if (pct < 70) return '#f97316'; // Orange
		return '#ef4444'; // Red - heavy shade
	}

	$: if (map && shadeData && selectedHour !== undefined) {
		updateVisualization();
	}

	$: if (selectedMonth || selectedDay) {
		loadShadeData();
	}
</script>

<div class="space-y-4">
	<!-- Date selector -->
	<div class="grid grid-cols-2 gap-3">
		<div>
			<label for="shade-month-select" class="block text-xs text-gray-500 mb-1">Month</label>
			<select
				id="shade-month-select"
				bind:value={selectedMonth}
				class="w-full px-2 py-1.5 text-sm border border-gray-300 rounded-md"
			>
				{#each MONTHS as month, i}
					<option value={i + 1}>{month}</option>
				{/each}
			</select>
		</div>
		<div>
			<label for="shade-day-select" class="block text-xs text-gray-500 mb-1">Day</label>
			<select
				id="shade-day-select"
				bind:value={selectedDay}
				class="w-full px-2 py-1.5 text-sm border border-gray-300 rounded-md"
			>
				{#each Array.from({ length: 28 }, (_, i) => i + 1) as day}
					<option value={day}>{day}</option>
				{/each}
			</select>
		</div>
	</div>

	<!-- Hour slider -->
	<div>
		<div class="flex justify-between items-center mb-2">
			<label for="shade-hour-slider" class="text-xs text-gray-500">Time of Day</label>
			<span class="text-sm font-medium text-gray-900" aria-live="polite">
				{selectedHour.toString().padStart(2, '0')}:00
			</span>
		</div>
		<input
			id="shade-hour-slider"
			type="range"
			bind:value={selectedHour}
			min="0"
			max="23"
			aria-valuemin="0"
			aria-valuemax="23"
			aria-valuenow={selectedHour}
			aria-valuetext="{selectedHour.toString().padStart(2, '0')}:00"
			class="w-full h-2 bg-gray-200 rounded-lg appearance-none cursor-pointer"
		/>
		<div class="flex justify-between text-xs text-gray-400 mt-1" aria-hidden="true">
			<span>00:00</span>
			<span>12:00</span>
			<span>23:00</span>
		</div>
	</div>

	<!-- Shade info -->
	{#if loading}
		<div class="text-center py-4">
			<div class="animate-spin rounded-full h-6 w-6 border-b-2 border-solar-500 mx-auto"></div>
		</div>
	{:else if shadeData}
		{@const currentShade = shadeData.hourly_shade_pct[selectedHour] ?? 0}
		<div class="bg-gray-50 rounded-lg p-4">
			<div class="flex justify-between items-center mb-3">
				<span class="text-sm text-gray-600">Shade at {selectedHour}:00</span>
				<span
					class="text-lg font-bold"
					style="color: {getShadeColor(currentShade)}"
				>
					{currentShade.toFixed(1)}%
				</span>
			</div>

			<div class="h-3 bg-gray-200 rounded-full overflow-hidden">
				<div
					class="h-full rounded-full transition-all duration-300"
					style="width: {currentShade}%; background-color: {getShadeColor(currentShade)}"
				></div>
			</div>

			<div class="mt-3 grid grid-cols-2 gap-3 text-sm">
				<div>
					<span class="text-gray-500">Peak Sun Hours</span>
					<div class="font-medium text-gray-900">{shadeData.peak_sun_hours.toFixed(1)} hrs</div>
				</div>
				<div>
					<span class="text-gray-500">Avg Daylight Shade</span>
					<div class="font-medium text-gray-900">{shadeData.avg_shade_pct.toFixed(1)}%</div>
				</div>
			</div>
		</div>

		<!-- Hourly chart -->
		<div>
			<h4 class="text-xs text-gray-500 uppercase tracking-wide mb-2">Hourly Shade Pattern</h4>
			<div class="flex items-end gap-0.5 h-16">
				{#each HOURS as hour}
					{@const pct = shadeData.hourly_shade_pct[hour] ?? 0}
					<button
						class="flex-1 rounded-t transition-all hover:opacity-80"
						style="height: {Math.max(pct, 2)}%; background-color: {getShadeColor(pct)}"
						title="{hour}:00 - {pct.toFixed(1)}% shade"
						on:click={() => selectedHour = hour}
						class:ring-2={hour === selectedHour}
						class:ring-solar-500={hour === selectedHour}
					></button>
				{/each}
			</div>
			<div class="flex justify-between text-xs text-gray-400 mt-1">
				<span>0h</span>
				<span>6h</span>
				<span>12h</span>
				<span>18h</span>
				<span>23h</span>
			</div>
		</div>
	{:else}
		<div class="text-center py-4 text-gray-500 text-sm">
			No shade data available
		</div>
	{/if}
</div>
