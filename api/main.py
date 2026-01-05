"""
Unified FastAPI for Solar Analysis System.

Integrates:
- Thermal anomaly detection (ThermalGIS)
- Energy forecasting (beyex-solar)
- Reconciliation (degradation + discrepancy detection)
"""

import os
import sys
from datetime import date, datetime
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()
from decimal import Decimal
from typing import Optional, List
from uuid import UUID

from fastapi import FastAPI, HTTPException, Depends, Query, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker, joinedload, selectinload

# Add project root to path
sys.path.insert(0, '/home/beyex/solar-analysis')

from db.models import (
    Base, Site, Inverter, Inspection, ThermalImage, Anomaly,
    AnomalyType, SeverityLevel, DegradationFactor, ForecastRun,
    ForecastDiscrepancy, Alert, AnomalyStatus, AlertStatus, AlertSeverity,
    SolarPotentialData, ShadeAnalysisData, FinancialProjection,
    seed_reference_data
)
from reconciliation import DegradationCalculator, DiscrepancyDetector

# Google Solar API integration
try:
    from solar_api import GoogleSolarClient
    from solar_api.models import BuildingInsights
    SOLAR_API_AVAILABLE = True
except ImportError:
    SOLAR_API_AVAILABLE = False

# Alternative solar data sources (PVGIS, Open-Meteo, Weather API)
try:
    from solar_api.alternative_sources import AlternativeSolarClient, get_solar_potential_for_india
    ALTERNATIVE_SOLAR_AVAILABLE = True
except ImportError:
    ALTERNATIVE_SOLAR_AVAILABLE = False

# Database setup
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "sqlite:////home/beyex/solar-analysis/data/solar_analysis.db"
)

