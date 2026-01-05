"""
Alternative Solar Data Sources for regions without Google Solar API coverage.

Provides data from:
- Global Solar Atlas (Solargis) - High-quality long-term irradiance data (FREE API)
- PVGIS (EU JRC) - Historical solar potential and energy estimates
- Open-Meteo - Real-time and forecast solar radiation
- Google Weather API - Current conditions
"""

import httpx
from typing import Optional
from dataclasses import dataclass
from datetime import datetime


@dataclass
class PVGISResult:
    """Solar potential data from PVGIS."""
    yearly_energy_kwh: float  # kWh/year per 1kW system
    monthly_energy: list[dict]  # Monthly breakdown
    yearly_irradiation_kwh_m2: float  # kWh/m2/year
    optimal_slope: Optional[float] = None
    optimal_azimuth: Optional[float] = None
    data_source: str = "PVGIS-ERA5"


@dataclass
class OpenMeteoSolarResult:
    """Solar radiation data from Open-Meteo."""
    hourly_ghi: list[float]  # Global Horizontal Irradiance W/m²
    hourly_direct: list[float]  # Direct radiation W/m²
    hourly_diffuse: list[float]  # Diffuse radiation W/m²
    sunshine_duration_hours: float  # Hours of sunshine
    peak_radiation_w_m2: float  # Peak radiation
    timestamp: datetime


@dataclass
class WeatherResult:
    """Current weather from Google Weather API."""
    temperature_c: float
    humidity_pct: float
    uv_index: int
    cloud_cover: Optional[str] = None
    is_daytime: bool = True


@dataclass
class GlobalSolarAtlasResult:
    """Solar data from Global Solar Atlas (Solargis).

    High-quality long-term average data for solar resource assessment.
    Free API, no key required.
    """
    annual_ghi_kwh_m2: float  # Global Horizontal Irradiance
    annual_dni_kwh_m2: float  # Direct Normal Irradiance
    annual_dhi_kwh_m2: float  # Diffuse Horizontal Irradiance
    annual_gti_optimal_kwh_m2: float  # Global Tilted Irradiance at optimal tilt
    optimal_tilt_degrees: float  # Optimal panel tilt angle
    pvout_kwh_kwp_year: float  # Expected PV output per kWp installed
    avg_temp_c: float  # Average annual temperature
    elevation_m: float  # Site elevation
    monthly_ghi: list[float]  # Monthly GHI breakdown (12 values)
    monthly_dni: list[float]  # Monthly DNI breakdown (12 values)
    monthly_pvout: list[float]  # Monthly PV output breakdown (12 values)


