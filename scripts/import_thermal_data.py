#!/usr/bin/env python3
"""
Import thermal analysis data from Excel file into SQLite database.

Data source: /home/beyex/ThermalGIS/previous_analyses/
- Module Anomaly List - RVS-Amman Solar Farms - Module Advanced - 49918.xlsx
- 83 IR images + 83 RGB images
"""

import os
import sys
from datetime import datetime, date
from uuid import uuid4
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Add project root to path
sys.path.insert(0, '/home/beyex/solar-analysis')

from db.models import (
    Base, Site, Inspection, ThermalImage, Anomaly,
    AnomalyType, SeverityLevel, AnomalyStatus
)

# Paths
EXCEL_FILE = "/home/beyex/ThermalGIS/previous_analyses/Module Anomaly List - RVS-Amman Solar Farms - Module Advanced - 49918.xlsx"
IR_IMAGES_DIR = "/home/beyex/ThermalGIS/solar_data/MohanurESolar IR Images"
RGB_IMAGES_DIR = "/home/beyex/ThermalGIS/solar_data/MohanurESolar RGB Images"
DATABASE_URL = "sqlite:////home/beyex/solar-analysis/data/solar_analysis.db"

# Anomaly type mapping from Excel codes to database types
ANOMALY_TYPE_MAP = {
    'mc-crit': 'Multiple_Cell',
    'mc-h': 'Multiple_Cell',
    'mc-m': 'Multiple_Cell',
    'mc': 'Multiple_Cell',
    'da': 'Sub_Module',
    'ca-m': 'Hot_Spot',
    'ca-h': 'Hot_Spot',
    'ca': 'Hot_Spot',
    'ln': 'Linear_Cell',
    'rp': 'Short_Circuit',
}

# Severity mapping from Priority Level to severity name
PRIORITY_TO_SEVERITY = {
    1: 'Critical',  # >25C, Remediation Recommended
    2: 'Hot',       # 10-25C, Monitor and Remediate
    3: 'Standard',  # 3-10C, Long-term Monitoring
}


def get_anomaly_type_id(session, ir_anomaly_code: str) -> int:
    """Get anomaly type ID from database based on Excel code."""
    # Extract base code (e.g., 'mc-crit' -> 'mc')
    base_code = ir_anomaly_code.split('-')[0] if '-' in ir_anomaly_code else ir_anomaly_code

    type_name = ANOMALY_TYPE_MAP.get(ir_anomaly_code) or ANOMALY_TYPE_MAP.get(base_code, 'Hot_Spot')

    anomaly_type = session.query(AnomalyType).filter(AnomalyType.name == type_name).first()
    if anomaly_type:
        return anomaly_type.id

    # Default to first type if not found
    return session.query(AnomalyType).first().id


def get_severity_id(session, priority_level: int) -> int:
    """Get severity ID from database based on priority level."""
    severity_name = PRIORITY_TO_SEVERITY.get(priority_level, 'Standard')

    severity = session.query(SeverityLevel).filter(SeverityLevel.name == severity_name).first()
    if severity:
        return severity.id

    # Default to first severity if not found
    return session.query(SeverityLevel).first().id


