"""
SQLAlchemy ORM Models for Solar Analysis System.

Defines the database schema for:
- Sites and inverters (from beyex-solar)
- Thermal inspections and anomalies (from ThermalGIS)
- Degradation factors (integration point)
- Forecast discrepancies and alerts (bi-directional feedback)
"""

import uuid
from datetime import datetime, date
from decimal import Decimal
from typing import Optional, List

from sqlalchemy import (
    Column, String, Integer, Float, Boolean, Date, DateTime,
    ForeignKey, Text, Numeric, JSON, Index, UniqueConstraint,
    create_engine, Enum as SQLEnum
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship, sessionmaker
import enum

Base = declarative_base()


# Enums
class AnomalyStatus(enum.Enum):
    DETECTED = "detected"
    CONFIRMED = "confirmed"
    RESOLVED = "resolved"
    FALSE_POSITIVE = "false_positive"


class AlertStatus(enum.Enum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class AlertSeverity(enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


# Site Management
class Site(Base):
    """Solar installation site."""
    __tablename__ = "sites"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(100), nullable=False, unique=True)
    display_name = Column(String(200))
    location_lat = Column(Numeric(10, 7))
    location_lng = Column(Numeric(10, 7))
    capacity_kw = Column(Numeric(10, 2))
    panel_count = Column(Integer)
    installation_date = Column(Date)
    timezone = Column(String(50), default="Asia/Kolkata")
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    inverters = relationship("Inverter", back_populates="site", cascade="all, delete-orphan")
    inspections = relationship("Inspection", back_populates="site", cascade="all, delete-orphan")
    degradation_factors = relationship("DegradationFactor", back_populates="site")
    alerts = relationship("Alert", back_populates="site")

    # Google Solar API relationships
    solar_potential = relationship("SolarPotentialData", back_populates="site", uselist=False)
    shade_analyses = relationship("ShadeAnalysisData", back_populates="site")
    financial_projections = relationship("FinancialProjection", back_populates="site")

    def __repr__(self):
        return f"<Site(name='{self.name}', capacity_kw={self.capacity_kw})>"


class Inverter(Base):
    """Inverter unit at a site."""
    __tablename__ = "inverters"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False)
    inverter_code = Column(String(50), nullable=False)
    capacity_kw = Column(Numeric(10, 2))
    panel_string_count = Column(Integer)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    # Unique constraint
    __table_args__ = (UniqueConstraint("site_id", "inverter_code", name="uq_site_inverter"),)

    # Relationships
    site = relationship("Site", back_populates="inverters")
    anomalies = relationship("Anomaly", back_populates="inverter")
    degradation_factors = relationship("DegradationFactor", back_populates="inverter")

    def __repr__(self):
        return f"<Inverter(code='{self.inverter_code}', site_id={self.site_id})>"


class ZoneInverterMapping(Base):
    """Maps thermal inspection zones to inverters."""
    __tablename__ = "zone_inverter_mappings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    zone_identifier = Column(String(100), nullable=False)
    inverter_id = Column(UUID(as_uuid=True), ForeignKey("inverters.id"), nullable=False)
    panel_range_start = Column(Integer)
    panel_range_end = Column(Integer)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("site_id", "zone_identifier", name="uq_site_zone"),)


# Thermal Inspection
class Inspection(Base):
    """Thermal drone inspection."""
    __tablename__ = "inspections"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    inspection_date = Column(Date, nullable=False)
    operator_name = Column(String(100))
    drone_model = Column(String(50), default="DJI H30T")
    weather_conditions = Column(JSON)
    total_images = Column(Integer)
    status = Column(String(20), default="pending")  # pending, processing, completed, failed
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    completed_at = Column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("site_id", "inspection_date", name="uq_site_date"),)

    # Relationships
    site = relationship("Site", back_populates="inspections")
    images = relationship("ThermalImage", back_populates="inspection", cascade="all, delete-orphan")
    degradation_factors = relationship("DegradationFactor", back_populates="inspection")

    def __repr__(self):
        return f"<Inspection(site_id={self.site_id}, date={self.inspection_date})>"