class AlternativeSolarClient:
    """
    Client for alternative solar data sources.

    Use when Google Solar API doesn't have coverage for a location.
    """

    PVGIS_BASE = "https://re.jrc.ec.europa.eu/api/v5_2"
    OPEN_METEO_BASE = "https://api.open-meteo.com/v1"
    WEATHER_BASE = "https://weather.googleapis.com/v1"
    GLOBAL_SOLAR_ATLAS_BASE = "https://api.globalsolaratlas.info"

    def __init__(self, google_api_key: Optional[str] = None, timeout: float = 30.0):
        self.google_api_key = google_api_key
        self.timeout = timeout

    async def get_pvgis_potential(
        self,
        lat: float,
        lng: float,
        peak_power_kw: float = 1.0,
        system_loss_pct: float = 14.0,
        optimal_angles: bool = True,
    ) -> PVGISResult:
        """
        Get solar potential from PVGIS (EU JRC).

        Provides historical averages based on satellite data (2005-2020).
        Coverage: Global (best for Europe, Africa, Asia, South America).

        Args:
            lat: Latitude
            lng: Longitude
            peak_power_kw: System peak power in kW
            system_loss_pct: System losses percentage
            optimal_angles: Whether to use optimal tilt/azimuth

        Returns:
            PVGISResult with yearly energy estimates
        """
        params = {
            "lat": lat,
            "lon": lng,
            "peakpower": peak_power_kw,
            "loss": system_loss_pct,
            "outputformat": "json",
        }

        if optimal_angles:
            params["optimalangles"] = 1

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(f"{self.PVGIS_BASE}/PVcalc", params=params)
            response.raise_for_status()
            data = response.json()

        outputs = data.get("outputs", {})
        totals = outputs.get("totals", {}).get("fixed", {})
        monthly = outputs.get("monthly", {}).get("fixed", [])

        # Extract optimal angles if calculated
        inputs = data.get("inputs", {})
        mounting = inputs.get("mounting_system", {}).get("fixed", {})

        return PVGISResult(
            yearly_energy_kwh=totals.get("E_y", 0),
            monthly_energy=[
                {
                    "month": m.get("month"),
                    "daily_kwh": m.get("E_d"),
                    "monthly_kwh": m.get("E_m"),
                    "irradiation_kwh_m2": m.get("H(i)_m"),
                }
                for m in monthly
            ],
            yearly_irradiation_kwh_m2=totals.get("H(i)_y", 0),
            optimal_slope=mounting.get("slope", {}).get("value") if mounting.get("slope", {}).get("optimal") else None,
            optimal_azimuth=mounting.get("azimuth", {}).get("value") if mounting.get("azimuth", {}).get("optimal") else None,
            data_source=inputs.get("meteo_data", {}).get("radiation_db", "PVGIS"),
        )

    async def get_open_meteo_radiation(
        self,
        lat: float,
        lng: float,
        forecast_days: int = 7,
    ) -> OpenMeteoSolarResult:
        """
        Get solar radiation forecast from Open-Meteo (free, no API key).

        Provides hourly radiation data for forecasting.
        Coverage: Global.

        Args:
            lat: Latitude
            lng: Longitude
            forecast_days: Number of days to forecast (1-16)

        Returns:
            OpenMeteoSolarResult with hourly radiation data
        """
        params = {
            "latitude": lat,
            "longitude": lng,
            "hourly": "direct_radiation,diffuse_radiation,global_tilted_irradiance",
            "daily": "sunshine_duration",
            "timezone": "auto",
            "forecast_days": min(forecast_days, 16),
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(f"{self.OPEN_METEO_BASE}/forecast", params=params)
            response.raise_for_status()
            data = response.json()

        hourly = data.get("hourly", {})
        daily = data.get("daily", {})

        ghi = hourly.get("global_tilted_irradiance", [])
        direct = hourly.get("direct_radiation", [])
        diffuse = hourly.get("diffuse_radiation", [])
        sunshine = daily.get("sunshine_duration", [0])

        return OpenMeteoSolarResult(
            hourly_ghi=ghi,
            hourly_direct=direct,
            hourly_diffuse=diffuse,
            sunshine_duration_hours=sunshine[0] / 3600 if sunshine else 0,  # Convert seconds to hours
            peak_radiation_w_m2=max(ghi) if ghi else 0,
            timestamp=datetime.utcnow(),
        )

    async def get_weather(self, lat: float, lng: float) -> Optional[WeatherResult]:
        """
        Get current weather from Google Weather API.

        Requires Google API key with Weather API enabled.

        Args:
            lat: Latitude
            lng: Longitude

        Returns:
            WeatherResult or None if API key not configured
        """
        if not self.google_api_key:
            return None

        params = {
            "location.latitude": lat,
            "location.longitude": lng,
            "key": self.google_api_key,
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(
                f"{self.WEATHER_BASE}/currentConditions:lookup",
                params=params
            )
            response.raise_for_status()
            data = response.json()

        return WeatherResult(
            temperature_c=data.get("temperature", {}).get("degrees", 0),
            humidity_pct=data.get("relativeHumidity", 0),
            uv_index=data.get("uvIndex", 0),
            cloud_cover=data.get("weatherCondition", {}).get("description", {}).get("text"),
            is_daytime=data.get("isDaytime", True),
        )

    async def get_global_solar_atlas(
        self,
        lat: float,
        lng: float,
    ) -> GlobalSolarAtlasResult:
        """
        Get solar resource data from Global Solar Atlas (Solargis).

        Free API, no key required. Provides high-quality long-term averages
        based on satellite-derived solar radiation data.

        Coverage: Global (250m resolution for most areas).

        Args:
            lat: Latitude
            lng: Longitude

        Returns:
            GlobalSolarAtlasResult with annual and monthly irradiance data
        """
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(
                f"{self.GLOBAL_SOLAR_ATLAS_BASE}/data/lta",
                params={"loc": f"{lat},{lng}"}
            )
            response.raise_for_status()
            data = response.json()

        annual = data.get("annual", {}).get("data", {})
        monthly = data.get("monthly", {}).get("data", {})

        return GlobalSolarAtlasResult(
            annual_ghi_kwh_m2=annual.get("GHI", 0),
            annual_dni_kwh_m2=annual.get("DNI", 0),
            annual_dhi_kwh_m2=annual.get("DIF", 0),  # DIF = Diffuse
            annual_gti_optimal_kwh_m2=annual.get("GTI_opta", 0),
            optimal_tilt_degrees=annual.get("OPTA", 0),
            pvout_kwh_kwp_year=annual.get("PVOUT_csi", 0),
            avg_temp_c=annual.get("TEMP", 0),
            elevation_m=annual.get("ELE", 0),
            monthly_ghi=monthly.get("GHI", [0] * 12),
            monthly_dni=monthly.get("DNI", [0] * 12),
            monthly_pvout=monthly.get("PVOUT_csi", [0] * 12),
        )

    async def get_combined_solar_data(
        self,
        lat: float,
        lng: float,
        system_capacity_kw: float = 1.0,
    ) -> dict:
        """
        Get comprehensive solar data from all available sources.

        Combines:
        - Global Solar Atlas for high-quality long-term irradiance data
        - PVGIS for historical potential/energy estimates
        - Open-Meteo for current/forecast radiation
        - Weather API for current conditions

        Args:
            lat: Latitude
            lng: Longitude
            system_capacity_kw: System size in kW

        Returns:
            Combined solar data dictionary
        """
        import asyncio

        # Fetch all data concurrently
        gsa_task = self.get_global_solar_atlas(lat, lng)
        pvgis_task = self.get_pvgis_potential(lat, lng, system_capacity_kw)
        meteo_task = self.get_open_meteo_radiation(lat, lng, forecast_days=7)
        weather_task = self.get_weather(lat, lng)

        gsa, pvgis, meteo, weather = await asyncio.gather(
            gsa_task, pvgis_task, meteo_task, weather_task,
            return_exceptions=True
        )

        result = {
            "location": {"latitude": lat, "longitude": lng},
            "system_capacity_kw": system_capacity_kw,
            "data_sources": [],
        }

        # Add Global Solar Atlas data (primary irradiance source)
        if isinstance(gsa, GlobalSolarAtlasResult):
            result["global_solar_atlas"] = {
                "annual_ghi_kwh_m2": gsa.annual_ghi_kwh_m2,
                "annual_dni_kwh_m2": gsa.annual_dni_kwh_m2,
                "annual_dhi_kwh_m2": gsa.annual_dhi_kwh_m2,
                "annual_gti_optimal_kwh_m2": gsa.annual_gti_optimal_kwh_m2,
                "optimal_tilt_degrees": gsa.optimal_tilt_degrees,
                "pvout_kwh_kwp_year": gsa.pvout_kwh_kwp_year,
                "avg_temp_c": gsa.avg_temp_c,
                "elevation_m": gsa.elevation_m,
                "monthly_ghi": gsa.monthly_ghi,
                "monthly_dni": gsa.monthly_dni,
                "monthly_pvout": gsa.monthly_pvout,
                "source": "Global Solar Atlas (Solargis)",
            }
            result["data_sources"].append("Global Solar Atlas")
        elif isinstance(gsa, Exception):
            result["global_solar_atlas_error"] = str(gsa)

        # Add PVGIS data
        if isinstance(pvgis, PVGISResult):
            result["solar_potential"] = {
                "yearly_energy_kwh": pvgis.yearly_energy_kwh,  # Already calculated for system_capacity_kw
                "yearly_irradiation_kwh_m2": pvgis.yearly_irradiation_kwh_m2,
                "monthly_breakdown": pvgis.monthly_energy,
                "optimal_slope_degrees": pvgis.optimal_slope,
                "optimal_azimuth_degrees": pvgis.optimal_azimuth,
                "source": pvgis.data_source,
            }
            result["data_sources"].append("PVGIS")
        elif isinstance(pvgis, Exception):
            result["pvgis_error"] = str(pvgis)

        # Add Open-Meteo data
        if isinstance(meteo, OpenMeteoSolarResult):
            result["radiation_forecast"] = {
                "sunshine_hours_today": meteo.sunshine_duration_hours,
                "peak_radiation_w_m2": meteo.peak_radiation_w_m2,
                "hourly_ghi": meteo.hourly_ghi[:24],  # First 24 hours
                "source": "Open-Meteo",
            }
            result["data_sources"].append("Open-Meteo")
        elif isinstance(meteo, Exception):
            result["open_meteo_error"] = str(meteo)

        # Add Weather data
        if isinstance(weather, WeatherResult):
            result["current_weather"] = {
                "temperature_c": weather.temperature_c,
                "humidity_pct": weather.humidity_pct,
                "uv_index": weather.uv_index,
                "cloud_cover": weather.cloud_cover,
                "is_daytime": weather.is_daytime,
                "source": "Google Weather API",
            }
            result["data_sources"].append("Google Weather")
        elif isinstance(weather, Exception):
            result["weather_error"] = str(weather)

        return result


# Convenience functions
async def get_solar_potential_for_india(
    lat: float,
    lng: float,
    capacity_kw: float = 1.0,
    google_api_key: Optional[str] = None,
) -> dict:
    """
    Get solar potential for locations in India (or other uncovered regions).

    Uses PVGIS + Open-Meteo + Weather API as alternatives to Google Solar API.
    """
    client = AlternativeSolarClient(google_api_key=google_api_key)
    return await client.get_combined_solar_data(lat, lng, capacity_kw)