# SQLite needs check_same_thread=False for FastAPI
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """Database session dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# FastAPI app
app = FastAPI(
    title="Solar Analysis System API",
    description="Unified API for thermal anomaly detection, energy forecasting, and reconciliation",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS middleware - use environment variable for allowed origins
DEFAULT_ORIGINS = "http://localhost:5173,http://localhost:5176,http://localhost:3000,http://srv1182897.hstgr.cloud:5175,http://srv1182897.hstgr.cloud:5176,http://srv1182897.hstgr.cloud:3000"
ALLOWED_ORIGINS = os.getenv("API_ALLOWED_ORIGINS", DEFAULT_ORIGINS).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


# ============================================================================
# Pydantic Models
# ============================================================================

class SiteResponse(BaseModel):
    id: UUID
    name: str
    capacity_kw: Optional[float] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    installation_date: Optional[str] = None
    created_at: Optional[str] = None

    class Config:
        from_attributes = True


class InverterResponse(BaseModel):
    id: UUID
    site_id: UUID
    inverter_number: int
    capacity_kw: Optional[float]
    model: Optional[str]

    class Config:
        from_attributes = True


class AnomalyResponse(BaseModel):
    id: UUID
    anomaly_type: str
    severity: str
    confidence: float
    temperature_delta: Optional[float]
    energy_loss_pct: Optional[float]
    status: str
    notes: Optional[str]

    class Config:
        from_attributes = True


class InspectionResponse(BaseModel):
    id: UUID
    site_id: UUID
    inspection_date: date
    drone_model: Optional[str]
    total_images: int
    total_anomalies: int
    status: str

    class Config:
        from_attributes = True


class DegradationResponse(BaseModel):
    site_id: UUID
    inverter_id: Optional[UUID]
    inspection_id: UUID
    total_anomaly_count: int
    critical_count: int
    hot_count: int
    standard_count: int
    minor_count: int
    weighted_energy_loss_pct: float
    degradation_factor: float
    confidence_lower: float
    confidence_upper: float
    valid_from: datetime
    calculation_method: str

    class Config:
        from_attributes = True


class DiscrepancyResponse(BaseModel):
    id: UUID
    site_id: UUID
    analysis_date: date
    predicted_kwh: float
    actual_kwh: float
    discrepancy_pct: float
    is_underperformance: bool
    severity: str
    investigation_triggered: bool

    class Config:
        from_attributes = True


class AlertResponse(BaseModel):
    id: UUID
    site_id: UUID
    alert_type: str
    severity: str
    title: str
    description: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class ForecastRequest(BaseModel):
    date: Optional[str] = Field(None, description="Date to forecast (YYYY-MM-DD)")
    apply_degradation: bool = Field(True, description="Apply thermal degradation factors")
    apply_weather_correction: bool = Field(True, description="Apply ML weather correction")


class ForecastResponse(BaseModel):
    total_base_kwh: float
    total_adjusted_kwh: float
    total_degradation_loss_kwh: float
    overall_degradation_pct: float
    num_predictions: int
    num_sites: int
    forecast_date: Optional[str]


class CalculateDegradationRequest(BaseModel):
    inspection_id: UUID
    site_capacity_kw: Optional[float] = None


class RunDiscrepancyRequest(BaseModel):
    analysis_date: str = Field(..., description="Date to analyze (YYYY-MM-DD)")


# ============================================================================
# Helper Functions
# ============================================================================

def get_site_or_404(db: Session, site_id: UUID) -> Site:
    """Get a site by ID or raise 404."""
    site = db.query(Site).filter(Site.id == site_id).first()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    return site


def get_inspection_or_404(db: Session, inspection_id: UUID) -> Inspection:
    """Get an inspection by ID or raise 404."""
    inspection = db.query(Inspection).filter(Inspection.id == inspection_id).first()
    if not inspection:
        raise HTTPException(status_code=404, detail="Inspection not found")
    return inspection


def build_anomaly_response(anomaly: Anomaly, anomaly_type: AnomalyType, severity: SeverityLevel) -> AnomalyResponse:
    """Build a standardized anomaly response."""
    return AnomalyResponse(
        id=anomaly.id,
        anomaly_type=anomaly_type.name if anomaly_type else "Unknown",
        severity=severity.name if severity else "Unknown",
        confidence=float(anomaly.confidence) if anomaly.confidence else 0.9,
        temperature_delta=float(anomaly.delta_t) if anomaly.delta_t else None,
        energy_loss_pct=float(anomaly_type.energy_loss_pct) if anomaly_type and anomaly_type.energy_loss_pct else None,
        status=anomaly.status.value if hasattr(anomaly.status, 'value') else str(anomaly.status),
        notes=anomaly.resolution_notes
    )


# ============================================================================
# Health Check & Config
# ============================================================================

@app.get("/health")
async def health_check():
    """System health check."""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "components": {
            "thermal": "operational",
            "forecasting": "operational",
            "reconciliation": "operational"
        }
    }


@app.get("/api/v1/config")
async def get_client_config():
    """Return client-safe configuration including API keys."""
    google_maps_key = os.getenv("GOOGLE_MAPS_API_KEY", "")
    return {
        "google_maps_api_key": google_maps_key,
        "features": {
            "solar_api_available": SOLAR_API_AVAILABLE,
            "alternative_solar_available": ALTERNATIVE_SOLAR_AVAILABLE
        }
    }


# ============================================================================
# Sites Endpoints
# ============================================================================

@app.get("/api/v1/sites", response_model=List[SiteResponse])
async def list_sites(db: Session = Depends(get_db)):
    """List all solar sites."""
    sites = db.query(Site).order_by(Site.name).all()
    return [
        SiteResponse(
            id=s.id,
            name=s.name,
            capacity_kw=float(s.capacity_kw) if s.capacity_kw else None,
            latitude=float(s.location_lat) if s.location_lat else None,
            longitude=float(s.location_lng) if s.location_lng else None,
            installation_date=s.installation_date.isoformat() if s.installation_date else None,
            created_at=s.created_at.isoformat() if s.created_at else None
        )
        for s in sites
    ]


@app.get("/api/v1/sites/{site_id}", response_model=SiteResponse)
async def get_site(site_id: UUID, db: Session = Depends(get_db)):
    """Get site details."""
    site = db.query(Site).filter(Site.id == site_id).first()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    return SiteResponse(
        id=site.id,
        name=site.name,
        capacity_kw=float(site.capacity_kw) if site.capacity_kw else None,
        latitude=float(site.location_lat) if site.location_lat else None,
        longitude=float(site.location_lng) if site.location_lng else None,
        installation_date=site.installation_date.isoformat() if site.installation_date else None,
        created_at=site.created_at.isoformat() if site.created_at else None
    )


@app.get("/api/v1/sites/{site_id}/inverters", response_model=List[InverterResponse])
async def list_site_inverters(site_id: UUID, db: Session = Depends(get_db)):
    """List inverters for a site."""
    inverters = db.query(Inverter).filter(Inverter.site_id == site_id).all()
    return [
        InverterResponse(
            id=i.id,
            site_id=i.site_id,
            inverter_number=i.inverter_number,
            capacity_kw=float(i.capacity_kw) if i.capacity_kw else None,
            model=i.model
        )
        for i in inverters
    ]


# ============================================================================
# Thermal Inspection Endpoints
# ============================================================================

@app.get("/api/v1/inspections", response_model=List[InspectionResponse])
async def list_inspections(
    site_id: Optional[UUID] = None,
    limit: int = Query(default=10, le=100),
    db: Session = Depends(get_db)
):
    """List thermal inspections."""
    # Eager load images and anomalies to avoid N+1 queries
    query = db.query(Inspection).options(
        selectinload(Inspection.images).selectinload(ThermalImage.anomalies)
    )
    if site_id:
        query = query.filter(Inspection.site_id == site_id)
    inspections = query.order_by(Inspection.inspection_date.desc()).limit(limit).all()

    return [
        InspectionResponse(
            id=i.id,
            site_id=i.site_id,
            inspection_date=i.inspection_date,
            drone_model=i.drone_model,
            total_images=len(i.images),
            total_anomalies=sum(len(img.anomalies) for img in i.images),
            status=i.status.value if hasattr(i.status, 'value') else str(i.status)
        )
        for i in inspections
    ]


@app.get("/api/v1/inspections/{inspection_id}/anomalies", response_model=List[AnomalyResponse])
async def list_inspection_anomalies(
    inspection_id: UUID,
    db: Session = Depends(get_db)
):
    """List anomalies for an inspection."""
    # Eager load all related data to avoid N+1 queries
    inspection = db.query(Inspection).options(
        selectinload(Inspection.images).selectinload(ThermalImage.anomalies).joinedload(Anomaly.anomaly_type),
        selectinload(Inspection.images).selectinload(ThermalImage.anomalies).joinedload(Anomaly.severity)
    ).filter(Inspection.id == inspection_id).first()

    if not inspection:
        raise HTTPException(status_code=404, detail="Inspection not found")

    responses = []
    for image in inspection.images:
        for anomaly in image.anomalies:
            responses.append(build_anomaly_response(
                anomaly,
                anomaly.anomaly_type,
                anomaly.severity
            ))

    return responses


@app.get("/api/v1/sites/{site_id}/anomalies", response_model=List[AnomalyResponse])
async def list_site_anomalies(
    site_id: UUID,
    db: Session = Depends(get_db)
):
    """List all anomalies for a site across all inspections."""
    # Use helper function for site validation
    get_site_or_404(db, site_id)

    # Eager load all related data to avoid N+1 queries
    inspections = db.query(Inspection).options(
        selectinload(Inspection.images).selectinload(ThermalImage.anomalies).joinedload(Anomaly.anomaly_type),
        selectinload(Inspection.images).selectinload(ThermalImage.anomalies).joinedload(Anomaly.severity)
    ).filter(Inspection.site_id == site_id).all()

    responses = []
    for inspection in inspections:
        for image in inspection.images:
            for anomaly in image.anomalies:
                responses.append(build_anomaly_response(
                    anomaly,
                    anomaly.anomaly_type,
                    anomaly.severity
                ))

    # Return empty array if no anomalies found (not 404)
    return responses


# ============================================================================
# Forecasting Endpoints
# ============================================================================

@app.get("/api/v1/forecast/{site_id}")
async def get_site_forecast(
    site_id: UUID,
    date: Optional[str] = None,
    apply_degradation: bool = True,
    db: Session = Depends(get_db)
):
    """
    Get energy forecast for a site.

    Applies thermal degradation factors when available.
    """
    site = db.query(Site).filter(Site.id == site_id).first()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")

    # Get current degradation factor if applying
    degradation_factor = 1.0
    if apply_degradation:
        current_factor = db.query(DegradationFactor).filter(
            DegradationFactor.site_id == site_id,
            DegradationFactor.valid_until.is_(None)
        ).first()
        if current_factor:
            degradation_factor = float(current_factor.degradation_factor)

    # For now, return mock forecast structure
    # TODO: Integrate with actual forecasting model
    return {
        "site_id": str(site_id),
        "site_name": site.name,
        "forecast_date": date or str(datetime.now().date()),
        "degradation_factor": degradation_factor,
        "degradation_applied": apply_degradation,
        "forecast": {
            "base_kwh": 1000.0,  # Placeholder
            "adjusted_kwh": 1000.0 * degradation_factor,
            "degradation_loss_kwh": 1000.0 * (1 - degradation_factor)
        },
        "message": "Actual forecasting requires forecast data files"
    }


# ============================================================================
# Reconciliation Endpoints
# ============================================================================

@app.get("/api/v1/reconciliation/degradation/{site_id}", response_model=Optional[DegradationResponse])
async def get_current_degradation(
    site_id: UUID,
    inverter_id: Optional[UUID] = None,
    db: Session = Depends(get_db)
):
    """Get current degradation factor for a site."""
    calculator = DegradationCalculator(db)
    factor = calculator.get_current_degradation(site_id, inverter_id)

    if not factor:
        return None

    return DegradationResponse(
        site_id=factor.site_id,
        inverter_id=factor.inverter_id,
        inspection_id=factor.inspection_id,
        total_anomaly_count=factor.total_anomaly_count,
        critical_count=factor.critical_count,
        hot_count=factor.hot_count,
        standard_count=factor.standard_count,
        minor_count=factor.minor_count,
        weighted_energy_loss_pct=float(factor.weighted_energy_loss_pct),
        degradation_factor=float(factor.degradation_factor),
        confidence_lower=float(factor.confidence_interval_lower),
        confidence_upper=float(factor.confidence_interval_upper),
        valid_from=factor.valid_from,
        calculation_method=factor.calculation_method
    )


@app.post("/api/v1/reconciliation/degradation/calculate")
async def calculate_degradation(
    request: CalculateDegradationRequest,
    db: Session = Depends(get_db)
):
    """Calculate and save degradation factor from inspection."""
    calculator = DegradationCalculator(db)

    try:
        result = calculator.calculate_for_inspection(
            request.inspection_id,
            Decimal(str(request.site_capacity_kw)) if request.site_capacity_kw else None
        )
        factor = calculator.save_degradation_factor(result)

        return {
            "status": "success",
            "degradation_factor": float(result.degradation_factor),
            "weighted_energy_loss_pct": float(result.weighted_energy_loss_pct),
            "total_anomalies": result.total_anomaly_count,
            "breakdown": {
                "critical": result.critical_count,
                "hot": result.hot_count,
                "standard": result.standard_count,
                "minor": result.minor_count
            },
            "factor_id": str(factor.id)
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Calculation failed: {str(e)}")


@app.get("/api/v1/reconciliation/discrepancies", response_model=List[DiscrepancyResponse])
async def list_discrepancies(
    site_id: Optional[UUID] = None,
    severity: Optional[str] = None,
    limit: int = Query(default=50, le=200),
    db: Session = Depends(get_db)
):
    """List forecast discrepancies."""
    query = db.query(ForecastDiscrepancy)

    if site_id:
        query = query.filter(ForecastDiscrepancy.site_id == site_id)
    if severity:
        query = query.filter(ForecastDiscrepancy.severity == severity)

    discrepancies = query.order_by(
        ForecastDiscrepancy.analysis_date.desc()
    ).limit(limit).all()

    return [
        DiscrepancyResponse(
            id=d.id,
            site_id=d.site_id,
            analysis_date=d.analysis_date,
            predicted_kwh=float(d.predicted_kwh),
            actual_kwh=float(d.actual_kwh),
            discrepancy_pct=float(d.discrepancy_pct),
            is_underperformance=d.is_underperformance,
            severity=d.severity,
            investigation_triggered=d.investigation_triggered
        )
        for d in discrepancies
    ]


@app.post("/api/v1/reconciliation/discrepancies/analyze")
async def analyze_discrepancies(
    request: RunDiscrepancyRequest,
    db: Session = Depends(get_db)
):
    """Run discrepancy analysis for a date."""
    detector = DiscrepancyDetector(db)

    try:
        analysis_date = datetime.strptime(request.analysis_date, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")

    results = detector.run_daily_analysis(analysis_date)

    return {
        "status": "success",
        "analysis_date": request.analysis_date,
        "sites_analyzed": len(results),
        "alerts_created": sum(
            1 for r in results.values()
            if r and r.get("investigation_triggered", False)
        ),
        "results": {
            str(site_id): result
            for site_id, result in results.items()
        }
    }


# ============================================================================
# Alerts Endpoints
# ============================================================================

@app.get("/api/v1/alerts", response_model=List[AlertResponse])
async def list_alerts(
    site_id: Optional[UUID] = None,
    status: Optional[str] = None,
    severity: Optional[str] = None,
    limit: int = Query(default=50, le=200),
    db: Session = Depends(get_db)
):
    """List investigation alerts."""
    query = db.query(Alert)

    if site_id:
        query = query.filter(Alert.site_id == site_id)
    if status:
        query = query.filter(Alert.status == AlertStatus(status))
    if severity:
        query = query.filter(Alert.severity == AlertSeverity(severity))

    alerts = query.order_by(Alert.created_at.desc()).limit(limit).all()

    return [
        AlertResponse(
            id=a.id,
            site_id=a.site_id,
            alert_type=a.alert_type,
            severity=a.severity.value,
            title=a.title,
            description=a.description,
            status=a.status.value,
            created_at=a.created_at
        )
        for a in alerts
    ]


@app.patch("/api/v1/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(
    alert_id: UUID,
    db: Session = Depends(get_db)
):
    """Acknowledge an alert."""
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")

    alert.status = AlertStatus.ACKNOWLEDGED
    alert.acknowledged_at = datetime.utcnow()
    db.commit()

    return {"status": "acknowledged", "alert_id": str(alert_id)}


@app.patch("/api/v1/alerts/{alert_id}/resolve")
async def resolve_alert(
    alert_id: UUID,
    resolution_notes: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Resolve an alert."""
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")

    alert.status = AlertStatus.RESOLVED
    alert.resolved_at = datetime.utcnow()
    if resolution_notes:
        alert.resolution_notes = resolution_notes
    db.commit()

    return {"status": "resolved", "alert_id": str(alert_id)}


