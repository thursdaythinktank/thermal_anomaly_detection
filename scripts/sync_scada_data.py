#!/usr/bin/env python3
"""
Sync SCADA data from MySQL database to local SQLite.

Source: espen.pivaratech.com MySQL database (u332871997_espenscada)
- 172,188 inverter readings
- 457,821 sensor readings

Environment variables required:
- SCADA_MYSQL_HOST
- SCADA_MYSQL_USER
- SCADA_MYSQL_PASSWORD
- SCADA_MYSQL_DATABASE
"""

import os
import sys
from datetime import datetime, date, timedelta
from uuid import uuid4
from decimal import Decimal

import pymysql
import pandas as pd
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

# Add project root to path
sys.path.insert(0, '/home/beyex/solar-analysis')

from db.models import (
    Base, Site, InverterReading, SensorReading, ProductionDaily
)


def get_mysql_config():
    """Load MySQL config from environment variables."""
    required_vars = ['SCADA_MYSQL_HOST', 'SCADA_MYSQL_USER', 'SCADA_MYSQL_PASSWORD', 'SCADA_MYSQL_DATABASE']
    missing = [var for var in required_vars if not os.environ.get(var)]
    if missing:
        raise ValueError(f"Missing required environment variables: {', '.join(missing)}")

    return {
        "host": os.environ['SCADA_MYSQL_HOST'],
        "user": os.environ['SCADA_MYSQL_USER'],
        "password": os.environ['SCADA_MYSQL_PASSWORD'],
        "database": os.environ['SCADA_MYSQL_DATABASE'],
        "charset": "utf8mb4",
        "cursorclass": pymysql.cursors.DictCursor
    }

# Local SQLite database
DATABASE_URL = "sqlite:////home/beyex/solar-analysis/data/solar_analysis.db"


def get_or_create_site(session):
    """Get or create the Sri Amman Solar site."""
    site = session.query(Site).filter(Site.name.like('%Amman%')).first()
    if not site:
        site = Site(
            id=uuid4(),
            name="Sri Amman Solar Forms Pvt Ltd",
            display_name="RVS-Amman Solar Farms",
            location_lat=11.0550,  # Mohanur, Tamil Nadu
            location_lng=78.1400,
            capacity_kw=4000,  # 4MW
            timezone="Asia/Kolkata"
        )
        session.add(site)
        session.flush()
        print(f"Created site: {site.name} (ID: {site.id})")
    else:
        print(f"Site exists: {site.name} (ID: {site.id})")
    return site


def sync_inverter_readings(session, site, mysql_conn, batch_size=5000, limit=None):
    """Sync inverter readings from MySQL to SQLite."""
    print("\n--- Syncing Inverter Readings ---")

    # Get latest synced timestamp
    latest = session.query(func.max(InverterReading.recorded_at)).filter(
        InverterReading.site_id == site.id
    ).scalar()

    # Build parameterized query to prevent SQL injection
    params = []
    where_clause = ""
    if latest:
        where_clause = "WHERE created_at > %s"
        params.append(latest)
        print(f"Syncing records after: {latest}")

    query = """
        SELECT
            id,
            active_power,
            reactive_power,
            dc_power,
            grid_voltage,
            grid_frequency,
            grid_current,
            daily_kwh_supplied_kwh,
            total_kwh_supplied_kwh,
            ambient_temperature,
            inverter_efficiency,
            created_at
        FROM invert_entry
        {}
        ORDER BY created_at ASC
    """.format(where_clause)

    # Add LIMIT clause safely (integer only)
    if limit is not None:
        query += " LIMIT %s"
        params.append(int(limit))

    with mysql_conn.cursor() as cursor:
        cursor.execute(query, params if params else None)
        rows = cursor.fetchall()

    print(f"Found {len(rows)} inverter records to sync")

    synced = 0
    for i in range(0, len(rows), batch_size):
        batch = rows[i:i + batch_size]
        for row in batch:
            reading = InverterReading(
                id=uuid4(),
                site_id=site.id,
                recorded_at=row['created_at'],
                active_power_kw=row['active_power'],
                reactive_power_kvar=row['reactive_power'],
                dc_power_kw=row['dc_power'],
                grid_voltage=row['grid_voltage'],
                grid_frequency=row['grid_frequency'],
                grid_current=row['grid_current'],
                daily_kwh=row['daily_kwh_supplied_kwh'],
                total_kwh=row['total_kwh_supplied_kwh'],
                ambient_temperature=row['ambient_temperature'],
                inverter_efficiency=row['inverter_efficiency'],
                source_id=row['id']
            )
            session.add(reading)
            synced += 1

        session.commit()
        print(f"  Synced {min(i + batch_size, len(rows))}/{len(rows)} records...")

    print(f"Total inverter readings synced: {synced}")
    return synced


