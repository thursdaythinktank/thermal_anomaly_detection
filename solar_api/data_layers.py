"""
Data Layers processing for Google Solar API.

Handles downloading and parsing GeoTIFF data for shade analysis,
flux maps, and digital surface models.
"""

import os
import asyncio
from io import BytesIO
from typing import Optional, Dict, List
from dataclasses import dataclass
from pathlib import Path

import httpx
import numpy as np

# GeoTIFF processing - optional dependency
try:
    from osgeo import gdal
    GDAL_AVAILABLE = True
except ImportError:
    GDAL_AVAILABLE = False

try:
    import tifffile
    TIFFFILE_AVAILABLE = True
except ImportError:
    TIFFFILE_AVAILABLE = False

from .models import DataLayers
from .cache import CacheBackend, FileCacheBackend, generate_cache_key, CACHE_TTL


@dataclass
class ShadeAnalysis:
    """Result of shade analysis for a specific date."""
    month: int
    day: int
    hourly_shade_pct: Dict[int, float]  # hour (0-23) -> shade percentage
    peak_sun_hours: float  # Hours with <10% shade
    avg_shade_pct: float  # Average shade during daylight (6am-6pm)


@dataclass
class FluxData:
    """Solar flux data from GeoTIFF."""
    data: np.ndarray  # 2D array of kWh/m²/year values
    bounds: tuple  # (min_lng, min_lat, max_lng, max_lat)
    resolution: float  # meters per pixel
    mean_flux: float
    max_flux: float