# ============================================================================
# Google Solar API Endpoints
# ============================================================================

class SolarPotentialResponse(BaseModel):
    """Response model for solar potential data."""
    id: Optional[UUID] = None
    site_id: UUID
    max_panels_count: Optional[int] = None
    max_sunshine_hours: Optional[float] = None
    roof_area_m2: Optional[float] = None
    optimal_yearly_dc_kwh: Optional[float] = None
    imagery_quality: Optional[str] = None
    panel_configs: Optional[List[dict]] = None
    fetched_at: Optional[datetime] = None
    is_cached: bool = True
    alternative_data: Optional[dict] = None  # Data from PVGIS/Open-Meteo when Google Solar unavailable

    class Config:
        from_attributes = True


class ShadeAnalysisResponse(BaseModel):
    """Response model for shade analysis data."""
    id: UUID
    site_id: UUID
    analysis_month: int
    analysis_day: int
    hourly_shade_pct: dict
    peak_sun_hours: Optional[float]
    avg_shade_pct: Optional[float]

    class Config:
        from_attributes = True


class FinancialProjectionResponse(BaseModel):
    """Response model for financial projections."""
    id: UUID
    site_id: UUID
    google_yearly_kwh: Optional[float]
    actual_yearly_kwh: Optional[float]
    performance_ratio: Optional[float]
    yearly_savings: Optional[float]
    payback_years: Optional[float]
    roi_20_years_pct: Optional[float]
    yearly_co2_offset_kg: Optional[float]

    class Config:
        from_attributes = True