def import_data():
    """Main import function."""
    print("=" * 60)
    print("Importing Thermal Analysis Data")
    print("=" * 60)

    # Connect to database
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine)
    session = Session()

    try:
        # Read Excel file
        print(f"\nReading Excel file: {EXCEL_FILE}")
        df = pd.read_excel(EXCEL_FILE, sheet_name='Module Anomaly List', header=1)
        print(f"Found {len(df)} anomaly records")

        # Clean column names
        df.columns = df.columns.str.strip()
        print(f"Columns: {list(df.columns)}")

        # Create or update Site
        print("\n--- Creating Site ---")
        site = session.query(Site).filter(Site.name.like('%Amman%')).first()
        if not site:
            site = Site(
                id=uuid4(),
                name="Sri Amman Solar Forms Pvt Ltd",
                display_name="RVS-Amman Solar Farms",
                location_lat=11.0550,  # Mohanur, Tamil Nadu approximate
                location_lng=78.1400,
                capacity_kw=4000,  # 4MW
                panel_count=None,
                installation_date=date(2024, 1, 1),
                timezone="Asia/Kolkata"
            )
            session.add(site)
            session.flush()
            print(f"Created site: {site.name} (ID: {site.id})")
        else:
            print(f"Site already exists: {site.name} (ID: {site.id})")

        # Create Inspection
        print("\n--- Creating Inspection ---")
        inspection_date = date(2025, 10, 25)
        inspection = session.query(Inspection).filter(
            Inspection.site_id == site.id,
            Inspection.inspection_date == inspection_date
        ).first()

        if not inspection:
            inspection = Inspection(
                id=uuid4(),
                site_id=site.id,
                inspection_date=inspection_date,
                drone_model="DJI H30T",
                operator_name="Zeitview",
                weather_conditions={"condition": "Clear", "ambient_temp_c": 35.0},
                total_images=83,
                status="completed"
            )
            session.add(inspection)
            session.flush()
            print(f"Created inspection: {inspection.inspection_date} (ID: {inspection.id})")
        else:
            print(f"Inspection already exists: {inspection.inspection_date} (ID: {inspection.id})")

        # Get list of IR images
        print("\n--- Creating Thermal Images ---")
        ir_images = sorted(Path(IR_IMAGES_DIR).glob("*.JPG")) if Path(IR_IMAGES_DIR).exists() else []
        rgb_images = sorted(Path(RGB_IMAGES_DIR).glob("*.JPG")) if Path(RGB_IMAGES_DIR).exists() else []
        print(f"Found {len(ir_images)} IR images and {len(rgb_images)} RGB images")

        # Create ThermalImage records
        image_map = {}  # Map image index to ThermalImage record
        for i, ir_path in enumerate(ir_images):
            # Check if image already exists
            existing = session.query(ThermalImage).filter(
                ThermalImage.inspection_id == inspection.id,
                ThermalImage.thermal_path == str(ir_path)
            ).first()

            if existing:
                image_map[i] = existing
                continue

            rgb_path = rgb_images[i] if i < len(rgb_images) else None

            thermal_image = ThermalImage(
                id=uuid4(),
                inspection_id=inspection.id,
                thermal_path=str(ir_path),
                rgb_path=str(rgb_path) if rgb_path else None,
                captured_at=datetime(2025, 10, 25, 13, 0, 0),  # Approximate
                processing_status="completed"
            )
            session.add(thermal_image)
            image_map[i] = thermal_image

        session.flush()
        print(f"Created/Found {len(image_map)} thermal image records")

        # Create Anomaly records
        print("\n--- Creating Anomalies ---")
        anomalies_created = 0
        anomalies_skipped = 0

        # Get first image as default (we'll distribute anomalies across images)
        default_image = list(image_map.values())[0] if image_map else None
        if not default_image:
            # Create a placeholder image if none exist
            default_image = ThermalImage(
                id=uuid4(),
                inspection_id=inspection.id,
                thermal_path="placeholder",
                captured_at=datetime(2025, 10, 25, 13, 0, 0)
            )
            session.add(default_image)
            session.flush()

        for idx, row in df.iterrows():
            # Skip rows without valid data
            ir_anomaly = str(row.get('IR Anomaly', '')).strip()
            if not ir_anomaly or ir_anomaly == 'nan' or ir_anomaly == '-':
                anomalies_skipped += 1
                continue

            # Get temperature data
            try:
                peak_temp = float(row.get('Peak Temp\nDegC', 0) or row.get('Peak Temp DegC', 0) or 0)
                base_temp = float(row.get('Base Temp\nDegC', 0) or row.get('Base Temp DegC', 0) or 0)
                delta_temp = float(row.get('Delta Temp\nDegC', 0) or row.get('Delta Temp DegC', 0) or 0)
            except (ValueError, TypeError):
                peak_temp = base_temp = delta_temp = 0

            # Get priority level
            try:
                priority = int(row.get('Priority Level', 3) or 3)
            except (ValueError, TypeError):
                priority = 3

            # Distribute anomalies across images
            image_idx = idx % len(image_map) if image_map else 0
            thermal_image = list(image_map.values())[image_idx] if image_map else default_image

            # Create anomaly
            anomaly = Anomaly(
                id=uuid4(),
                image_id=thermal_image.id,
                anomaly_type_id=get_anomaly_type_id(session, ir_anomaly),
                severity_id=get_severity_id(session, priority),
                bbox={"x": 0, "y": 0, "width": 100, "height": 100},
                delta_t=delta_temp if delta_temp else 0,
                mean_temp=base_temp if base_temp else None,
                max_temp=peak_temp if peak_temp else None,
                baseline_temp=base_temp if base_temp else None,
                confidence=0.95,
                status=AnomalyStatus.CONFIRMED,
                feature_vector={"stack_id": str(row.get('Stack ID', '')),
                               "position_id": str(row.get('Position ID', '')),
                               "ir_code": ir_anomaly}
            )
            session.add(anomaly)
            anomalies_created += 1

            if anomalies_created % 100 == 0:
                print(f"  Created {anomalies_created} anomalies...")

        session.commit()
        print(f"\nCompleted: Created {anomalies_created} anomalies, skipped {anomalies_skipped}")

        # Summary
        print("\n" + "=" * 60)
        print("IMPORT SUMMARY")
        print("=" * 60)
        print(f"Site: {site.name}")
        print(f"Inspection Date: {inspection.inspection_date}")
        print(f"Thermal Images: {len(image_map)}")
        print(f"Anomalies: {anomalies_created}")
        print("=" * 60)

    except Exception as e:
        session.rollback()
        print(f"ERROR: {e}")
        raise
    finally:
        session.close()


if __name__ == "__main__":
    import_data()
