"""
Google Solar API Client.

Provides async HTTP client for Google Solar API with caching.
"""

import os
import asyncio
from typing import Optional
from urllib.parse import urlencode

import httpx

from .models import BuildingInsights, DataLayers
from .cache import CacheBackend, FileCacheBackend, generate_cache_key, CACHE_TTL


class GoogleSolarAPIError(Exception):
    """Exception raised for Google Solar API errors."""

    def __init__(self, message: str, status_code: Optional[int] = None, response: Optional[dict] = None):
        self.message = message
        self.status_code = status_code
        self.response = response
        super().__init__(self.message)


class GoogleSolarClient:
    """
    Async client for Google Solar API.

    Usage:
        client = GoogleSolarClient(api_key="your_key")
        insights = await client.get_building_insights(lat=11.0168, lng=76.9558)
    """

    BASE_URL = "https://solar.googleapis.com/v1"

    # Rate limiting: 600 queries per minute
    RATE_LIMIT_QPM = 600
    RATE_LIMIT_DELAY = 60 / RATE_LIMIT_QPM  # ~0.1 seconds between requests

    def __init__(
        self,
        api_key: Optional[str] = None,
        cache: Optional[CacheBackend] = None,
        timeout: float = 30.0,
    ):
        """
        Initialize Google Solar API client.

        Args:
            api_key: Google Maps API key. If not provided, reads from
                     GOOGLE_MAPS_API_KEY environment variable.
            cache: Cache backend instance. Defaults to FileCacheBackend.
            timeout: HTTP request timeout in seconds.
        """
        self.api_key = api_key or os.getenv("GOOGLE_MAPS_API_KEY")
        if not self.api_key:
            raise ValueError(
                "Google Maps API key required. Set GOOGLE_MAPS_API_KEY env var "
                "or pass api_key parameter."
            )

        self.cache = cache or FileCacheBackend()
        self.timeout = timeout
        self._last_request_time = 0.0

    async def _rate_limit(self):
        """Enforce rate limiting between requests."""
        now = asyncio.get_event_loop().time()
        elapsed = now - self._last_request_time
        if elapsed < self.RATE_LIMIT_DELAY:
            await asyncio.sleep(self.RATE_LIMIT_DELAY - elapsed)
        self._last_request_time = asyncio.get_event_loop().time()

    async def _request(self, endpoint: str, params: dict) -> dict:
        """Make authenticated request to Google Solar API."""
        await self._rate_limit()

        # Add API key to params
        params["key"] = self.api_key

        url = f"{self.BASE_URL}/{endpoint}"

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(url, params=params)

            if response.status_code == 404:
                raise GoogleSolarAPIError(
                    "No solar data found for this location",
                    status_code=404,
                    response={"error": "NOT_FOUND"}
                )

            if response.status_code == 429:
                raise GoogleSolarAPIError(
                    "Rate limit exceeded. Please wait and retry.",
                    status_code=429,
                )

            if response.status_code != 200:
                error_data = response.json() if response.content else {}
                raise GoogleSolarAPIError(
                    f"API error: {response.status_code}",
                    status_code=response.status_code,
                    response=error_data,
                )

            return response.json()

    async def get_building_insights(
        self,
        lat: float,
        lng: float,
        required_quality: str = "LOW",
        use_cache: bool = True,
    ) -> BuildingInsights:
        """
        Get building insights (solar potential) for a location.

        Args:
            lat: Latitude of the location
            lng: Longitude of the location
            required_quality: Minimum imagery quality (LOW, MEDIUM, HIGH)
            use_cache: Whether to use cached response (default True)

        Returns:
            BuildingInsights object with solar potential data

        Raises:
            GoogleSolarAPIError: If API request fails or no data found
        """
        cache_key = generate_cache_key("building_insights", lat, lng, quality=required_quality)

        # Check cache first
        if use_cache:
            cached = self.cache.get(cache_key)
            if cached:
                return BuildingInsights.model_validate(cached)

        # Make API request
        params = {
            "location.latitude": lat,
            "location.longitude": lng,
            "requiredQuality": required_quality,
        }

        data = await self._request("buildingInsights:findClosest", params)

        # Cache the response
        self.cache.set(cache_key, data, ttl_days=CACHE_TTL["building_insights"])

        return BuildingInsights.model_validate(data)

    async def get_data_layers(
        self,
        lat: float,
        lng: float,
        radius_meters: int = 50,
        pixel_size_meters: float = 0.5,
        required_quality: str = "LOW",
        use_cache: bool = True,
    ) -> DataLayers:
        """
        Get data layer URLs (GeoTIFFs) for a location.

        Args:
            lat: Latitude of the center point
            lng: Longitude of the center point
            radius_meters: Radius around center to fetch data for
            pixel_size_meters: Resolution of imagery (0.1 to 0.5)
            required_quality: Minimum imagery quality (LOW, MEDIUM, HIGH)
            use_cache: Whether to use cached response (default True)

        Returns:
            DataLayers object with URLs to GeoTIFF files

        Raises:
            GoogleSolarAPIError: If API request fails or no data found
        """
        cache_key = generate_cache_key(
            "data_layers", lat, lng,
            radius=radius_meters,
            pixel_size=pixel_size_meters,
            quality=required_quality
        )

        # Check cache first
        if use_cache:
            cached = self.cache.get(cache_key)
            if cached:
                return DataLayers.model_validate(cached)

        # Make API request
        params = {
            "location.latitude": lat,
            "location.longitude": lng,
            "radiusMeters": radius_meters,
            "view": "FULL_LAYERS",
            "requiredQuality": required_quality,
            "pixelSizeMeters": pixel_size_meters,
        }

        data = await self._request("dataLayers:get", params)

        # Cache the response
        self.cache.set(cache_key, data, ttl_days=CACHE_TTL["data_layers"])

        return DataLayers.model_validate(data)

    async def batch_get_building_insights(
        self,
        locations: list[tuple[float, float]],
        required_quality: str = "LOW",
        use_cache: bool = True,
    ) -> dict[tuple[float, float], BuildingInsights | GoogleSolarAPIError]:
        """
        Batch fetch building insights for multiple locations.

        Respects rate limits and handles individual failures gracefully.

        Args:
            locations: List of (lat, lng) tuples
            required_quality: Minimum imagery quality
            use_cache: Whether to use cached responses

        Returns:
            Dict mapping (lat, lng) to BuildingInsights or error
        """
        results = {}

        for lat, lng in locations:
            try:
                insights = await self.get_building_insights(
                    lat, lng,
                    required_quality=required_quality,
                    use_cache=use_cache
                )
                results[(lat, lng)] = insights
            except GoogleSolarAPIError as e:
                results[(lat, lng)] = e

        return results


# Synchronous wrapper for non-async contexts
def get_building_insights_sync(
    lat: float,
    lng: float,
    api_key: Optional[str] = None,
    use_cache: bool = True,
) -> BuildingInsights:
    """
    Synchronous wrapper for get_building_insights.

    For use in non-async contexts (e.g., Streamlit).
    """
    client = GoogleSolarClient(api_key=api_key)
    return asyncio.run(client.get_building_insights(lat, lng, use_cache=use_cache))


def get_data_layers_sync(
    lat: float,
    lng: float,
    api_key: Optional[str] = None,
    radius_meters: int = 50,
    use_cache: bool = True,
) -> DataLayers:
    """
    Synchronous wrapper for get_data_layers.

    For use in non-async contexts (e.g., Streamlit).
    """
    client = GoogleSolarClient(api_key=api_key)
    return asyncio.run(
        client.get_data_layers(lat, lng, radius_meters=radius_meters, use_cache=use_cache)
    )