@app.get("/api/v1/solar-potential/{site_id}", response_model=Optional[SolarPotentialResponse])
async def get_solar_potential(
    site_id: UUID,
    force_refresh: bool = False,
    db: Session = Depends(get_db)
):
    """
    Get Google Solar API building insights for a site.

    Caches results for 30 days. Use force_refresh=True to re-fetch from API.
    Requires GOOGLE_MAPS_API_KEY environment variable.
    """
    site = db.query(Site).filter(Site.id == site_id).first()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")

    if not site.location_lat or not site.location_lng:
        raise HTTPException(
            status_code=400,
            detail="Site missing coordinates (location_lat, location_lng)"
        )

    # Check for cached data
    existing = db.query(SolarPotentialData).filter(
        SolarPotentialData.site_id == site_id
    ).first()

    if existing and not force_refresh:
        # Check if cache is still valid
        if existing.expires_at and existing.expires_at > datetime.utcnow():
            return SolarPotentialResponse(
                id=existing.id,
                site_id=existing.site_id,
                max_panels_count=existing.max_panels_count,
                max_sunshine_hours=float(existing.max_sunshine_hours) if existing.max_sunshine_hours else None,
                roof_area_m2=float(existing.roof_area_m2) if existing.roof_area_m2 else None,
                optimal_yearly_dc_kwh=float(existing.optimal_yearly_dc_kwh) if existing.optimal_yearly_dc_kwh else None,
                imagery_quality=existing.imagery_quality,
                panel_configs=existing.panel_configs,
                fetched_at=existing.fetched_at,
                is_cached=True
            )

    # Fetch from Google Solar API
    if not SOLAR_API_AVAILABLE:
        raise HTTPException(
            status_code=503,
            detail="Google Solar API client not available. Check installation."
        )

    api_key = os.getenv("GOOGLE_MAPS_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="GOOGLE_MAPS_API_KEY environment variable not set"
        )

    try:
        client = GoogleSolarClient(api_key=api_key)
        insights = await client.get_building_insights(
            float(site.location_lat),
            float(site.location_lng)
        )

        # Extract optimal config
        optimal_config = insights.get_optimal_config()
        optimal_yearly_kwh = optimal_config.yearly_energy_dc_kwh if optimal_config else None
        optimal_panels = optimal_config.panels_count if optimal_config else None

        # Prepare panel configs
        panel_configs = None
        if insights.solar_potential and insights.solar_potential.solar_panel_configs:
            panel_configs = [
                {
                    "panels_count": c.panels_count,
                    "yearly_energy_dc_kwh": c.yearly_energy_dc_kwh
                }
                for c in insights.solar_potential.solar_panel_configs
            ]

        # Save to database
        from datetime import timedelta
        now = datetime.utcnow()

        if existing:
            # Update existing record
            existing.max_panels_count = insights.solar_potential.max_array_panels_count if insights.solar_potential else None
            existing.max_sunshine_hours = insights.solar_potential.max_sunshine_hours_per_year if insights.solar_potential else None
            existing.roof_area_m2 = insights.solar_potential.whole_roof_stats.area_meters2 if insights.solar_potential and insights.solar_potential.whole_roof_stats else None
            existing.optimal_yearly_dc_kwh = optimal_yearly_kwh
            existing.optimal_panels_count = optimal_panels
            existing.imagery_quality = insights.imagery_quality
            existing.panel_configs = panel_configs
            existing.building_lat = insights.center.latitude
            existing.building_lng = insights.center.longitude
            existing.carbon_offset_factor_kg_per_mwh = insights.solar_potential.carbon_offset_factor_kg_per_mwh if insights.solar_potential else None
            existing.fetched_at = now
            existing.expires_at = now + timedelta(days=30)
            existing.raw_response = insights.model_dump()
            db.commit()
            solar_data = existing
        else:
            # Create new record
            solar_data = SolarPotentialData(
                site_id=site_id,
                max_panels_count=insights.solar_potential.max_array_panels_count if insights.solar_potential else None,
                max_sunshine_hours=insights.solar_potential.max_sunshine_hours_per_year if insights.solar_potential else None,
                roof_area_m2=insights.solar_potential.whole_roof_stats.area_meters2 if insights.solar_potential and insights.solar_potential.whole_roof_stats else None,
                optimal_yearly_dc_kwh=optimal_yearly_kwh,
                optimal_panels_count=optimal_panels,
                imagery_quality=insights.imagery_quality,
                panel_configs=panel_configs,
                building_lat=insights.center.latitude,
                building_lng=insights.center.longitude,
                carbon_offset_factor_kg_per_mwh=insights.solar_potential.carbon_offset_factor_kg_per_mwh if insights.solar_potential else None,
                fetched_at=now,
                expires_at=now + timedelta(days=30),
                raw_response=insights.model_dump()
            )
            db.add(solar_data)
            db.commit()
            db.refresh(solar_data)

        return SolarPotentialResponse(
            id=solar_data.id,
            site_id=solar_data.site_id,
            max_panels_count=solar_data.max_panels_count,
            max_sunshine_hours=float(solar_data.max_sunshine_hours) if solar_data.max_sunshine_hours else None,
            roof_area_m2=float(solar_data.roof_area_m2) if solar_data.roof_area_m2 else None,
            optimal_yearly_dc_kwh=float(solar_data.optimal_yearly_dc_kwh) if solar_data.optimal_yearly_dc_kwh else None,
            imagery_quality=solar_data.imagery_quality,
            panel_configs=solar_data.panel_configs,
            fetched_at=solar_data.fetched_at,
            is_cached=False
        )

    except Exception as e:
        # Try alternative sources if Google Solar API fails with 404 (no coverage)
        if "No solar data found" in str(e) or "404" in str(e):
            if ALTERNATIVE_SOLAR_AVAILABLE:
                try:
                    alt_data = await get_solar_potential_for_india(
                        float(site.location_lat),
                        float(site.location_lng),
                        float(site.capacity_kw) if site.capacity_kw else 1.0,
                        api_key
                    )

                    # Return alternative data in compatible format
                    solar_potential = alt_data.get("solar_potential", {})
                    return SolarPotentialResponse(
                        id=None,
                        site_id=site_id,
                        max_panels_count=None,  # Not available from PVGIS
                        max_sunshine_hours=alt_data.get("radiation_forecast", {}).get("sunshine_hours_today"),
                        roof_area_m2=None,  # Not available
                        optimal_yearly_dc_kwh=solar_potential.get("yearly_energy_kwh"),
                        imagery_quality="PVGIS_ALTERNATIVE",
                        panel_configs=None,
                        fetched_at=datetime.utcnow(),
                        is_cached=False,
                        alternative_data={
                            "source": "PVGIS + Open-Meteo",
                            "yearly_irradiation_kwh_m2": solar_potential.get("yearly_irradiation_kwh_m2"),
                            "monthly_breakdown": solar_potential.get("monthly_breakdown"),
                            "radiation_forecast": alt_data.get("radiation_forecast"),
                            "current_weather": alt_data.get("current_weather"),
                        }
                    )
                except Exception as alt_e:
                    raise HTTPException(
                        status_code=503,
                        detail=f"Google Solar API has no coverage for this location. Alternative sources also failed: {str(alt_e)}"
                    )

        raise HTTPException(
            status_code=500,
            detail=f"Failed to fetch from Google Solar API: {str(e)}"
        )