def sync_sensor_readings(session, site, mysql_conn, batch_size=10000, limit=None):
    """Sync sensor readings from MySQL to SQLite."""
    print("\n--- Syncing Sensor Readings ---")

    # Get latest synced timestamp
    latest = session.query(func.max(SensorReading.recorded_at)).filter(
        SensorReading.site_id == site.id
    ).scalar()

    # Build parameterized query to prevent SQL injection
    params = []
    where_clause = ""
    if latest:
        where_clause = "WHERE created_at > %s"
        params.append(latest)
        print(f"Syncing records after: {latest}")

    query = """
        SELECT
            id,
            sensor_name,
            value,
            value_type,
            created_at
        FROM sensor_entry
        {}
        ORDER BY created_at ASC
    """.format(where_clause)

    # Add LIMIT clause safely (integer only)
    if limit is not None:
        query += " LIMIT %s"
        params.append(int(limit))

    with mysql_conn.cursor() as cursor:
        cursor.execute(query, params if params else None)
        rows = cursor.fetchall()

    print(f"Found {len(rows)} sensor records to sync")

    synced = 0
    for i in range(0, len(rows), batch_size):
        batch = rows[i:i + batch_size]
        for row in batch:
            reading = SensorReading(
                id=uuid4(),
                site_id=site.id,
                recorded_at=row['created_at'],
                sensor_name=row['sensor_name'],
                value=row['value'],
                value_type=row['value_type'],
                source_id=row['id']
            )
            session.add(reading)
            synced += 1

        session.commit()
        print(f"  Synced {min(i + batch_size, len(rows))}/{len(rows)} records...")

    print(f"Total sensor readings synced: {synced}")
    return synced


def calculate_daily_production(session, site):
    """Calculate daily production aggregates from inverter readings."""
    print("\n--- Calculating Daily Production ---")

    # Get date range from inverter readings
    result = session.query(
        func.min(InverterReading.recorded_at),
        func.max(InverterReading.recorded_at)
    ).filter(InverterReading.site_id == site.id).first()

    if not result[0]:
        print("No inverter readings found")
        return 0

    min_date = result[0].date()
    max_date = result[1].date()
    print(f"Date range: {min_date} to {max_date}")

    days_created = 0
    current_date = min_date

    while current_date <= max_date:
        # Check if already exists
        existing = session.query(ProductionDaily).filter(
            ProductionDaily.site_id == site.id,
            ProductionDaily.production_date == current_date
        ).first()

        if existing:
            current_date += timedelta(days=1)
            continue

        # Calculate daily aggregates
        # Use MAX - MIN for daily_kwh to handle inverter reboots mid-day
        day_readings = session.query(
            (func.max(InverterReading.daily_kwh) - func.coalesce(func.min(InverterReading.daily_kwh), 0)).label('total_kwh'),
            func.max(InverterReading.active_power_kw).label('peak_power'),
            func.avg(InverterReading.active_power_kw).label('avg_power'),
            func.avg(InverterReading.ambient_temperature).label('avg_temp')
        ).filter(
            InverterReading.site_id == site.id,
            func.date(InverterReading.recorded_at) == current_date
        ).first()

        if day_readings.total_kwh:
            # Calculate capacity factor (actual vs nameplate 4MW)
            capacity_factor = None
            if day_readings.avg_power:
                capacity_factor = float(day_readings.avg_power) / 4000.0

            production = ProductionDaily(
                id=uuid4(),
                site_id=site.id,
                production_date=current_date,
                total_kwh=day_readings.total_kwh,
                peak_power_kw=day_readings.peak_power,
                avg_power_kw=day_readings.avg_power,
                avg_temperature=day_readings.avg_temp,
                capacity_factor=capacity_factor
            )
            session.add(production)
            days_created += 1

        current_date += timedelta(days=1)

    session.commit()
    print(f"Created {days_created} daily production records")
    return days_created


def sync_all(limit_inverter=None, limit_sensor=None):
    """Main sync function."""
    print("=" * 60)
    print("Syncing SCADA Data from MySQL")
    print("=" * 60)

    # Connect to local SQLite
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)  # Ensure new tables exist
    Session = sessionmaker(bind=engine)
    session = Session()

    # Connect to MySQL
    print("\nConnecting to MySQL...")
    mysql_config = get_mysql_config()
    mysql_conn = pymysql.connect(**mysql_config)
    print("Connected!")

    try:
        # Get or create site
        site = get_or_create_site(session)
        session.commit()

        # Sync inverter readings
        inverter_count = sync_inverter_readings(
            session, site, mysql_conn,
            limit=limit_inverter
        )

        # Sync sensor readings
        sensor_count = sync_sensor_readings(
            session, site, mysql_conn,
            limit=limit_sensor
        )

        # Calculate daily production
        daily_count = calculate_daily_production(session, site)

        # Summary
        print("\n" + "=" * 60)
        print("SYNC SUMMARY")
        print("=" * 60)
        print(f"Site: {site.name}")
        print(f"Inverter readings synced: {inverter_count}")
        print(f"Sensor readings synced: {sensor_count}")
        print(f"Daily production records: {daily_count}")
        print("=" * 60)

    except Exception as e:
        session.rollback()
        print(f"ERROR: {e}")
        raise
    finally:
        session.close()
        mysql_conn.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Sync SCADA data from MySQL")
    parser.add_argument("--limit-inverter", type=int, help="Limit inverter records")
    parser.add_argument("--limit-sensor", type=int, help="Limit sensor records")
    args = parser.parse_args()

    sync_all(
        limit_inverter=args.limit_inverter,
        limit_sensor=args.limit_sensor
    )
