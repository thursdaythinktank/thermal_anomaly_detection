"""
Caching layer for Google Solar API responses.

Solar potential data is relatively static (building doesn't change),
so we cache aggressively to minimize API calls and stay within free tier.
"""

import json
import hashlib
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Any, Dict


# Default cache TTLs (in days)
CACHE_TTL = {
    "building_insights": 30,   # Building data changes rarely
    "data_layers": 7,          # URLs may expire
    "shade_analysis": 365,     # Shade patterns are seasonal, cache long-term
}


class CacheBackend(ABC):
    """Abstract cache backend interface."""

    @abstractmethod
    def get(self, key: str) -> Optional[Any]:
        """Get cached value by key, returns None if not found or expired."""
        pass

    @abstractmethod
    def set(self, key: str, value: Any, ttl_days: int = 30) -> None:
        """Set cache value with TTL in days."""
        pass

    @abstractmethod
    def delete(self, key: str) -> bool:
        """Delete cached value, returns True if existed."""
        pass

    @abstractmethod
    def clear(self) -> int:
        """Clear all cached values, returns count of deleted items."""
        pass


class FileCacheBackend(CacheBackend):
    """
    File-based cache for development and small deployments.

    Each cache entry is stored as a JSON file with metadata.
    """

    def __init__(self, cache_dir: str = "/home/beyex/solar-analysis/data/solar_cache"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _key_to_path(self, key: str) -> Path:
        """Convert cache key to file path using MD5 hash."""
        # Create safe filename from key
        hash_key = hashlib.md5(key.encode()).hexdigest()
        return self.cache_dir / f"{hash_key}.json"

    def _make_entry(self, value: Any, ttl_days: int) -> Dict:
        """Create cache entry with metadata."""
        now = datetime.utcnow()
        return {
            "value": value,
            "cached_at": now.isoformat(),
            "expires_at": (now + timedelta(days=ttl_days)).isoformat(),
            "ttl_days": ttl_days,
        }

    def get(self, key: str) -> Optional[Any]:
        """Get cached value, returns None if not found or expired."""
        path = self._key_to_path(key)

        if not path.exists():
            return None

        try:
            data = json.loads(path.read_text())
            expires_at = datetime.fromisoformat(data["expires_at"])

            if expires_at < datetime.utcnow():
                # Expired - clean up
                path.unlink(missing_ok=True)
                return None

            return data["value"]

        except (json.JSONDecodeError, KeyError, ValueError):
            # Corrupted cache entry - clean up
            path.unlink(missing_ok=True)
            return None

    def set(self, key: str, value: Any, ttl_days: int = 30) -> None:
        """Set cache value with TTL."""
        path = self._key_to_path(key)
        entry = self._make_entry(value, ttl_days)
        path.write_text(json.dumps(entry, indent=2, default=str))

    def delete(self, key: str) -> bool:
        """Delete cached value."""
        path = self._key_to_path(key)
        if path.exists():
            path.unlink()
            return True
        return False

    def clear(self) -> int:
        """Clear all cached values."""
        count = 0
        for path in self.cache_dir.glob("*.json"):
            path.unlink()
            count += 1
        return count

    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        files = list(self.cache_dir.glob("*.json"))
        total_size = sum(f.stat().st_size for f in files)
        expired = 0
        valid = 0

        for path in files:
            try:
                data = json.loads(path.read_text())
                expires_at = datetime.fromisoformat(data["expires_at"])
                if expires_at < datetime.utcnow():
                    expired += 1
                else:
                    valid += 1
            except Exception:
                expired += 1

        return {
            "total_entries": len(files),
            "valid_entries": valid,
            "expired_entries": expired,
            "total_size_bytes": total_size,
            "cache_dir": str(self.cache_dir),
        }


def generate_cache_key(endpoint: str, lat: float, lng: float, **kwargs) -> str:
    """
    Generate consistent cache key for API requests.

    Args:
        endpoint: API endpoint name (e.g., "building_insights")
        lat: Latitude (rounded to 6 decimal places)
        lng: Longitude (rounded to 6 decimal places)
        **kwargs: Additional parameters to include in key

    Returns:
        Cache key string
    """
    # Round coordinates to ~11cm precision (6 decimal places)
    lat_str = f"{lat:.6f}"
    lng_str = f"{lng:.6f}"

    key_parts = [endpoint, lat_str, lng_str]

    # Add sorted kwargs to key
    for k, v in sorted(kwargs.items()):
        key_parts.append(f"{k}={v}")

    return ":".join(key_parts)