@app.get("/api/v1/alternative-solar/{site_id}")
async def get_alternative_solar_data(
    site_id: UUID,
    db: Session = Depends(get_db)
):
    """
    Get solar data from alternative sources (PVGIS, Open-Meteo, Weather API).

    Use this for locations not covered by Google Solar API (e.g., India).

    Returns:
    - Solar potential from PVGIS (historical satellite data)
    - Radiation forecast from Open-Meteo
    - Current weather from Google Weather API
    """
    if not ALTERNATIVE_SOLAR_AVAILABLE:
        raise HTTPException(
            status_code=503,
            detail="Alternative solar data sources not available"
        )

    site = db.query(Site).filter(Site.id == site_id).first()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")

    if not site.location_lat or not site.location_lng:
        raise HTTPException(status_code=400, detail="Site has no coordinates")

    api_key = os.getenv("GOOGLE_MAPS_API_KEY")

    try:
        data = await get_solar_potential_for_india(
            float(site.location_lat),
            float(site.location_lng),
            float(site.capacity_kw) if site.capacity_kw else 1.0,
            api_key
        )

        return {
            "site_id": str(site_id),
            "site_name": site.name,
            **data
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to fetch alternative solar data: {str(e)}"
        )


@app.get("/api/v1/irradiance/{site_id}")
async def get_site_irradiance(
    site_id: UUID,
    db: Session = Depends(get_db)
):
    """
    Get comprehensive irradiance data from multiple sources.

    Returns data from:
    - Global Solar Atlas (Solargis) - long-term annual/monthly averages
    - Open-Meteo - real-time hourly forecast

    Ideal for comparing historical averages with current conditions.
    """
    site = get_site_or_404(db, site_id)

    if not site.location_lat or not site.location_lng:
        raise HTTPException(status_code=400, detail="Site has no coordinates")

    lat = float(site.location_lat)
    lng = float(site.location_lng)

    try:
        from solar_api.alternative_sources import AlternativeSolarClient

        client = AlternativeSolarClient()

        # Fetch Global Solar Atlas and Open-Meteo concurrently
        import asyncio
        gsa_task = client.get_global_solar_atlas(lat, lng)
        meteo_task = client.get_open_meteo_radiation(lat, lng, forecast_days=1)

        gsa, meteo = await asyncio.gather(gsa_task, meteo_task, return_exceptions=True)

        result = {
            "site_id": str(site_id),
            "site_name": site.name,
            "location": {"latitude": lat, "longitude": lng},
            "data_sources": [],
        }

        # Add Global Solar Atlas data
        from solar_api.alternative_sources import GlobalSolarAtlasResult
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
            }
            result["data_sources"].append("Global Solar Atlas")
        elif isinstance(gsa, Exception):
            result["global_solar_atlas_error"] = str(gsa)

        # Add Open-Meteo forecast data
        from solar_api.alternative_sources import OpenMeteoSolarResult
        if isinstance(meteo, OpenMeteoSolarResult):
            result["open_meteo_forecast"] = {
                "hourly_ghi": meteo.hourly_ghi[:24],  # First 24 hours
                "hourly_direct": meteo.hourly_direct[:24],
                "hourly_diffuse": meteo.hourly_diffuse[:24],
                "peak_radiation_w_m2": meteo.peak_radiation_w_m2,
                "sunshine_hours_today": meteo.sunshine_duration_hours,
            }
            result["data_sources"].append("Open-Meteo")
        elif isinstance(meteo, Exception):
            result["open_meteo_error"] = str(meteo)

        return result

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to fetch irradiance data: {str(e)}"
        )


