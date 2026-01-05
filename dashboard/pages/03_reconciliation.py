"""
Reconciliation Dashboard Page

Displays degradation factors, discrepancy detection, and bi-directional integration status.
"""

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta
import sys
from sqlalchemy import func

sys.path.insert(0, '/home/beyex/solar-analysis')

from db.models import (
    Base, Site, Inspection, ThermalImage, Anomaly,
    AnomalyType, SeverityLevel, InverterReading, ProductionDaily
)
from dashboard.config import (
    get_session, DEGRADATION_WEIGHTS, MIN_DEGRADATION_FACTOR,
    DISCREPANCY_WARNING, DISCREPANCY_ALERT, DISCREPANCY_CRITICAL
)

st.set_page_config(page_title="Reconciliation", page_icon="", layout="wide")

st.title("Reconciliation")
st.markdown("Bi-directional integration between thermal analysis and energy forecasting")

# Get database session
try:
    session = get_session()
except Exception as e:
    st.error(f"Failed to connect to database: {e}")
    st.stop()

# Sidebar
st.sidebar.header("Settings")
analysis_period = st.sidebar.selectbox(
    "Analysis Period",
    ["Last 7 Days", "Last 30 Days", "Last 90 Days", "All Time"]
)

# Main content
tab1, tab2, tab3 = st.tabs(["Degradation Factors", "Discrepancy Detection", "Integration Flow"])

with tab1:
    st.subheader("Current Degradation Factors")
    st.markdown("Anomaly Detection -> Forecasting: Thermal defects inform energy predictions")

    # Get sites and their anomaly counts
    sites = session.query(Site).all()

    if sites:
        site_data = []
        for site in sites:
            # Get anomaly counts by severity
            anomaly_counts = session.query(
                SeverityLevel.name,
                func.count(Anomaly.id)
            ).join(Anomaly).join(ThermalImage).join(Inspection).filter(
                Inspection.site_id == site.id
            ).group_by(SeverityLevel.id).all()

            counts = {c[0]: c[1] for c in anomaly_counts}
            total_anomalies = sum(counts.values())

            # Calculate degradation factor based on anomaly severity
            critical = counts.get('Critical', 0)
            hot = counts.get('Hot', 0)
            standard = counts.get('Standard', 0)
            minor = counts.get('Minor', 0)

            # Calculate energy loss using configured weights
            energy_loss = (
                critical * DEGRADATION_WEIGHTS.get('Critical', 5) +
                hot * DEGRADATION_WEIGHTS.get('Hot', 3) +
                standard * DEGRADATION_WEIGHTS.get('Standard', 1) +
                minor * DEGRADATION_WEIGHTS.get('Minor', 0.5)
            )
            degradation_factor = max(MIN_DEGRADATION_FACTOR, 1 - (energy_loss / 100))

            site_data.append({
                'Site': site.display_name or site.name,
                'Degradation Factor': round(degradation_factor, 3),
                'Energy Loss %': round(energy_loss, 1),
                'Anomaly Count': total_anomalies,
                'Critical': critical,
                'Hot': hot,
                'Standard': standard,
                'Minor': minor
            })

        degradation_data = pd.DataFrame(site_data)

        # Degradation gauge charts
        col1, col2 = st.columns(2)

        with col1:
            avg_factor = degradation_data['Degradation Factor'].mean() * 100
            fig = go.Figure(go.Indicator(
                mode="gauge+number+delta",
                value=avg_factor,
                title={'text': "Average Site Health"},
                delta={'reference': 100},
                gauge={
                    'axis': {'range': [70, 100]},
                    'bar': {'color': "orange"},
                    'steps': [
                        {'range': [70, 85], 'color': "#ffcccc"},
                        {'range': [85, 95], 'color': "#ffffcc"},
                        {'range': [95, 100], 'color': "#ccffcc"}
                    ],
                    'threshold': {
                        'line': {'color': "red", 'width': 4},
                        'thickness': 0.75,
                        'value': 90
                    }
                }
            ))
            st.plotly_chart(fig, use_container_width=True)

        with col2:
            fig = px.bar(
                degradation_data,
                x='Site',
                y='Energy Loss %',
                color='Energy Loss %',
                color_continuous_scale='Reds',
                title='Energy Loss by Site'
            )
            fig.update_layout(xaxis_tickangle=-45)
            st.plotly_chart(fig, use_container_width=True)

        # Detailed table
        st.subheader("Site Degradation Details")
        st.dataframe(
            degradation_data.style.background_gradient(
                subset=['Degradation Factor'],
                cmap='RdYlGn',
                vmin=0.7,
                vmax=1.0
            ),
            use_container_width=True
        )

        # Anomaly breakdown
        st.subheader("Anomaly Breakdown")
        total_critical = degradation_data['Critical'].sum()
        total_hot = degradation_data['Hot'].sum()
        total_standard = degradation_data['Standard'].sum()
        total_minor = degradation_data['Minor'].sum()

        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Critical", str(total_critical))
        with col2:
            st.metric("Hot", str(total_hot))
        with col3:
            st.metric("Standard", str(total_standard))
        with col4:
            st.metric("Minor", str(total_minor))
    else:
        st.info("No site data available.")