class ThermalImage(Base):
    """Thermal image from inspection."""
    __tablename__ = "thermal_images"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    inspection_id = Column(UUID(as_uuid=True), ForeignKey("inspections.id", ondelete="CASCADE"), nullable=False)
    thermal_path = Column(String(500), nullable=False)
    rgb_path = Column(String(500))
    captured_at = Column(DateTime(timezone=True))
    exif_data = Column(JSON)
    processing_status = Column(String(20), default="pending")
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    # Relationships
    inspection = relationship("Inspection", back_populates="images")
    anomalies = relationship("Anomaly", back_populates="image", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<ThermalImage(path='{self.thermal_path}')>"


# Anomaly Classification
class AnomalyType(Base):
    """Types of thermal anomalies."""
    __tablename__ = "anomaly_types"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(50), nullable=False, unique=True)
    description = Column(Text)
    energy_loss_pct = Column(Numeric(5, 2), nullable=False)
    energy_loss_min = Column(Numeric(5, 2))
    energy_loss_max = Column(Numeric(5, 2))
    pattern_type = Column(String(20))  # point, cluster, stripe, line, full
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    # Relationships
    anomalies = relationship("Anomaly", back_populates="anomaly_type")

    def __repr__(self):
        return f"<AnomalyType(name='{self.name}', loss={self.energy_loss_pct}%)>"


class SeverityLevel(Base):
    """Severity classification based on temperature differential."""
    __tablename__ = "severity_levels"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(20), nullable=False, unique=True)
    min_delta_t = Column(Numeric(5, 2))
    max_delta_t = Column(Numeric(5, 2))
    priority = Column(Integer, nullable=False)  # 1=highest
    action_required = Column(Text)
    severity_multiplier = Column(Numeric(3, 2), default=1.0)

    # Relationships
    anomalies = relationship("Anomaly", back_populates="severity")

    def __repr__(self):
        return f"<SeverityLevel(name='{self.name}', priority={self.priority})>"


class Anomaly(Base):
    """Detected thermal anomaly."""
    __tablename__ = "anomalies"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    image_id = Column(UUID(as_uuid=True), ForeignKey("thermal_images.id", ondelete="CASCADE"), nullable=False)
    inverter_id = Column(UUID(as_uuid=True), ForeignKey("inverters.id"))
    anomaly_type_id = Column(Integer, ForeignKey("anomaly_types.id"), nullable=False)
    severity_id = Column(Integer, ForeignKey("severity_levels.id"), nullable=False)

    # Location within image
    bbox = Column(JSON, nullable=False)  # {x, y, width, height}
    panel_row = Column(Integer)
    panel_col = Column(Integer)
    cell_row = Column(Integer)
    cell_col = Column(Integer)

    # Measurements
    delta_t = Column(Numeric(6, 2), nullable=False)
    mean_temp = Column(Numeric(6, 2))
    max_temp = Column(Numeric(6, 2))
    baseline_temp = Column(Numeric(6, 2))

    # ML outputs
    confidence = Column(Numeric(5, 4), nullable=False)
    feature_vector = Column(JSON)  # 30-dimension feature vector

    # Energy impact (calculated)
    estimated_energy_loss_pct = Column(Numeric(5, 2))
    affected_capacity_kw = Column(Numeric(8, 2))

    # Status tracking
    status = Column(SQLEnum(AnomalyStatus), default=AnomalyStatus.DETECTED)
    resolved_at = Column(DateTime(timezone=True))
    resolution_notes = Column(Text)

    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)

    # Indexes
    __table_args__ = (
        Index("idx_anomalies_image", "image_id"),
        Index("idx_anomalies_type", "anomaly_type_id"),
        Index("idx_anomalies_severity", "severity_id"),
        Index("idx_anomalies_status", "status"),
        Index("idx_anomalies_inverter", "inverter_id"),
    )

    # Relationships
    image = relationship("ThermalImage", back_populates="anomalies")
    inverter = relationship("Inverter", back_populates="anomalies")
    anomaly_type = relationship("AnomalyType", back_populates="anomalies")
    severity = relationship("SeverityLevel", back_populates="anomalies")

    def __repr__(self):
        return f"<Anomaly(type={self.anomaly_type_id}, delta_t={self.delta_t}, confidence={self.confidence})>"