@app.get("/api/v1/external-links/{site_id}")
async def get_external_resource_links(
    site_id: UUID,
    db: Session = Depends(get_db)
):
    """
    Get external resource links for a site.

    Returns URLs for:
    - NIWE Solar Resource Map (India government)
    - Global Solar Atlas interactive map
    """
    site = get_site_or_404(db, site_id)

    if not site.location_lat or not site.location_lng:
        raise HTTPException(status_code=400, detail="Site has no coordinates")

    lat = float(site.location_lat)
    lng = float(site.location_lng)

    return {
        "site_id": str(site_id),
        "site_name": site.name,
        "links": {
            "niwe_map": f"https://maps.niwe.res.in/resource_map/map/solar/?lat={lat}&lng={lng}",
            "niwe_embed": f"https://maps.niwe.res.in/resource_map/map/solar/?lat={lat}&lng={lng}",
            "global_solar_atlas": f"https://globalsolaratlas.info/detail?c={lat},{lng},11&s={lat},{lng}&m=site",
        }
    }


@app.get("/api/v1/shade-analysis/{site_id}", response_model=Optional[ShadeAnalysisResponse])
async def get_shade_analysis(
    site_id: UUID,
    month: int = Query(..., ge=1, le=12, description="Month (1-12)"),
    day: int = Query(..., ge=1, le=31, description="Day (1-31)"),
    db: Session = Depends(get_db)
):
    """
    Get hourly shade analysis for a site on a specific date.

    Returns shade percentages for each hour (0-23).
    """
    site = db.query(Site).filter(Site.id == site_id).first()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")

    # Check for cached data
    existing = db.query(ShadeAnalysisData).filter(
        ShadeAnalysisData.site_id == site_id,
        ShadeAnalysisData.analysis_month == month,
        ShadeAnalysisData.analysis_day == day
    ).first()

    if existing:
        return ShadeAnalysisResponse(
            id=existing.id,
            site_id=existing.site_id,
            analysis_month=existing.analysis_month,
            analysis_day=existing.analysis_day,
            hourly_shade_pct=existing.hourly_shade_pct,
            peak_sun_hours=float(existing.peak_sun_hours) if existing.peak_sun_hours else None,
            avg_shade_pct=float(existing.avg_shade_pct) if existing.avg_shade_pct else None
        )

    # If no cached data, return None (would need to fetch from Data Layers API)
    return None