with tab2:
    st.subheader("Discrepancy Detection")
    st.markdown("Forecasting -> Anomaly Investigation: Performance gaps trigger inspections")

    # Threshold settings (using configured defaults)
    col1, col2, col3 = st.columns(3)
    with col1:
        warning_threshold = st.number_input("Warning Threshold (%)", value=DISCREPANCY_WARNING, min_value=5, max_value=50)
    with col2:
        alert_threshold = st.number_input("Alert Threshold (%)", value=DISCREPANCY_ALERT, min_value=10, max_value=60)
    with col3:
        critical_threshold = st.number_input("Critical Threshold (%)", value=DISCREPANCY_CRITICAL, min_value=20, max_value=80)

    # Get daily production data for discrepancy analysis
    daily_prod = session.query(ProductionDaily).order_by(ProductionDaily.production_date.desc()).limit(30).all()

    if daily_prod:
        # Calculate expected production (4MW capacity * hours * capacity factor)
        expected_daily = 4000 * 8 * 0.2  # Rough estimate: 4MW, 8 hours, 20% CF

        discrepancy_data = pd.DataFrame([
            {
                'Date': p.production_date,
                'Site': 'Sri Amman Solar',
                'Actual (kWh)': float(p.total_kwh) if p.total_kwh else 0,
                'Expected (kWh)': expected_daily,
            }
            for p in daily_prod
        ])

        discrepancy_data['Discrepancy %'] = (
            (discrepancy_data['Expected (kWh)'] - discrepancy_data['Actual (kWh)']) /
            discrepancy_data['Expected (kWh)'] * 100
        )
        discrepancy_data['Status'] = discrepancy_data['Discrepancy %'].apply(
            lambda x: 'Critical' if abs(x) > critical_threshold
            else 'Alert' if abs(x) > alert_threshold
            else 'Warning' if abs(x) > warning_threshold
            else 'Normal'
        )

        # Discrepancy trend chart
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=discrepancy_data['Date'],
            y=discrepancy_data['Discrepancy %'],
            mode='markers+lines',
            name='Discrepancy %',
            marker=dict(
                color=discrepancy_data['Discrepancy %'],
                colorscale='RdYlGn_r',
                size=10
            )
        ))
        fig.add_hline(y=warning_threshold, line_dash="dot", annotation_text="Warning")
        fig.add_hline(y=alert_threshold, line_dash="dash", annotation_text="Alert")
        fig.add_hline(y=critical_threshold, line_color="red", annotation_text="Critical")
        fig.update_layout(
            title='Forecast Discrepancy Trend',
            xaxis_title='Date',
            yaxis_title='Discrepancy (%)'
        )
        st.plotly_chart(fig, use_container_width=True)

        # Recent discrepancies table
        st.subheader("Recent Discrepancies")
        alerts_df = discrepancy_data[discrepancy_data['Status'] != 'Normal'].sort_values(
            'Discrepancy %', ascending=False
        ).head(10)

        if len(alerts_df) > 0:
            st.dataframe(alerts_df, use_container_width=True)
        else:
            st.success("No significant discrepancies detected in the selected period")
    else:
        st.info("No production data available for discrepancy analysis.")

with tab3:
    st.subheader("Integration Data Flow")

    st.markdown("""
    ```
    Quarterly Inspection          Daily Operations
           |                            |
           v                            v
    +-------------+            +-------------+
    | Drone Images|            | Weather API |
    | (Thermal+RGB|            | + Inverters |
    +------+------+            +------+------+
           |                          |
           v                          v
    +-------------+            +-------------+
    | ThermalGIS  |            | Forecasting |
    | XGBoost     |            | LightGBM    |
    +------+------+            +------+------+
           |                          |
           v                          v
    +-------------+            +-------------+
    | Anomalies   |            | Predictions |
    | (SQLite)    |            | (Real-time) |
    +------+------+            +------+------+
           |                          |
           +----------+---------------+
                      |
                      v
             +---------------+
             |RECONCILIATION |
             |   SERVICE     |
             +-------+-------+
                     |
        +------------+------------+
        v            v            v
    +--------+ +----------+ +---------+
    |Degrad. | |Discrep.  | | Alerts  |
    |Factors | |Detection | |         |
    +---+----+ +----+-----+ +----+----+
        |           |            |
        v           v            v
    +-----------------------------------+
    |      UNIFIED DASHBOARD            |
    +-----------------------------------+
    ```
    """)

    st.subheader("Integration Status")
    col1, col2 = st.columns(2)

    with col1:
        st.markdown("""
        ### Anomaly -> Forecasting Path
        | Step | Status |
        |------|--------|
        | Anomaly Detection | Active |
        | Severity Classification | Active |
        | Energy Loss Calculation | Active |
        | Degradation Factor | Active |
        | Forecast Adjustment | Active |
        """)

    with col2:
        st.markdown("""
        ### Forecasting -> Anomaly Path
        | Step | Status |
        |------|--------|
        | Daily Predictions | Active |
        | Actual Collection | Active |
        | Discrepancy Calculation | Active |
        | Threshold Evaluation | Active |
        | Investigation Trigger | Active |
        """)

    # Summary statistics from database
    st.subheader("Integration Metrics")

    total_inspections = session.query(func.count(Inspection.id)).scalar() or 0
    total_images = session.query(func.count(ThermalImage.id)).scalar() or 0
    total_anomalies = session.query(func.count(Anomaly.id)).scalar() or 0
    total_readings = session.query(func.count(InverterReading.id)).scalar() or 0

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Total Inspections", str(total_inspections))
    with col2:
        st.metric("Thermal Images", str(total_images))
    with col3:
        st.metric("Anomalies Detected", str(total_anomalies))
    with col4:
        st.metric("SCADA Readings", f"{total_readings:,}")
