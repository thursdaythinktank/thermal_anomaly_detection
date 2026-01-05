import { writable, derived } from 'svelte/store';
import type { Site, SolarPotential, ShadeAnalysis, ThermalAnomaly } from '$api/client';

// Current site selection
export const currentSiteId = writable<string | null>(null);
export const currentSite = writable<Site | null>(null);

// Sites list
export const sites = writable<Site[]>([]);
export const sitesLoading = writable(false);
export const sitesError = writable<string | null>(null);

// Solar potential data
export const solarPotential = writable<SolarPotential | null>(null);
export const solarPotentialLoading = writable(false);
export const solarPotentialError = writable<string | null>(null);

// Shade analysis data
export const shadeAnalysis = writable<ShadeAnalysis | null>(null);
export const shadeAnalysisLoading = writable(false);

// Thermal anomalies
export const thermalAnomalies = writable<ThermalAnomaly[]>([]);
export const thermalAnomaliesLoading = writable(false);

// Map state
export const mapCenter = writable<{ lat: number; lng: number }>({ lat: 11.0168, lng: 76.9558 });
export const mapZoom = writable(19);
export const showSolarOverlay = writable(true);
export const showShadeOverlay = writable(false);
export const showAnomalyMarkers = writable(true);

// Derived stores
export const hasSolarData = derived(solarPotential, ($sp) => $sp !== null);

export const siteStats = derived(
	[currentSite, solarPotential, thermalAnomalies],
	([$site, $solar, $anomalies]) => {
		if (!$site) return null;

		return {
			name: $site.name,
			capacity: $site.capacity_kw,
			solarPotential: $solar?.optimal_yearly_dc_kwh ?? null,
			maxPanels: $solar?.max_panels_count ?? null,
			anomalyCount: $anomalies.length,
			criticalAnomalies: $anomalies.filter((a) => a.severity === 'critical').length
		};
	}
);

// Google Maps API key (loaded from environment)
export const googleMapsApiKey = writable<string>('');

// UI state
export const sidebarOpen = writable(true);
export const activeTab = writable<'overview' | 'solar' | 'shade' | 'thermal' | 'financial'>('overview');
