/**
 * FastAPI client for Solar Analysis backend.
 */

// Use environment variable for API base, fallback to relative path for proxy setup
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '';
const API_BASE = `${API_BASE_URL}/api/v1`;

export interface Site {
	id: string;
	name: string;
	latitude: number | null;
	longitude: number | null;
	capacity_kw: number | null;
	installation_date: string | null;
	created_at: string | null;
}

export interface SolarPotential {
	site_id: string;
	max_panels_count: number;
	max_sunshine_hours: number;
	roof_area_m2: number;
	optimal_yearly_dc_kwh: number;
	carbon_offset_kg: number;
	panel_configs: PanelConfig[];
	imagery_date: string;
	fetched_at: string;
	expires_at: string;
}

export interface PanelConfig {
	panels_count: number;
	yearly_energy_dc_kwh: number;
	roof_segment_summary: {
		azimuth_degrees: number;
		pitch_degrees: number;
		area_m2: number;
	};
}

export interface ShadeAnalysis {
	site_id: string;
	month: number;
	day: number;
	hourly_shade_pct: Record<number, number>;
	peak_sun_hours: number;
	avg_shade_pct: number;
}

export interface FinancialProjection {
	site_id: string;
	google_yearly_kwh: number;
	actual_yearly_kwh: number;
	performance_ratio: number;
	system_cost_usd: number;
	annual_savings_usd: number;
	payback_years: number;
	roi_20_years_pct: number;
	net_present_value_usd: number;
}

export interface ThermalAnomaly {
	id: string;
	site_id: string;
	inspection_id: string;
	panel_id: string;
	anomaly_type: string;
	severity: 'low' | 'medium' | 'high' | 'critical';
	temperature_delta: number;
	confidence_score: number;
	bbox: { x: number; y: number; width: number; height: number };
	detected_at: string;
}

export interface ForecastData {
	site_id: string;
	timestamp: string;
	predicted_kwh: number;
	actual_kwh?: number;
	weather_conditions: {
		ghi: number;
		temperature: number;
		cloud_cover: number;
	};
}

export interface ClientConfig {
	google_maps_api_key: string;
	features: {
		solar_api_available: boolean;
		alternative_solar_available: boolean;
	};
}

export interface GlobalSolarAtlasData {
	annual_ghi_kwh_m2: number;
	annual_dni_kwh_m2: number;
	annual_dhi_kwh_m2: number;
	annual_gti_optimal_kwh_m2: number;
	optimal_tilt_degrees: number;
	pvout_kwh_kwp_year: number;
	avg_temp_c: number;
	elevation_m: number;
	monthly_ghi: number[];
	monthly_dni: number[];
	monthly_pvout: number[];
}

export interface OpenMeteoForecast {
	hourly_ghi: number[];
	hourly_direct: number[];
	hourly_diffuse: number[];
	peak_radiation_w_m2: number;
	sunshine_hours_today: number;
}

export interface IrradianceData {
	site_id: string;
	site_name: string;
	location: { latitude: number; longitude: number };
	data_sources: string[];
	global_solar_atlas?: GlobalSolarAtlasData;
	global_solar_atlas_error?: string;
	open_meteo_forecast?: OpenMeteoForecast;
	open_meteo_error?: string;
}

export interface ExternalLinks {
	site_id: string;
	site_name: string;
	links: {
		niwe_map: string;
		niwe_embed: string;
		global_solar_atlas: string;
	};
}

class ApiClient {
	private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
		const response = await fetch(`${API_BASE}${endpoint}`, {
			headers: {
				'Content-Type': 'application/json',
				...options.headers
			},
			...options
		});

		if (!response.ok) {
			const error = await response.json().catch(() => ({}));
			throw new Error(error.detail || `API error: ${response.status}`);
		}

		return response.json();
	}

	// Config (fetches API keys from server)
	async getConfig(): Promise<ClientConfig> {
		return this.request('/config');
	}

	// Sites
	async getSites(): Promise<Site[]> {
		return this.request('/sites');
	}

	async getSite(siteId: string): Promise<Site> {
		return this.request(`/sites/${siteId}`);
	}

	// Solar Potential (Google Solar API)
	async getSolarPotential(siteId: string, forceRefresh = false): Promise<SolarPotential> {
		const params = forceRefresh ? '?force_refresh=true' : '';
		return this.request(`/solar-potential/${siteId}${params}`);
	}

	async batchFetchSolarPotential(siteIds: string[]): Promise<Record<string, SolarPotential>> {
		return this.request('/solar-potential/batch-fetch', {
			method: 'POST',
			body: JSON.stringify({ site_ids: siteIds })
		});
	}

	// Shade Analysis
	async getShadeAnalysis(siteId: string, month: number, day: number): Promise<ShadeAnalysis> {
		return this.request(`/shade-analysis/${siteId}?month=${month}&day=${day}`);
	}

	// Financial Projections
	async getFinancialProjection(
		siteId: string,
		electricityRate = 0.08
	): Promise<FinancialProjection> {
		return this.request(`/financial-projection/${siteId}?electricity_rate=${electricityRate}`);
	}

	// Thermal Anomalies
	async getThermalAnomalies(siteId: string): Promise<ThermalAnomaly[]> {
		return this.request(`/sites/${siteId}/anomalies`);
	}

	async getLatestInspection(siteId: string): Promise<{ id: string; date: string; anomaly_count: number }> {
		return this.request(`/sites/${siteId}/inspections/latest`);
	}

	// Forecasts
	async getForecast(siteId: string, days = 7): Promise<ForecastData[]> {
		return this.request(`/sites/${siteId}/forecast?days=${days}`);
	}

	async getHistoricalProduction(
		siteId: string,
		startDate: string,
		endDate: string
	): Promise<{ date: string; kwh: number }[]> {
		return this.request(`/sites/${siteId}/production?start=${startDate}&end=${endDate}`);
	}

	// Discrepancies
	async getDiscrepancies(siteId: string): Promise<
		{ date: string; expected_kwh: number; actual_kwh: number; deviation_pct: number }[]
	> {
		return this.request(`/sites/${siteId}/discrepancies`);
	}

	// Irradiance Data (Global Solar Atlas + Open-Meteo)
	async getIrradiance(siteId: string): Promise<IrradianceData> {
		return this.request(`/irradiance/${siteId}`);
	}

	// External Resource Links (NIWE, Global Solar Atlas)
	async getExternalLinks(siteId: string): Promise<ExternalLinks> {
		return this.request(`/external-links/${siteId}`);
	}
}

export const api = new ApiClient();