@app.get("/api/v1/financial-projection/{site_id}", response_model=Optional[FinancialProjectionResponse])
async def get_financial_projection(
    site_id: UUID,
    electricity_rate: float = Query(0.08, description="Electricity rate per kWh in USD"),
    recalculate: bool = False,
    db: Session = Depends(get_db)
):
    """
    Get financial projections for a site.

    Combines Google Solar API potential with actual production data.
    """
    site = db.query(Site).filter(Site.id == site_id).first()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")

    # Check for existing projection
    existing = db.query(FinancialProjection).filter(
        FinancialProjection.site_id == site_id
    ).order_by(FinancialProjection.calculated_at.desc()).first()

    if existing and not recalculate:
        return FinancialProjectionResponse(
            id=existing.id,
            site_id=existing.site_id,
            google_yearly_kwh=float(existing.google_yearly_kwh) if existing.google_yearly_kwh else None,
            actual_yearly_kwh=float(existing.actual_yearly_kwh) if existing.actual_yearly_kwh else None,
            performance_ratio=float(existing.performance_ratio) if existing.performance_ratio else None,
            yearly_savings=float(existing.yearly_savings) if existing.yearly_savings else None,
            payback_years=float(existing.payback_years) if existing.payback_years else None,
            roi_20_years_pct=float(existing.roi_20_years_pct) if existing.roi_20_years_pct else None,
            yearly_co2_offset_kg=float(existing.yearly_co2_offset_kg) if existing.yearly_co2_offset_kg else None
        )

    # Get solar potential data - try cached first, then fetch from alternative sources
    solar_potential = db.query(SolarPotentialData).filter(
        SolarPotentialData.site_id == site_id
    ).first()

    google_yearly_kwh = 0.0
    if solar_potential and solar_potential.optimal_yearly_dc_kwh:
        google_yearly_kwh = float(solar_potential.optimal_yearly_dc_kwh)
    else:
        # Try to fetch from alternative sources (PVGIS) on-the-fly
        if ALTERNATIVE_SOLAR_AVAILABLE and site.location_lat and site.location_lng:
            try:
                api_key = os.getenv("GOOGLE_MAPS_API_KEY")
                alt_data = await get_solar_potential_for_india(
                    float(site.location_lat),
                    float(site.location_lng),
                    float(site.capacity_kw) if site.capacity_kw else 1.0,
                    api_key
                )
                solar_potential_data = alt_data.get("solar_potential", {})
                google_yearly_kwh = solar_potential_data.get("yearly_energy_kwh", 0) or 0
            except Exception:
                # If alternative sources also fail, use site capacity estimate
                pass

        # If still no data, estimate based on site capacity
        if google_yearly_kwh == 0 and site.capacity_kw:
            # Rough estimate: 1500 kWh/kWp/year for India
            google_yearly_kwh = float(site.capacity_kw) * 1500

    # If still no data, return None gracefully
    if google_yearly_kwh == 0:
        return None

    # Calculate projections (simplified - would use actual production data)

    # Estimate actual (placeholder - would query actual production data)
    # Using 85% of potential as estimate for actual
    estimated_actual_kwh = google_yearly_kwh * 0.85

    yearly_savings = estimated_actual_kwh * electricity_rate
    performance_ratio = estimated_actual_kwh / google_yearly_kwh if google_yearly_kwh > 0 else 0

    # Estimate system cost ($1/watt = $1000/kW)
    system_cost = float(site.capacity_kw) * 1000 if site.capacity_kw else 50000

    payback_years = system_cost / yearly_savings if yearly_savings > 0 else 0
    roi_20_years = ((yearly_savings * 20) - system_cost) / system_cost * 100 if system_cost > 0 else 0

    # CO2 offset (500 kg/MWh average grid factor for India)
    yearly_co2_offset = estimated_actual_kwh * 0.5  # kg

    # Save projection
    projection = FinancialProjection(
        site_id=site_id,
        electricity_rate_per_kwh=electricity_rate,
        system_cost=system_cost,
        panel_count=site.panel_count,
        google_yearly_kwh=google_yearly_kwh,
        actual_yearly_kwh=estimated_actual_kwh,
        performance_ratio=performance_ratio,
        yearly_savings=yearly_savings,
        payback_years=payback_years,
        roi_20_years_pct=roi_20_years,
        yearly_co2_offset_kg=yearly_co2_offset,
        lifetime_co2_offset_kg=yearly_co2_offset * 25
    )
    db.add(projection)
    db.commit()
    db.refresh(projection)

    return FinancialProjectionResponse(
        id=projection.id,
        site_id=projection.site_id,
        google_yearly_kwh=float(projection.google_yearly_kwh) if projection.google_yearly_kwh else None,
        actual_yearly_kwh=float(projection.actual_yearly_kwh) if projection.actual_yearly_kwh else None,
        performance_ratio=float(projection.performance_ratio) if projection.performance_ratio else None,
        yearly_savings=float(projection.yearly_savings) if projection.yearly_savings else None,
        payback_years=float(projection.payback_years) if projection.payback_years else None,
        roi_20_years_pct=float(projection.roi_20_years_pct) if projection.roi_20_years_pct else None,
        yearly_co2_offset_kg=float(projection.yearly_co2_offset_kg) if projection.yearly_co2_offset_kg else None
    )


