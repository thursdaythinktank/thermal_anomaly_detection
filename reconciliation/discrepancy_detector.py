"""
Discrepancy Detector - detects forecast gaps that indicate hidden anomalies.

This module implements the Forecast → Anomaly integration path:
1. Compares weather-corrected forecasts against actual production
2. Identifies significant underperformance (beyond expected variance)
3. Triggers investigation alerts when thresholds are exceeded
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional, List, Dict
from uuid import UUID
from pathlib import Path
import logging
import pickle

import numpy as np
from sqlalchemy.orm import Session
from sqlalchemy import func

import sys
sys.path.insert(0, '/home/beyex/solar-analysis')

from db.models import (
    ForecastRun, ForecastDiscrepancy, Alert, Site,
    DegradationFactor, AlertSeverity, AlertStatus,
    ShadeAnalysisData
)

logger = logging.getLogger(__name__)


@dataclass
class DiscrepancyThresholds:
    """Configurable thresholds for discrepancy detection."""
    # Percentage thresholds (underperformance = actual < predicted)
    warning_threshold_pct: float = 15.0   # Flag as warning
    alert_threshold_pct: float = 25.0     # Flag as alert, trigger investigation
    critical_threshold_pct: float = 40.0  # Immediate attention

    # Minimum absolute difference to consider (kWh)
    min_absolute_diff_kwh: float = 100.0

    # Consecutive hours before triggering alert
    consecutive_hours_threshold: int = 3

    # Historical baseline window (days)
    baseline_window_days: int = 30


@dataclass
class HourlyDiscrepancy:
    """Discrepancy data for a single hour."""
    hour: int
    predicted_kwh: float
    actual_kwh: float
    discrepancy_kwh: float
    discrepancy_pct: float


@dataclass
class DiscrepancyAnalysis:
    """Result of discrepancy analysis for a time period."""
    site_id: UUID
    inverter_id: Optional[UUID]
    analysis_date: date

    # Aggregate metrics
    total_predicted_kwh: Decimal
    total_actual_kwh: Decimal
    total_discrepancy_kwh: Decimal
    discrepancy_pct: float

    # Pattern analysis
    hourly_discrepancies: List[HourlyDiscrepancy]
    max_hourly_discrepancy_pct: float
    consecutive_underperformance_hours: int

    # Context
    weather_correction_applied: bool
    degradation_factor_applied: Optional[Decimal]
    expected_variance_pct: float  # Historical baseline

    # Flags
    is_anomalous: bool
    severity: str  # normal, warning, alert, critical
    investigation_recommended: bool
    investigation_reason: Optional[str]

    # Shade adjustment (optional, with defaults)
    shade_adjustment_applied: bool = False
    hourly_shade_pct: Optional[Dict[int, float]] = None
    avg_shade_pct: Optional[float] = None


class DiscrepancyDetector:
    """
    Detects and analyzes forecast discrepancies to identify hidden issues.

    The detector compares weather-corrected forecasts against actual
    production, accounting for expected variance based on historical data.
    Significant underperformance triggers investigation alerts.
    """

    def __init__(
        self,
        db: Session,
        pickle_data_dir: Optional[Path] = None,
        thresholds: Optional[DiscrepancyThresholds] = None,
        use_shade_adjustment: bool = True
    ):
        self.db = db
        self.pickle_dir = pickle_data_dir or Path("/home/beyex/solar-analysis/forecasting")
        self.thresholds = thresholds or DiscrepancyThresholds()
        self.use_shade_adjustment = use_shade_adjustment

    def analyze_daily(
        self,
        site_id: UUID,
        analysis_date: date,
        inverter_id: Optional[UUID] = None
    ) -> DiscrepancyAnalysis:
        """
        Analyze discrepancy for a single day.

        Args:
            site_id: Site to analyze
            analysis_date: Date to analyze
            inverter_id: Specific inverter, or None for site-level

        Returns:
            DiscrepancyAnalysis with findings
        """
        # Load forecast and actual data
        forecast_data = self._load_forecast_data(site_id, analysis_date, inverter_id)
        actual_data = self._load_actual_data(site_id, analysis_date, inverter_id)

        if forecast_data is None or actual_data is None:
            logger.warning(f"Missing data for site {site_id} on {analysis_date}")
            return self._create_no_data_result(site_id, analysis_date, inverter_id)

        # Get current degradation factor
        degradation_factor = self._get_current_degradation(site_id, inverter_id)

        # Get shade data for this date (from Google Solar API Data Layers)
        shade_data = None
        shade_adjustment_applied = False
        if self.use_shade_adjustment:
            shade_data = self._get_shade_for_date(site_id, analysis_date)
            shade_adjustment_applied = shade_data is not None

        # Calculate hourly discrepancies with shade adjustment
        hourly_results = []
        for hour in range(24):
            predicted = forecast_data.get(hour, 0.0)
            actual = actual_data.get(hour, 0.0)

            # Apply degradation factor to prediction
            if degradation_factor:
                predicted = predicted * float(degradation_factor)

            # Apply shade adjustment to prediction
            # This reduces expected production based on known shade patterns,
            # preventing false positives from shade being flagged as anomalies
            if shade_adjustment_applied and shade_data and hour in shade_data:
                shade_pct = shade_data.get(hour, 0.0)
                # Reduce prediction by shade percentage
                # (shade_pct of 50% means we expect 50% less production due to shade)
                shade_factor = 1.0 - (shade_pct / 100.0)
                predicted = predicted * shade_factor

            diff = actual - predicted
            diff_pct = (diff / predicted * 100) if predicted > 0 else 0.0

            hourly_results.append(HourlyDiscrepancy(
                hour=hour,
                predicted_kwh=predicted,
                actual_kwh=actual,
                discrepancy_kwh=diff,
                discrepancy_pct=diff_pct
            ))

        # Aggregate
        total_predicted = sum(h.predicted_kwh for h in hourly_results)
        total_actual = sum(h.actual_kwh for h in hourly_results)
        total_diff = total_actual - total_predicted
        total_diff_pct = (total_diff / total_predicted * 100) if total_predicted > 0 else 0.0

        # Pattern analysis
        consecutive_underperform = self._count_consecutive_underperformance(hourly_results)
        max_hourly_diff = max(abs(h.discrepancy_pct) for h in hourly_results) if hourly_results else 0.0

        # Get historical baseline
        expected_variance = self._get_expected_variance(site_id, inverter_id, analysis_date)

        # Determine severity
        severity, is_anomalous = self._determine_severity(
            total_diff_pct, expected_variance, consecutive_underperform
        )

        # Investigation trigger
        investigate, reason = self._should_investigate(
            total_diff_pct,
            consecutive_underperform,
            severity,
            total_diff,
            analysis_date
        )

        # Calculate average shade for the day (daylight hours only)
        avg_shade = None
        if shade_data:
            daylight_shade = [shade_data.get(h, 0.0) for h in range(6, 19)]
            avg_shade = sum(daylight_shade) / len(daylight_shade) if daylight_shade else 0.0

        return DiscrepancyAnalysis(
            site_id=site_id,
            inverter_id=inverter_id,
            analysis_date=analysis_date,
            total_predicted_kwh=Decimal(str(total_predicted)),
            total_actual_kwh=Decimal(str(total_actual)),
            total_discrepancy_kwh=Decimal(str(total_diff)),
            discrepancy_pct=total_diff_pct,
            hourly_discrepancies=hourly_results,
            max_hourly_discrepancy_pct=max_hourly_diff,
            consecutive_underperformance_hours=consecutive_underperform,
            weather_correction_applied=True,
            degradation_factor_applied=degradation_factor,
            expected_variance_pct=expected_variance,
            is_anomalous=is_anomalous,
            severity=severity,
            investigation_recommended=investigate,
            investigation_reason=reason,
            shade_adjustment_applied=shade_adjustment_applied,
            hourly_shade_pct=shade_data,
            avg_shade_pct=avg_shade
        )

    def _load_forecast_data(
        self,
        site_id: UUID,
        analysis_date: date,
        inverter_id: Optional[UUID]
    ) -> Optional[Dict[int, float]]:
        """Load forecast data from pickle archive."""
        site = self.db.query(Site).filter(Site.id == site_id).first()
        if not site:
            return None

        # Try to load from rolling predictions pickle
        predictions_path = self.pickle_dir / "rolling_predictions_weather_corrected.pkl"
        if not predictions_path.exists():
            predictions_path = self.pickle_dir / "Data" / "rolling_predictions.pkl"

        if not predictions_path.exists():
            logger.warning(f"Predictions file not found: {predictions_path}")
            return None

        try:
            with open(predictions_path, "rb") as f:
                predictions_df = pickle.load(f)

            # Filter to site and date
            # Assuming predictions have columns: siteid, date/timestamp, predicted_kwh
            if hasattr(predictions_df, 'index'):
                # DataFrame format
                mask = predictions_df.index.date == analysis_date
                day_data = predictions_df[mask]

                if day_data.empty:
                    return None

                # Group by hour
                hourly = {}
                for idx, row in day_data.iterrows():
                    hour = idx.hour if hasattr(idx, 'hour') else 0
                    pred_col = 'predicted_kwh' if 'predicted_kwh' in row else 'prediction'
                    hourly[hour] = hourly.get(hour, 0) + float(row.get(pred_col, 0))

                return hourly
        except Exception as e:
            logger.error(f"Failed to load predictions: {e}")
            return None

        return None

    def _load_actual_data(
        self,
        site_id: UUID,
        analysis_date: date,
        inverter_id: Optional[UUID]
    ) -> Optional[Dict[int, float]]:
        """Load actual production data from pickle files."""
        site = self.db.query(Site).filter(Site.id == site_id).first()
        if not site:
            return None

        # Load from all_inverter_data.pkl
        data_path = self.pickle_dir / "Data" / "all_inverter_data.pkl"
        if not data_path.exists():
            data_path = self.pickle_dir / "all_inverter_data.pkl"

        if not data_path.exists():
            logger.warning(f"Inverter data file not found: {data_path}")
            return None

        try:
            with open(data_path, "rb") as f:
                all_data = pickle.load(f)

            # Handle different data formats
            if isinstance(all_data, dict):
                site_key = site.name
                if site_key not in all_data:
                    return None
                df = all_data[site_key]
            else:
                df = all_data

            # Filter to analysis date
            if hasattr(df, 'index') and hasattr(df.index, 'date'):
                day_mask = df.index.date == analysis_date
                day_data = df[day_mask]
            else:
                return None

            if day_data.empty:
                return None

            # Group by hour
            hourly_sums = day_data.groupby(day_data.index.hour).sum()

            # Find the energy column
            energy_cols = ['net_kwh', 'energy_kwh', 'power_kwh', 'kwh']
            power_col = None
            for col in energy_cols:
                if col in hourly_sums.columns:
                    power_col = col
                    break

            if power_col is None:
                return None

            return {int(h): float(hourly_sums.loc[h, power_col]) for h in hourly_sums.index}

        except Exception as e:
            logger.error(f"Failed to load actual data: {e}")
            return None

    def _get_current_degradation(
        self,
        site_id: UUID,
        inverter_id: Optional[UUID]
    ) -> Optional[Decimal]:
        """Get currently active degradation factor."""
        query = self.db.query(DegradationFactor).filter(
            DegradationFactor.site_id == site_id,
            DegradationFactor.valid_until.is_(None)
        )

        if inverter_id:
            query = query.filter(DegradationFactor.inverter_id == inverter_id)

        factor = query.order_by(DegradationFactor.valid_from.desc()).first()

        return factor.degradation_factor if factor else None

    def _get_shade_for_date(
        self,
        site_id: UUID,
        analysis_date: date
    ) -> Optional[Dict[int, float]]:
        """
        Get hourly shade percentages for a site on a specific date.

        Uses cached shade analysis data from Google Solar API Data Layers.
        Falls back to the closest available day if exact date not found.

        Args:
            site_id: Site to get shade data for
            analysis_date: Date to get shade data for

        Returns:
            Dict mapping hour (0-23) to shade percentage, or None if not available
        """
        # Try to find exact date match
        shade_data = (
            self.db.query(ShadeAnalysisData)
            .filter(
                ShadeAnalysisData.site_id == site_id,
                ShadeAnalysisData.analysis_month == analysis_date.month,
                ShadeAnalysisData.analysis_day == analysis_date.day
            )
            .first()
        )

        if shade_data and shade_data.hourly_shade_pct:
            # Convert stored JSON to Dict[int, float]
            try:
                hourly_pct = shade_data.hourly_shade_pct
                if isinstance(hourly_pct, dict):
                    return {int(k): float(v) for k, v in hourly_pct.items()}
            except (ValueError, TypeError) as e:
                logger.warning(f"Failed to parse shade data for site {site_id}: {e}")
                return None

        # Fall back to same month, day 15 (middle of month) as representative
        fallback_shade = (
            self.db.query(ShadeAnalysisData)
            .filter(
                ShadeAnalysisData.site_id == site_id,
                ShadeAnalysisData.analysis_month == analysis_date.month
            )
            .first()
        )

        if fallback_shade and fallback_shade.hourly_shade_pct:
            try:
                hourly_pct = fallback_shade.hourly_shade_pct
                if isinstance(hourly_pct, dict):
                    logger.info(
                        f"Using fallback shade data (month {analysis_date.month}, "
                        f"day {fallback_shade.analysis_day}) for site {site_id}"
                    )
                    return {int(k): float(v) for k, v in hourly_pct.items()}
            except (ValueError, TypeError):
                pass

        # No shade data available
        return None

    def _count_consecutive_underperformance(
        self,
        hourly_results: List[HourlyDiscrepancy]
    ) -> int:
        """Count max consecutive hours of significant underperformance."""
        threshold = -self.thresholds.warning_threshold_pct
        max_consecutive = 0
        current_streak = 0

        for h in hourly_results:
            # Only count during daylight hours (6am-6pm)
            if 6 <= h.hour <= 18:
                if h.discrepancy_pct < threshold:
                    current_streak += 1
                    max_consecutive = max(max_consecutive, current_streak)
                else:
                    current_streak = 0

        return max_consecutive

    def _get_expected_variance(
        self,
        site_id: UUID,
        inverter_id: Optional[UUID],
        analysis_date: date
    ) -> float:
        """Calculate expected variance from historical data."""
        baseline_start = analysis_date - timedelta(days=self.thresholds.baseline_window_days)

        past_discrepancies = (
            self.db.query(ForecastDiscrepancy)
            .filter(
                ForecastDiscrepancy.site_id == site_id,
                ForecastDiscrepancy.discrepancy_date >= baseline_start,
                ForecastDiscrepancy.discrepancy_date < analysis_date
            )
            .all()
        )

        if not past_discrepancies:
            return 15.0  # Default expected variance

        values = [abs(float(d.discrepancy_pct)) for d in past_discrepancies]

        # Use 90th percentile as expected variance
        return float(np.percentile(values, 90))

    def _determine_severity(
        self,
        discrepancy_pct: float,
        expected_variance: float,
        consecutive_hours: int
    ) -> tuple:
        """Determine severity and anomaly status."""
        # Only flag underperformance (negative = actual < predicted)
        if discrepancy_pct >= 0:
            return "normal", False

        abs_pct = abs(discrepancy_pct)

        # Check against thresholds
        if abs_pct >= self.thresholds.critical_threshold_pct:
            return "critical", True
        elif abs_pct >= self.thresholds.alert_threshold_pct:
            return "alert", True
        elif abs_pct >= self.thresholds.warning_threshold_pct:
            # Warning if exceeds expected variance significantly
            if abs_pct > expected_variance * 1.5:
                return "warning", True
            return "warning", False

        return "normal", False

    def _should_investigate(
        self,
        discrepancy_pct: float,
        consecutive_hours: int,
        severity: str,
        absolute_diff: float,
        analysis_date: date
    ) -> tuple:
        """Determine if thermal investigation should be triggered."""
        if severity == "normal":
            return False, None

        reasons = []

        if severity == "critical":
            reasons.append(f"Critical underperformance of {abs(discrepancy_pct):.1f}%")

        if consecutive_hours >= self.thresholds.consecutive_hours_threshold:
            reasons.append(f"Sustained underperformance for {consecutive_hours} consecutive hours")

        if abs(absolute_diff) >= self.thresholds.min_absolute_diff_kwh:
            if severity in ("alert", "critical"):
                reasons.append(f"Significant energy loss of {abs(absolute_diff):.0f} kWh")

        if reasons:
            return True, "; ".join(reasons)

        return False, None

    def save_discrepancy(
        self,
        analysis: DiscrepancyAnalysis,
        forecast_run_id: Optional[UUID] = None
    ) -> ForecastDiscrepancy:
        """Persist discrepancy analysis to database."""
        # Create forecast run if not provided
        if forecast_run_id is None:
            run = ForecastRun(
                site_id=analysis.site_id,
                inverter_id=analysis.inverter_id,
                run_date=analysis.analysis_date,
                weather_correction_applied=analysis.weather_correction_applied,
                degradation_factor_applied=analysis.degradation_factor_applied
            )
            self.db.add(run)
            self.db.flush()
            forecast_run_id = run.id

        discrepancy = ForecastDiscrepancy(
            forecast_run_id=forecast_run_id,
            site_id=analysis.site_id,
            inverter_id=analysis.inverter_id,
            discrepancy_date=analysis.analysis_date,
            predicted_kwh=analysis.total_predicted_kwh,
            actual_kwh=analysis.total_actual_kwh,
            discrepancy_kwh=analysis.total_discrepancy_kwh,
            discrepancy_pct=Decimal(str(analysis.discrepancy_pct)),
            weather_factor_applied=analysis.weather_correction_applied,
            expected_variance_pct=Decimal(str(analysis.expected_variance_pct)),
            is_anomalous=analysis.is_anomalous,
            investigation_triggered=analysis.investigation_recommended,
            investigation_reason=analysis.investigation_reason
        )

        self.db.add(discrepancy)
        self.db.commit()

        # Create alert if investigation triggered
        if analysis.investigation_recommended:
            self._create_investigation_alert(analysis, discrepancy.id)

        return discrepancy

    def _create_investigation_alert(
        self,
        analysis: DiscrepancyAnalysis,
        discrepancy_id: UUID
    ):
        """Create alert for investigation-worthy discrepancy."""
        severity_map = {
            "critical": AlertSeverity.CRITICAL,
            "alert": AlertSeverity.HIGH,
            "warning": AlertSeverity.MEDIUM,
        }

        alert = Alert(
            site_id=analysis.site_id,
            inverter_id=analysis.inverter_id,
            alert_type="investigation_needed",
            severity=severity_map.get(analysis.severity, AlertSeverity.MEDIUM),
            title=f"Performance discrepancy detected on {analysis.analysis_date}",
            description=(
                f"Actual production was {abs(analysis.discrepancy_pct):.1f}% "
                f"below forecast ({abs(float(analysis.total_discrepancy_kwh)):.0f} kWh). "
                f"{analysis.investigation_reason}. "
                "Recommend thermal inspection to identify potential issues."
            ),
            source_type="discrepancy",
            source_id=discrepancy_id,
            status=AlertStatus.OPEN
        )

        self.db.add(alert)
        self.db.commit()

        logger.info(
            f"Created investigation alert for site {analysis.site_id}: "
            f"{analysis.investigation_reason}"
        )

    def _create_no_data_result(
        self,
        site_id: UUID,
        analysis_date: date,
        inverter_id: Optional[UUID]
    ) -> DiscrepancyAnalysis:
        """Create placeholder result when data is missing."""
        return DiscrepancyAnalysis(
            site_id=site_id,
            inverter_id=inverter_id,
            analysis_date=analysis_date,
            total_predicted_kwh=Decimal("0"),
            total_actual_kwh=Decimal("0"),
            total_discrepancy_kwh=Decimal("0"),
            discrepancy_pct=0.0,
            hourly_discrepancies=[],
            max_hourly_discrepancy_pct=0.0,
            consecutive_underperformance_hours=0,
            weather_correction_applied=False,
            degradation_factor_applied=None,
            expected_variance_pct=0.0,
            is_anomalous=False,
            severity="unknown",
            investigation_recommended=False,
            investigation_reason="Insufficient data for analysis"
        )

    def run_daily_analysis(
        self,
        analysis_date: Optional[date] = None
    ) -> List[DiscrepancyAnalysis]:
        """
        Run discrepancy analysis for all sites for a given date.

        Args:
            analysis_date: Date to analyze (defaults to yesterday)

        Returns:
            List of DiscrepancyAnalysis results
        """
        if analysis_date is None:
            analysis_date = date.today() - timedelta(days=1)

        sites = self.db.query(Site).all()
        results = []

        for site in sites:
            try:
                analysis = self.analyze_daily(site.id, analysis_date)
                if analysis.severity != "unknown":
                    self.save_discrepancy(analysis)
                results.append(analysis)

                logger.info(
                    f"Site {site.name}: {analysis.discrepancy_pct:.1f}% discrepancy, "
                    f"severity={analysis.severity}"
                )
            except Exception as e:
                logger.error(f"Failed to analyze site {site.name}: {e}")

        return results
