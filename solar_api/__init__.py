"""
Google Solar API Integration Module.

Provides client for Google Solar API (Building Insights + Data Layers)
with caching and GeoTIFF processing.
"""

from .client import GoogleSolarClient
from .models import (
    BuildingInsights,
    SolarPotential,
    PanelConfig,
    RoofSegmentStats,
    DataLayers,
    DataLayerUrls,
    LatLng,
)
from .cache import FileCacheBackend, CacheBackend

__all__ = [
    "GoogleSolarClient",
    "BuildingInsights",
    "SolarPotential",
    "PanelConfig",
    "RoofSegmentStats",
    "DataLayers",
    "DataLayerUrls",
    "LatLng",
    "FileCacheBackend",
    "CacheBackend",
]
