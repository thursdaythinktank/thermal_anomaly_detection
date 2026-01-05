"""
Pydantic models for Google Solar API responses.

Based on: https://developers.google.com/maps/documentation/solar/reference/rest
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class LatLng(BaseModel):
    """Geographic coordinates."""
    latitude: float
    longitude: float


class Date(BaseModel):
    """Calendar date."""
    year: int
    month: int
    day: int


class LatLngBox(BaseModel):
    """Bounding box defined by SW and NE corners."""
    sw: LatLng
    ne: LatLng


class SizeAndSunshineStats(BaseModel):
    """Statistics for roof area and sunshine."""
    area_meters2: float = Field(alias="areaMeters2")
    sunshine_quantiles: List[float] = Field(default_factory=list, alias="sunshineQuantiles")
    ground_area_meters2: Optional[float] = Field(None, alias="groundAreaMeters2")

    class Config:
        populate_by_name = True


class RoofSegmentStats(BaseModel):
    """Statistics about a roof segment."""
    pitch_degrees: Optional[float] = Field(None, alias="pitchDegrees")
    azimuth_degrees: Optional[float] = Field(None, alias="azimuthDegrees")
    stats: Optional[SizeAndSunshineStats] = None
    center: Optional[LatLng] = None
    bounding_box: Optional[LatLngBox] = Field(None, alias="boundingBox")
    plane_height_at_center_meters: Optional[float] = Field(None, alias="planeHeightAtCenterMeters")

    class Config:
        populate_by_name = True


class SolarPanelConfig(BaseModel):
    """Configuration of solar panels on a roof."""
    panels_count: int = Field(alias="panelsCount")
    yearly_energy_dc_kwh: float = Field(alias="yearlyEnergyDcKwh")
    roof_segment_summaries: Optional[List[Dict[str, Any]]] = Field(
        default_factory=list, alias="roofSegmentSummaries"
    )

    class Config:
        populate_by_name = True


class FinancialDetails(BaseModel):
    """Financial analysis details."""
    initial_ac_kwh_per_year: Optional[float] = Field(None, alias="initialAcKwhPerYear")
    remaining_lifetime_utility_bill: Optional[Dict[str, Any]] = Field(
        None, alias="remainingLifetimeUtilityBill"
    )
    federal_incentive: Optional[Dict[str, Any]] = Field(None, alias="federalIncentive")
    state_incentive: Optional[Dict[str, Any]] = Field(None, alias="stateIncentive")
    utility_incentive: Optional[Dict[str, Any]] = Field(None, alias="utilityIncentive")
    lifetime_srec_total: Optional[Dict[str, Any]] = Field(None, alias="lifetimeSrecTotal")
    cost_of_electricity_without_solar: Optional[Dict[str, Any]] = Field(
        None, alias="costOfElectricityWithoutSolar"
    )
    net_metering_allowed: Optional[bool] = Field(None, alias="netMeteringAllowed")
    solar_percentage: Optional[float] = Field(None, alias="solarPercentage")
    percentage_exported_to_grid: Optional[float] = Field(None, alias="percentageExportedToGrid")

    class Config:
        populate_by_name = True


class SolarPotential(BaseModel):
    """Solar potential for a building."""
    max_array_panels_count: int = Field(alias="maxArrayPanelsCount")
    max_array_area_meters2: Optional[float] = Field(None, alias="maxArrayAreaMeters2")
    max_sunshine_hours_per_year: float = Field(alias="maxSunshineHoursPerYear")
    carbon_offset_factor_kg_per_mwh: Optional[float] = Field(
        None, alias="carbonOffsetFactorKgPerMwh"
    )
    whole_roof_stats: Optional[SizeAndSunshineStats] = Field(None, alias="wholeRoofStats")
    building_stats: Optional[SizeAndSunshineStats] = Field(None, alias="buildingStats")
    roof_segment_stats: List[RoofSegmentStats] = Field(
        default_factory=list, alias="roofSegmentStats"
    )
    solar_panels: Optional[List[Dict[str, Any]]] = Field(default_factory=list, alias="solarPanels")
    solar_panel_configs: List[SolarPanelConfig] = Field(
        default_factory=list, alias="solarPanelConfigs"
    )
    financial_analyses: Optional[List[FinancialDetails]] = Field(
        default_factory=list, alias="financialAnalyses"
    )
    panel_capacity_watts: Optional[int] = Field(None, alias="panelCapacityWatts")
    panel_height_meters: Optional[float] = Field(None, alias="panelHeightMeters")
    panel_width_meters: Optional[float] = Field(None, alias="panelWidthMeters")
    panel_lifetime_years: Optional[int] = Field(None, alias="panelLifetimeYears")

    class Config:
        populate_by_name = True


class BuildingInsights(BaseModel):
    """Response from Building Insights endpoint."""
    name: Optional[str] = None
    center: LatLng
    bounding_box: Optional[LatLngBox] = Field(None, alias="boundingBox")
    imagery_date: Optional[Date] = Field(None, alias="imageryDate")
    imagery_processed_date: Optional[Date] = Field(None, alias="imageryProcessedDate")
    postal_code: Optional[str] = Field(None, alias="postalCode")
    administrative_area: Optional[str] = Field(None, alias="administrativeArea")
    statistical_area: Optional[str] = Field(None, alias="statisticalArea")
    region_code: Optional[str] = Field(None, alias="regionCode")
    solar_potential: Optional[SolarPotential] = Field(None, alias="solarPotential")
    imagery_quality: Optional[str] = Field(None, alias="imageryQuality")

    class Config:
        populate_by_name = True

    def get_optimal_config(self, target_kwh: Optional[float] = None) -> Optional[SolarPanelConfig]:
        """
        Get optimal panel configuration.

        If target_kwh specified, returns config closest to that production.
        Otherwise returns config with maximum panels.
        """
        if not self.solar_potential or not self.solar_potential.solar_panel_configs:
            return None

        configs = self.solar_potential.solar_panel_configs

        if target_kwh:
            # Find closest to target
            return min(configs, key=lambda c: abs(c.yearly_energy_dc_kwh - target_kwh))
        else:
            # Return maximum panels config
            return max(configs, key=lambda c: c.panels_count)


class DataLayerUrls(BaseModel):
    """URLs for various data layer GeoTIFFs."""
    mask_url: Optional[str] = Field(None, alias="maskUrl")
    dsm_url: Optional[str] = Field(None, alias="dsmUrl")
    rgb_url: Optional[str] = Field(None, alias="rgbUrl")
    annual_flux_url: Optional[str] = Field(None, alias="annualFluxUrl")
    monthly_flux_url: Optional[str] = Field(None, alias="monthlyFluxUrl")
    hourly_shade_urls: List[str] = Field(default_factory=list, alias="hourlyShadeUrls")

    class Config:
        populate_by_name = True


class DataLayers(BaseModel):
    """Response from Data Layers endpoint."""
    imagery_date: Optional[Date] = Field(None, alias="imageryDate")
    imagery_processed_date: Optional[Date] = Field(None, alias="imageryProcessedDate")
    dsm_url: Optional[str] = Field(None, alias="dsmUrl")
    rgb_url: Optional[str] = Field(None, alias="rgbUrl")
    mask_url: Optional[str] = Field(None, alias="maskUrl")
    annual_flux_url: Optional[str] = Field(None, alias="annualFluxUrl")
    monthly_flux_url: Optional[str] = Field(None, alias="monthlyFluxUrl")
    hourly_shade_urls: List[str] = Field(default_factory=list, alias="hourlyShadeUrls")
    imagery_quality: Optional[str] = Field(None, alias="imageryQuality")

    class Config:
        populate_by_name = True

    def get_hourly_shade_url(self, month: int, day: int) -> Optional[str]:
        """
        Get URL for hourly shade data for specific date.

        Hourly shade URLs are ordered: Jan 1-31, Feb 1-28, ..., Dec 1-31
        Each month has variable days, total 365 URLs for non-leap year.
        """
        if not self.hourly_shade_urls:
            return None

        # Calculate index (simplified - assumes 365 URLs)
        days_in_months = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
        day_of_year = sum(days_in_months[:month - 1]) + day

        if day_of_year <= len(self.hourly_shade_urls):
            return self.hourly_shade_urls[day_of_year - 1]
        return None


# Convenience type aliases
PanelConfig = SolarPanelConfig
