"""
Degradation Calculator - converts thermal anomalies to forecasting degradation factors.

This module implements the Anomaly → Forecast integration path:
1. Reads anomalies from the most recent thermal inspection
2. Calculates weighted energy loss based on type, severity, and confidence
3. Produces a degradation factor (0.0-1.0) that adjusts forecast predictions
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, List
from uuid import UUID
import logging

from sqlalchemy.orm import Session
from sqlalchemy import func

import sys
sys.path.insert(0, '/home/beyex/solar-analysis')

from db.models import (
    Anomaly, AnomalyType, SeverityLevel,
    DegradationFactor, Inspection, Site, Inverter, AnomalyStatus,
    SolarPotentialData
)

logger = logging.getLogger(__name__)


@dataclass
class SolarPotentialValidation:
    """Validation results against Google Solar API baseline."""
    google_yearly_dc_kwh: Decimal
    expected_with_degradation: Decimal
    nameplate_capacity_ratio: Decimal  # Actual vs Google potential
    performance_rating: str  # 'excellent', 'good', 'below_expectations', 'investigate'
    validation_notes: List[str]


@dataclass
class AnomalyImpact:
    """Calculated impact of a single anomaly."""
    anomaly_id: UUID
    anomaly_type: str
    severity: str
    base_energy_loss_pct: Decimal
    severity_multiplier: Decimal
    confidence: Decimal
    adjusted_energy_loss_pct: Decimal
    affected_capacity_kw: Decimal


@dataclass
class DegradationResult:
    """Complete degradation calculation result."""
    site_id: UUID
    inverter_id: Optional[UUID]
    inspection_id: UUID

    total_anomaly_count: int
    critical_count: int
    hot_count: int
    standard_count: int
    minor_count: int

    # Weighted energy loss considering anomaly overlaps
    weighted_energy_loss_pct: Decimal
    confidence_lower: Decimal
    confidence_upper: Decimal

    # Final degradation factor for forecasting
    degradation_factor: Decimal  # 1.0 = no degradation, 0.9 = 10% loss

    # Detailed breakdown
    anomaly_impacts: List[AnomalyImpact]
    calculation_method: str

    # Solar potential validation (Google Solar API)
    solar_validation: Optional[SolarPotentialValidation] = None


class DegradationCalculator:
    """
    Calculates degradation factors from thermal anomaly detections.

    Methodology:
    1. Group anomalies by affected area (panel/inverter)
    2. Apply energy loss % based on anomaly type
    3. Scale by severity multiplier and confidence
    4. Handle overlapping anomalies (don't double-count)
    5. Aggregate to site/inverter level
    """

    # Maximum degradation cap (physical limit - can't lose more than 70%)
    MAX_DEGRADATION_PCT = Decimal("70.0")

    def __init__(self, db: Session):
        self.db = db
        self._anomaly_types = {}
        self._severity_levels = {}
        self._load_lookup_tables()

    def _load_lookup_tables(self):
        """Cache anomaly types and severity levels."""
        for at in self.db.query(AnomalyType).all():
            self._anomaly_types[at.id] = at
        for sl in self.db.query(SeverityLevel).all():
            self._severity_levels[sl.id] = sl

    def calculate_for_inspection(
        self,
        inspection_id: UUID,
        site_capacity_kw: Optional[Decimal] = None,
        use_solar_potential_baseline: bool = True
    ) -> DegradationResult:
        """
        Calculate degradation factor for an entire inspection.

        Args:
            inspection_id: The thermal inspection to analyze
            site_capacity_kw: Total site capacity for weighting (auto-detected if None)
            use_solar_potential_baseline: Whether to validate against Google Solar API potential

        Returns:
            DegradationResult with calculated factors and optional solar validation
        """
        inspection = self.db.query(Inspection).filter(Inspection.id == inspection_id).first()
        if not inspection:
            raise ValueError(f"Inspection {inspection_id} not found")

        # Get site capacity if not provided
        if site_capacity_kw is None:
            site = self.db.query(Site).filter(Site.id == inspection.site_id).first()
            site_capacity_kw = site.capacity_kw if site else Decimal("1000")

        # Get all active anomalies for this inspection
        from db.models import ThermalImage
        anomalies = (
            self.db.query(Anomaly)
            .join(ThermalImage)
            .filter(ThermalImage.inspection_id == inspection_id)
            .filter(Anomaly.status != AnomalyStatus.FALSE_POSITIVE)
            .all()
        )

        if not anomalies:
            return self._create_no_degradation_result(
                inspection.site_id, inspection_id
            )

        # Calculate individual impacts
        impacts = []
        severity_counts = {"Critical": 0, "Hot": 0, "Standard": 0, "Minor": 0}

        for anomaly in anomalies:
            impact = self._calculate_anomaly_impact(anomaly, site_capacity_kw)
            impacts.append(impact)
            if impact.severity in severity_counts:
                severity_counts[impact.severity] += 1

        # Aggregate with overlap handling
        weighted_loss = self._aggregate_losses(impacts, site_capacity_kw)

        # Apply physical limits
        capped_loss = min(weighted_loss, self.MAX_DEGRADATION_PCT)
        degradation_factor = Decimal("1.0") - (capped_loss / 100)

        # Calculate confidence interval based on data quality
        confidence_range = self._estimate_confidence(len(anomalies), impacts)

        # Solar potential validation against Google Solar API
        solar_validation = None
        if use_solar_potential_baseline:
            solar_validation = self._validate_against_solar_potential(
                inspection.site_id,
                site_capacity_kw,
                degradation_factor
            )

        return DegradationResult(
            site_id=inspection.site_id,
            inverter_id=None,  # Site-level calculation
            inspection_id=inspection_id,
            total_anomaly_count=len(anomalies),
            critical_count=severity_counts["Critical"],
            hot_count=severity_counts["Hot"],
            standard_count=severity_counts["Standard"],
            minor_count=severity_counts["Minor"],
            weighted_energy_loss_pct=capped_loss,
            confidence_lower=max(Decimal("0"), capped_loss - confidence_range),
            confidence_upper=min(self.MAX_DEGRADATION_PCT, capped_loss + confidence_range),
            degradation_factor=degradation_factor,
            anomaly_impacts=impacts,
            calculation_method="weighted_severity_adjusted",
            solar_validation=solar_validation
        )

    def _calculate_anomaly_impact(
        self,
        anomaly: Anomaly,
        site_capacity_kw: Decimal
    ) -> AnomalyImpact:
        """Calculate the energy impact of a single anomaly."""
        anomaly_type = self._anomaly_types.get(anomaly.anomaly_type_id)
        severity = self._severity_levels.get(anomaly.severity_id)

        if not anomaly_type or not severity:
            # Default values if lookup fails
            base_loss = Decimal("10.0")
            severity_mult = Decimal("1.0")
            type_name = "Unknown"
            severity_name = "Unknown"
        else:
            base_loss = anomaly_type.energy_loss_pct
            severity_mult = severity.severity_multiplier
            type_name = anomaly_type.name
            severity_name = severity.name

        # Apply severity scaling and confidence
        confidence = Decimal(str(anomaly.confidence)) if anomaly.confidence else Decimal("0.9")
        adjusted_loss = base_loss * severity_mult * confidence

        # Estimate affected capacity
        affected_capacity = self._estimate_affected_capacity(
            anomaly, site_capacity_kw, anomaly_type
        )

        return AnomalyImpact(
            anomaly_id=anomaly.id,
            anomaly_type=type_name,
            severity=severity_name,
            base_energy_loss_pct=base_loss,
            severity_multiplier=severity_mult,
            confidence=confidence,
            adjusted_energy_loss_pct=adjusted_loss,
            affected_capacity_kw=affected_capacity
        )

    def _estimate_affected_capacity(
        self,
        anomaly: Anomaly,
        site_capacity_kw: Decimal,
        anomaly_type: Optional[AnomalyType]
    ) -> Decimal:
        """
        Estimate capacity affected by anomaly based on type.

        Hot_Spot: 1 cell = ~0.01% of typical panel
        Multiple_Cell: ~0.1% of panel
        Sub_Module: 33% of panel (1 of 3 strings)
        Linear_Cell: ~10% of panel
        Short_Circuit: 100% of panel
        """
        # Standard 400W panel
        panel_kw = Decimal("0.4")

        capacity_fractions = {
            "Hot_Spot": Decimal("0.0001"),
            "Multiple_Cell": Decimal("0.001"),
            "Sub_Module": Decimal("0.33"),
            "Linear_Cell": Decimal("0.10"),
            "Short_Circuit": Decimal("1.0"),
        }

        type_name = anomaly_type.name if anomaly_type else "Hot_Spot"
        fraction = capacity_fractions.get(type_name, Decimal("0.001"))

        return panel_kw * fraction

    def _aggregate_losses(
        self,
        impacts: List[AnomalyImpact],
        site_capacity_kw: Decimal
    ) -> Decimal:
        """
        Aggregate losses with overlap handling.

        Uses capacity-weighted averaging to avoid double-counting
        losses on the same equipment.
        """
        if not impacts:
            return Decimal("0")

        total_affected_kw = sum(i.affected_capacity_kw for i in impacts)

        if total_affected_kw <= 0:
            return Decimal("0")

        # Weight losses by affected capacity
        weighted_sum = sum(
            i.adjusted_energy_loss_pct * i.affected_capacity_kw
            for i in impacts
        )

        # Convert to site-level percentage
        avg_loss = weighted_sum / total_affected_kw
        site_fraction = min(total_affected_kw / site_capacity_kw, Decimal("1.0"))

        return avg_loss * site_fraction

    def _estimate_confidence(
        self,
        anomaly_count: int,
        impacts: List[AnomalyImpact]
    ) -> Decimal:
        """
        Estimate confidence interval width based on data quality.

        More anomalies and higher confidence predictions = tighter interval.
        """
        base_uncertainty = Decimal("5.0")  # +/- 5%

        # Reduce uncertainty with more data points
        data_factor = Decimal("1.0") / (1 + Decimal(str(anomaly_count)) * Decimal("0.1"))

        # Factor in average prediction confidence
        if impacts:
            avg_confidence = sum(i.confidence for i in impacts) / len(impacts)
            confidence_factor = Decimal("2.0") - avg_confidence  # Higher confidence = lower factor
        else:
            confidence_factor = Decimal("1.5")

        return base_uncertainty * data_factor * confidence_factor

    def _validate_against_solar_potential(
        self,
        site_id: UUID,
        site_capacity_kw: Decimal,
        degradation_factor: Decimal
    ) -> Optional[SolarPotentialValidation]:
        """
        Validate degradation against Google Solar API potential.

        Compares the theoretical maximum from Google Solar API with
        actual nameplate capacity to identify potential issues.
        """
        # Fetch solar potential data from database
        solar_data = (
            self.db.query(SolarPotentialData)
            .filter(SolarPotentialData.site_id == site_id)
            .first()
        )

        if not solar_data or not solar_data.optimal_yearly_dc_kwh:
            return None

        google_yearly_kwh = Decimal(str(solar_data.optimal_yearly_dc_kwh))

        # Calculate expected production with degradation applied
        # Assume ~1200 sun hours/year for Tamil Nadu (typical value)
        sun_hours_per_year = Decimal("1200")
        theoretical_yearly_kwh = site_capacity_kw * sun_hours_per_year
        expected_with_degradation = theoretical_yearly_kwh * degradation_factor

        # Calculate ratio of actual capacity to Google's potential
        nameplate_ratio = Decimal("0")
        if google_yearly_kwh > 0:
            nameplate_ratio = theoretical_yearly_kwh / google_yearly_kwh

        # Determine performance rating
        validation_notes = []
        if nameplate_ratio >= Decimal("0.95"):
            rating = "excellent"
            validation_notes.append("System performing at or above Google Solar potential")
        elif nameplate_ratio >= Decimal("0.85"):
            rating = "good"
            validation_notes.append("System performing within expected range")
        elif nameplate_ratio >= Decimal("0.70"):
            rating = "below_expectations"
            validation_notes.append("System performing below Google Solar potential")
            if degradation_factor < Decimal("0.95"):
                validation_notes.append("Thermal anomalies may explain some underperformance")
        else:
            rating = "investigate"
            validation_notes.append("Significant gap between actual and theoretical potential")
            validation_notes.append("Consider site survey and equipment inspection")

        # Additional validation checks
        if solar_data.max_panels_count:
            validation_notes.append(
                f"Google estimates max {solar_data.max_panels_count} panels could fit on roof"
            )

        if solar_data.max_sunshine_hours:
            validation_notes.append(
                f"Site receives {float(solar_data.max_sunshine_hours):.0f} sunshine hours/year"
            )

        return SolarPotentialValidation(
            google_yearly_dc_kwh=google_yearly_kwh,
            expected_with_degradation=expected_with_degradation,
            nameplate_capacity_ratio=nameplate_ratio,
            performance_rating=rating,
            validation_notes=validation_notes
        )

    def _create_no_degradation_result(
        self,
        site_id: UUID,
        inspection_id: UUID
    ) -> DegradationResult:
        """Create result for inspection with no anomalies."""
        return DegradationResult(
            site_id=site_id,
            inverter_id=None,
            inspection_id=inspection_id,
            total_anomaly_count=0,
            critical_count=0,
            hot_count=0,
            standard_count=0,
            minor_count=0,
            weighted_energy_loss_pct=Decimal("0"),
            confidence_lower=Decimal("0"),
            confidence_upper=Decimal("0"),
            degradation_factor=Decimal("1.0"),
            anomaly_impacts=[],
            calculation_method="no_anomalies"
        )

    def save_degradation_factor(
        self,
        result: DegradationResult
    ) -> DegradationFactor:
        """Persist degradation factor to database."""
        # Invalidate previous factor for this site
        self.db.query(DegradationFactor).filter(
            DegradationFactor.site_id == result.site_id,
            DegradationFactor.valid_until.is_(None)
        ).update({"valid_until": func.now()})

        # Create new factor
        factor = DegradationFactor(
            site_id=result.site_id,
            inverter_id=result.inverter_id,
            inspection_id=result.inspection_id,
            total_anomaly_count=result.total_anomaly_count,
            critical_count=result.critical_count,
            hot_count=result.hot_count,
            standard_count=result.standard_count,
            minor_count=result.minor_count,
            weighted_energy_loss_pct=result.weighted_energy_loss_pct,
            confidence_interval_lower=result.confidence_lower,
            confidence_interval_upper=result.confidence_upper,
            degradation_factor=result.degradation_factor,
            calculation_method=result.calculation_method,
            calculation_details={
                "impacts": [
                    {
                        "anomaly_id": str(i.anomaly_id),
                        "type": i.anomaly_type,
                        "severity": i.severity,
                        "loss_pct": float(i.adjusted_energy_loss_pct),
                        "confidence": float(i.confidence)
                    }
                    for i in result.anomaly_impacts
                ]
            }
        )

        self.db.add(factor)
        self.db.commit()

        logger.info(
            f"Saved degradation factor {result.degradation_factor:.4f} "
            f"for site {result.site_id}"
        )

        return factor

    def get_current_degradation(
        self,
        site_id: UUID,
        inverter_id: Optional[UUID] = None
    ) -> Optional[DegradationFactor]:
        """Get the currently active degradation factor for a site."""
        query = self.db.query(DegradationFactor).filter(
            DegradationFactor.site_id == site_id,
            DegradationFactor.valid_until.is_(None)
        )

        if inverter_id:
            query = query.filter(DegradationFactor.inverter_id == inverter_id)

        return query.order_by(DegradationFactor.valid_from.desc()).first()