class DataLayersProcessor:
    """
    Process GeoTIFF data layers from Google Solar API.

    Downloads and parses:
    - Annual/monthly flux maps (solar irradiance)
    - Hourly shade masks
    - Digital Surface Model (DSM)
    - RGB satellite imagery
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        cache: Optional[CacheBackend] = None,
        cache_dir: str = "/home/beyex/solar-analysis/data/solar_cache/geotiff",
    ):
        self.api_key = api_key or os.getenv("GOOGLE_MAPS_API_KEY")
        self.cache = cache or FileCacheBackend()
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    async def _download_geotiff(self, url: str) -> bytes:
        """Download GeoTIFF from URL with API key authentication."""
        # Add API key to URL
        separator = "&" if "?" in url else "?"
        authenticated_url = f"{url}{separator}key={self.api_key}"

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.get(authenticated_url)
            response.raise_for_status()
            return response.content

    def _parse_geotiff_bytes(self, data: bytes) -> np.ndarray:
        """Parse GeoTIFF bytes to numpy array."""
        if GDAL_AVAILABLE:
            # Use GDAL for more robust parsing
            mem_path = f"/vsimem/temp_{id(data)}.tif"
            gdal.FileFromMemBuffer(mem_path, data)
            ds = gdal.Open(mem_path)
            array = ds.ReadAsArray()
            gdal.Unlink(mem_path)
            return array
        elif TIFFFILE_AVAILABLE:
            # Fallback to tifffile
            return tifffile.imread(BytesIO(data))
        else:
            raise ImportError(
                "No GeoTIFF library available. Install 'gdal' or 'tifffile'."
            )

    async def get_annual_flux(
        self,
        data_layers: DataLayers,
        use_cache: bool = True,
    ) -> Optional[FluxData]:
        """
        Download and parse annual solar flux map.

        Returns flux values in kWh/kW/year.
        """
        if not data_layers.annual_flux_url:
            return None

        # Check cache
        cache_key = f"flux:{data_layers.annual_flux_url}"
        if use_cache:
            cached = self.cache.get(cache_key)
            if cached:
                return FluxData(**cached)

        try:
            tiff_data = await self._download_geotiff(data_layers.annual_flux_url)
            array = self._parse_geotiff_bytes(tiff_data)

            # Filter invalid values (typically -9999 or very negative)
            valid_mask = array > 0
            if not valid_mask.any():
                return None

            result = FluxData(
                data=array,
                bounds=(0, 0, 0, 0),  # Would need georeferencing to get actual bounds
                resolution=0.5,
                mean_flux=float(array[valid_mask].mean()),
                max_flux=float(array[valid_mask].max()),
            )

            # Cache the result (without raw array to save space)
            cache_data = {
                "bounds": result.bounds,
                "resolution": result.resolution,
                "mean_flux": result.mean_flux,
                "max_flux": result.max_flux,
            }
            self.cache.set(cache_key, cache_data, ttl_days=CACHE_TTL["building_insights"])

            return result

        except Exception as e:
            print(f"Failed to process annual flux: {e}")
            return None

    async def get_hourly_shade(
        self,
        data_layers: DataLayers,
        month: int,
        day: int,
        use_cache: bool = True,
    ) -> Optional[List[np.ndarray]]:
        """
        Download and parse hourly shade masks for a specific date.

        Returns list of 24 numpy arrays (one per hour), where each pixel
        is the shade fraction (0-255, where 255 = full shade).
        """
        shade_url = data_layers.get_hourly_shade_url(month, day)
        if not shade_url:
            return None

        cache_key = f"shade:{month}:{day}:{shade_url}"
        if use_cache:
            cached = self.cache.get(cache_key)
            if cached:
                return [np.array(h) for h in cached]

        try:
            tiff_data = await self._download_geotiff(shade_url)
            array = self._parse_geotiff_bytes(tiff_data)

            # Hourly shade is typically a 3D array: (24, height, width)
            # Each band represents one hour
            if array.ndim == 3:
                hourly_arrays = [array[i] for i in range(array.shape[0])]
            else:
                # Single band - same shade all day
                hourly_arrays = [array] * 24

            # Cache (convert to lists for JSON serialization)
            self.cache.set(
                cache_key,
                [h.tolist() for h in hourly_arrays],
                ttl_days=CACHE_TTL["shade_analysis"]
            )

            return hourly_arrays

        except Exception as e:
            print(f"Failed to process hourly shade: {e}")
            return None

    async def analyze_shade(
        self,
        data_layers: DataLayers,
        month: int,
        day: int,
        use_cache: bool = True,
    ) -> Optional[ShadeAnalysis]:
        """
        Analyze shade patterns for a specific date.

        Returns ShadeAnalysis with hourly shade percentages and summary stats.
        """
        cache_key = generate_cache_key("shade_analysis", 0, 0, month=month, day=day)
        if use_cache:
            cached = self.cache.get(cache_key)
            if cached:
                return ShadeAnalysis(**cached)

        hourly_shade = await self.get_hourly_shade(data_layers, month, day, use_cache)
        if hourly_shade is None:
            return None

        # Calculate shade percentage for each hour
        # Shade value of 255 = 100% shade, 0 = no shade
        hourly_shade_pct = {}
        for hour, shade_array in enumerate(hourly_shade):
            if shade_array is not None and shade_array.size > 0:
                # Average shade across all pixels, normalized to percentage
                shade_pct = float(np.mean(shade_array) / 255 * 100)
                hourly_shade_pct[hour] = round(shade_pct, 1)
            else:
                hourly_shade_pct[hour] = 0.0

        # Calculate peak sun hours (hours with <10% shade during daylight)
        daylight_hours = range(6, 19)  # 6am to 6pm
        peak_sun_hours = sum(
            1 for h in daylight_hours
            if hourly_shade_pct.get(h, 100) < 10
        )

        # Average shade during daylight hours
        daylight_shades = [hourly_shade_pct.get(h, 0) for h in daylight_hours]
        avg_shade_pct = round(sum(daylight_shades) / len(daylight_shades), 1)

        result = ShadeAnalysis(
            month=month,
            day=day,
            hourly_shade_pct=hourly_shade_pct,
            peak_sun_hours=float(peak_sun_hours),
            avg_shade_pct=avg_shade_pct,
        )

        # Cache the result
        self.cache.set(cache_key, {
            "month": result.month,
            "day": result.day,
            "hourly_shade_pct": result.hourly_shade_pct,
            "peak_sun_hours": result.peak_sun_hours,
            "avg_shade_pct": result.avg_shade_pct,
        }, ttl_days=CACHE_TTL["shade_analysis"])

        return result


# Synchronous wrapper
def analyze_shade_sync(
    data_layers: DataLayers,
    month: int,
    day: int,
    api_key: Optional[str] = None,
) -> Optional[ShadeAnalysis]:
    """Synchronous wrapper for shade analysis."""
    processor = DataLayersProcessor(api_key=api_key)
    return asyncio.run(processor.analyze_shade(data_layers, month, day))