# Integration: Degradation Factors
class DegradationFactor(Base):
    """Calculated degradation factor from thermal anomalies."""
    __tablename__ = "degradation_factors"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    inverter_id = Column(UUID(as_uuid=True), ForeignKey("inverters.id"))  # NULL = site-level
    inspection_id = Column(UUID(as_uuid=True), ForeignKey("inspections.id"), nullable=False)

    # Anomaly counts
    total_anomaly_count = Column(Integer, nullable=False, default=0)
    critical_count = Column(Integer, default=0)
    hot_count = Column(Integer, default=0)
    standard_count = Column(Integer, default=0)
    minor_count = Column(Integer, default=0)

    # Aggregated energy loss
    weighted_energy_loss_pct = Column(Numeric(6, 3), nullable=False)
    confidence_interval_lower = Column(Numeric(6, 3))
    confidence_interval_upper = Column(Numeric(6, 3))

    # For forecasting integration
    degradation_factor = Column(Numeric(6, 4), nullable=False)  # 0.95 = 5% loss
    valid_from = Column(DateTime(timezone=True), default=datetime.utcnow)
    valid_until = Column(DateTime(timezone=True))  # NULL = current

    calculation_method = Column(String(50), default="weighted_average")
    calculation_details = Column(JSON)

    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    # Indexes
    __table_args__ = (
        Index("idx_degradation_site", "site_id"),
        Index("idx_degradation_inverter", "inverter_id"),
        Index("idx_degradation_validity", "valid_from", "valid_until"),
    )

    # Relationships
    site = relationship("Site", back_populates="degradation_factors")
    inverter = relationship("Inverter", back_populates="degradation_factors")
    inspection = relationship("Inspection", back_populates="degradation_factors")

    def __repr__(self):
        return f"<DegradationFactor(site={self.site_id}, factor={self.degradation_factor})>"


# Forecasting Metadata
class ForecastRun(Base):
    """Forecast run metadata."""
    __tablename__ = "forecast_runs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    inverter_id = Column(UUID(as_uuid=True), ForeignKey("inverters.id"))

    run_date = Column(Date, nullable=False)
    forecast_horizon_hours = Column(Integer, default=24)

    # Model info
    model_version = Column(String(50))
    weather_correction_applied = Column(Boolean, default=True)
    degradation_factor_applied = Column(Numeric(6, 4))

    # Performance metrics
    mape = Column(Numeric(6, 2))
    rmse = Column(Numeric(10, 2))
    mae = Column(Numeric(10, 2))

    # Reference to pickle data
    pickle_file_path = Column(String(500))

    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    # Relationships
    discrepancies = relationship("ForecastDiscrepancy", back_populates="forecast_run")


class ForecastDiscrepancy(Base):
    """Forecast vs actual discrepancy."""
    __tablename__ = "forecast_discrepancies"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    forecast_run_id = Column(UUID(as_uuid=True), ForeignKey("forecast_runs.id"), nullable=False)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    inverter_id = Column(UUID(as_uuid=True), ForeignKey("inverters.id"))

    discrepancy_date = Column(Date, nullable=False)
    discrepancy_hour = Column(Integer)  # 0-23, NULL = daily aggregate

    # Measurements
    predicted_kwh = Column(Numeric(12, 2), nullable=False)
    actual_kwh = Column(Numeric(12, 2), nullable=False)
    discrepancy_kwh = Column(Numeric(12, 2), nullable=False)
    discrepancy_pct = Column(Numeric(6, 2), nullable=False)

    # Analysis
    weather_factor_applied = Column(Boolean, default=True)
    expected_variance_pct = Column(Numeric(6, 2))
    is_anomalous = Column(Boolean, default=False)

    # Investigation trigger
    investigation_triggered = Column(Boolean, default=False)
    investigation_reason = Column(Text)

    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    # Indexes
    __table_args__ = (
        Index("idx_discrepancy_site_date", "site_id", "discrepancy_date"),
        Index("idx_discrepancy_anomalous", "is_anomalous"),
    )

    # Relationships
    forecast_run = relationship("ForecastRun", back_populates="discrepancies")


# Alerts
class Alert(Base):
    """System alerts for investigation."""
    __tablename__ = "alerts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    inverter_id = Column(UUID(as_uuid=True), ForeignKey("inverters.id"))

    alert_type = Column(String(50), nullable=False)  # thermal_critical, forecast_discrepancy, etc.
    severity = Column(SQLEnum(AlertSeverity), nullable=False)

    title = Column(String(200), nullable=False)
    description = Column(Text)

    # Source reference
    source_type = Column(String(50))  # anomaly, discrepancy, manual
    source_id = Column(UUID(as_uuid=True))

    # Status
    status = Column(SQLEnum(AlertStatus), default=AlertStatus.OPEN)
    acknowledged_by = Column(String(100))
    acknowledged_at = Column(DateTime(timezone=True))
    resolved_by = Column(String(100))
    resolved_at = Column(DateTime(timezone=True))
    resolution_notes = Column(Text)

    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)

    # Indexes
    __table_args__ = (
        Index("idx_alerts_site", "site_id"),
        Index("idx_alerts_status", "status"),
        Index("idx_alerts_severity", "severity"),
        Index("idx_alerts_created", "created_at"),
    )

    # Relationships
    site = relationship("Site", back_populates="alerts")

    def __repr__(self):
        return f"<Alert(type='{self.alert_type}', severity={self.severity}, status={self.status})>"