@app.post("/api/v1/solar-potential/batch-fetch")
async def batch_fetch_solar_potential(
    site_ids: List[UUID],
    db: Session = Depends(get_db)
):
    """
    Batch fetch solar potential for multiple sites.

    Respects API rate limits (600/min). Returns results for each site.
    """
    if not SOLAR_API_AVAILABLE:
        raise HTTPException(
            status_code=503,
            detail="Google Solar API client not available"
        )

    api_key = os.getenv("GOOGLE_MAPS_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="GOOGLE_MAPS_API_KEY not set"
        )

    results = {}
    errors = {}

    for site_id in site_ids:
        try:
            site = db.query(Site).filter(Site.id == site_id).first()
            if not site:
                errors[str(site_id)] = "Site not found"
                continue

            if not site.location_lat or not site.location_lng:
                errors[str(site_id)] = "Missing coordinates"
                continue

            # Use cached if available and valid
            existing = db.query(SolarPotentialData).filter(
                SolarPotentialData.site_id == site_id
            ).first()

            if existing and existing.expires_at and existing.expires_at > datetime.utcnow():
                results[str(site_id)] = {
                    "status": "cached",
                    "max_panels": existing.max_panels_count,
                    "yearly_kwh": float(existing.optimal_yearly_dc_kwh) if existing.optimal_yearly_dc_kwh else None
                }
                continue

            # Fetch from API (with rate limiting delay)
            import asyncio
            await asyncio.sleep(0.1)  # Rate limit: 600/min = 0.1s between requests

            client = GoogleSolarClient(api_key=api_key)
            insights = await client.get_building_insights(
                float(site.location_lat),
                float(site.location_lng)
            )

            optimal_config = insights.get_optimal_config()

            results[str(site_id)] = {
                "status": "fetched",
                "max_panels": insights.solar_potential.max_array_panels_count if insights.solar_potential else None,
                "yearly_kwh": optimal_config.yearly_energy_dc_kwh if optimal_config else None,
                "quality": insights.imagery_quality
            }

        except Exception as e:
            errors[str(site_id)] = str(e)

    return {
        "status": "completed",
        "total_sites": len(site_ids),
        "successful": len(results),
        "failed": len(errors),
        "results": results,
        "errors": errors
    }


# ============================================================================
# Database Initialization
# ============================================================================

@app.on_event("startup")
async def startup_event():
    """Initialize database on startup."""
    # Create tables if they don't exist
    Base.metadata.create_all(bind=engine)

    # Seed reference data
    db = SessionLocal()
    try:
        seed_reference_data(db)
    finally:
        db.close()


# ============================================================================
# CLI Entry Point
# ============================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
