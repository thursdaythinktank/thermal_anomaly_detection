"""
Shared constants for Streamlit dashboard pages.
"""

# Temperature delta thresholds (Celsius)
TEMP_THRESHOLD_MINOR = 3.0      # < 3C = Minor
TEMP_THRESHOLD_STANDARD = 10.0  # 3-10C = Standard
TEMP_THRESHOLD_CRITICAL = 25.0  # > 25C = Critical (10-25C = Hot)

# Discrepancy thresholds (percentage)
DISCREPANCY_WARNING = 15
DISCREPANCY_ALERT = 25
DISCREPANCY_CRITICAL = 40

# Default degradation factor (when no anomalies)
DEFAULT_DEGRADATION_FACTOR = 1.0

# Degradation weights by severity (energy loss percentage per anomaly)
DEGRADATION_WEIGHTS = {
    'Critical': 5.0,  # 5% energy loss per critical anomaly
    'Hot': 3.0,       # 3% per hot anomaly
    'Standard': 1.0,  # 1% per standard anomaly
    'Minor': 0.5      # 0.5% per minor anomaly
}

# Minimum degradation factor (floor)
MIN_DEGRADATION_FACTOR = 0.7  # Never go below 70%

# Expected solar production parameters
SOLAR_HOURS_PER_DAY = 8  # Average peak sun hours
DEFAULT_CAPACITY_FACTOR = 0.2  # 20% capacity factor