# Google Solar API Integration
class SolarPotentialData(Base):
    """Cached Google Solar API Building Insights per site."""
    __tablename__ = "solar_potential_data"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, unique=True)

    # Building Insights data
    max_panels_count = Column(Integer)
    max_sunshine_hours = Column(Numeric(10, 2))
    roof_area_m2 = Column(Numeric(10, 2))
    imagery_quality = Column(String(20))  # HIGH, MEDIUM, LOW

    # Optimal configuration for site capacity
    optimal_panels_count = Column(Integer)
    optimal_yearly_dc_kwh = Column(Numeric(12, 2))

    # Building center coordinates (from Google)
    building_lat = Column(Numeric(10, 7))
    building_lng = Column(Numeric(10, 7))

    # Panel configurations (JSON array of all configs)
    panel_configs = Column(JSON)

    # Carbon offset
    carbon_offset_factor_kg_per_mwh = Column(Numeric(10, 2))

    # Metadata
    fetched_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    expires_at = Column(DateTime(timezone=True))  # 30 days from fetch
    raw_response = Column(JSON)  # Full API response for debugging

    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    site = relationship("Site", back_populates="solar_potential")

    def __repr__(self):
        return f"<SolarPotentialData(site_id={self.site_id}, max_panels={self.max_panels_count})>"


class ShadeAnalysisData(Base):
    """Cached shade analysis from Google Solar API Data Layers."""
    __tablename__ = "shade_analysis_data"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False)

    # Date parameters
    analysis_month = Column(Integer, nullable=False)  # 1-12
    analysis_day = Column(Integer, nullable=False)    # 1-31

    # Hourly shade percentages (JSON: {"0": 100, "6": 80, "12": 5, ...})
    hourly_shade_pct = Column(JSON, nullable=False)

    # Summary statistics
    peak_sun_hours = Column(Numeric(6, 2))   # Hours with <10% shade
    avg_shade_pct = Column(Numeric(5, 2))    # Average shade during daylight

    fetched_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("site_id", "analysis_month", "analysis_day", name="uq_site_shade_date"),
        Index("idx_shade_site", "site_id"),
    )

    # Relationships
    site = relationship("Site", back_populates="shade_analyses")

    def __repr__(self):
        return f"<ShadeAnalysisData(site_id={self.site_id}, month={self.analysis_month}, day={self.analysis_day})>"


class FinancialProjection(Base):
    """Financial projections combining Google potential + actual production."""
    __tablename__ = "financial_projections"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False)

    # Input parameters
    electricity_rate_per_kwh = Column(Numeric(8, 4))  # USD/kWh
    system_cost = Column(Numeric(14, 2))              # Total installation cost
    panel_count = Column(Integer)

    # Google potential baseline
    google_yearly_kwh = Column(Numeric(12, 2))

    # Actual performance (from historical data)
    actual_yearly_kwh = Column(Numeric(12, 2))
    data_period_days = Column(Integer)  # Days of actual data used

    # Performance metrics
    performance_ratio = Column(Numeric(5, 4))  # actual/google (0.0-1.0)
    capacity_factor = Column(Numeric(5, 4))    # actual vs nameplate

    # Financial projections
    yearly_savings = Column(Numeric(12, 2))
    payback_years = Column(Numeric(6, 2))
    roi_20_years_pct = Column(Numeric(8, 2))
    lifetime_savings = Column(Numeric(14, 2))  # 25-year projection

    # Degradation-adjusted projections
    degradation_factor_applied = Column(Numeric(6, 4))
    adjusted_yearly_savings = Column(Numeric(12, 2))
    adjusted_payback_years = Column(Numeric(6, 2))

    # Carbon impact
    yearly_co2_offset_kg = Column(Numeric(12, 2))
    lifetime_co2_offset_kg = Column(Numeric(14, 2))

    calculated_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    __table_args__ = (
        Index("idx_financial_site", "site_id"),
    )

    # Relationships
    site = relationship("Site", back_populates="financial_projections")

    def __repr__(self):
        return f"<FinancialProjection(site_id={self.site_id}, payback={self.payback_years}y)>"


# SCADA Data Models (synced from MySQL)
class InverterReading(Base):
    """Inverter readings synced from SCADA system."""
    __tablename__ = "inverter_readings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False)

    # Timestamp
    recorded_at = Column(DateTime(timezone=True), nullable=False)

    # Power metrics
    active_power_kw = Column(Numeric(10, 2))
    reactive_power_kvar = Column(Numeric(10, 2))
    dc_power_kw = Column(Numeric(10, 2))

    # Grid metrics
    grid_voltage = Column(Numeric(8, 2))
    grid_frequency = Column(Numeric(6, 2))
    grid_current = Column(Numeric(8, 2))

    # Energy production
    daily_kwh = Column(Numeric(12, 2))
    total_kwh = Column(Numeric(14, 2))

    # Environment
    ambient_temperature = Column(Numeric(6, 2))
    inverter_efficiency = Column(Numeric(5, 2))

    # Source reference
    source_id = Column(Integer)  # Original ID from MySQL

    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    __table_args__ = (
        Index("idx_inverter_readings_site_time", "site_id", "recorded_at"),
    )


class SensorReading(Base):
    """Sensor readings synced from SCADA system."""
    __tablename__ = "sensor_readings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False)

    # Timestamp
    recorded_at = Column(DateTime(timezone=True), nullable=False)

    # Sensor data
    sensor_name = Column(String(100), nullable=False)  # Temperature, Humidity, Pressure
    value = Column(Numeric(12, 4), nullable=False)
    value_type = Column(String(50))  # Unit or type

    # Source reference
    source_id = Column(Integer)  # Original ID from MySQL

    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    __table_args__ = (
        Index("idx_sensor_readings_site_time", "site_id", "recorded_at"),
        Index("idx_sensor_readings_name", "sensor_name"),
    )


class ProductionDaily(Base):
    """Daily aggregated production data."""
    __tablename__ = "production_daily"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id = Column(UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False)

    # Date
    production_date = Column(Date, nullable=False)

    # Production metrics
    total_kwh = Column(Numeric(12, 2))
    peak_power_kw = Column(Numeric(10, 2))
    avg_power_kw = Column(Numeric(10, 2))

    # Weather averages
    avg_temperature = Column(Numeric(6, 2))
    avg_humidity = Column(Numeric(5, 2))

    # Efficiency
    capacity_factor = Column(Numeric(5, 4))
    performance_ratio = Column(Numeric(5, 4))

    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("site_id", "production_date", name="uq_production_daily"),
        Index("idx_production_site_date", "site_id", "production_date"),
    )


# Database initialization
def init_db(database_url: str):
    """Initialize database and create tables."""
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    return engine


def get_session(engine):
    """Create a new database session."""
    Session = sessionmaker(bind=engine)
    return Session()


def seed_reference_data(session):
    """Seed anomaly types and severity levels."""
    # Anomaly types
    anomaly_types = [
        AnomalyType(name="Hot_Spot", description="Single cell overheating",
                    energy_loss_pct=25.0, energy_loss_min=20.0, energy_loss_max=35.0,
                    pattern_type="point"),
        AnomalyType(name="Multiple_Cell", description="Multiple cells overheating in cluster",
                    energy_loss_pct=30.0, energy_loss_min=25.0, energy_loss_max=45.0,
                    pattern_type="cluster"),
        AnomalyType(name="Sub_Module", description="Full sub-string open circuit",
                    energy_loss_pct=66.0, energy_loss_min=50.0, energy_loss_max=75.0,
                    pattern_type="stripe"),
        AnomalyType(name="Linear_Cell", description="Cells along busbar failing",
                    energy_loss_pct=20.0, energy_loss_min=15.0, energy_loss_max=30.0,
                    pattern_type="line"),
        AnomalyType(name="Short_Circuit", description="Full module short circuit",
                    energy_loss_pct=100.0, energy_loss_min=100.0, energy_loss_max=100.0,
                    pattern_type="full"),
    ]

    # Severity levels
    severity_levels = [
        SeverityLevel(name="Minor", min_delta_t=0, max_delta_t=3.0, priority=4,
                      action_required="Monitor in next inspection", severity_multiplier=0.5),
        SeverityLevel(name="Standard", min_delta_t=3.0, max_delta_t=10.0, priority=3,
                      action_required="Schedule maintenance within 30 days", severity_multiplier=1.0),
        SeverityLevel(name="Hot", min_delta_t=10.0, max_delta_t=25.0, priority=2,
                      action_required="Schedule maintenance within 7 days", severity_multiplier=1.5),
        SeverityLevel(name="Critical", min_delta_t=25.0, max_delta_t=None, priority=1,
                      action_required="Immediate attention required", severity_multiplier=2.0),
    ]

    for at in anomaly_types:
        existing = session.query(AnomalyType).filter_by(name=at.name).first()
        if not existing:
            session.add(at)

    for sl in severity_levels:
        existing = session.query(SeverityLevel).filter_by(name=sl.name).first()
        if not existing:
            session.add(sl)

    session.commit()
