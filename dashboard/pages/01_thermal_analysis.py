"""
Thermal Analysis Dashboard Page

Displays thermal inspection results, anomaly maps, and classification reports.
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta
import sys
from sqlalchemy import func

sys.path.insert(0, '/home/beyex/solar-analysis')

from db.models import (
    Base, Site, Inspection, ThermalImage, Anomaly,
    AnomalyType, SeverityLevel
)
from dashboard.config import get_session, SEVERITY_COLORS, PRIORITY_LABELS, PRIORITY_COLORS

st.set_page_config(page_title="Thermal Analysis", page_icon="", layout="wide")

st.title("Thermal Analysis")
st.markdown("Drone-based thermal imaging for solar panel defect detection")

# Get database session
try:
    session = get_session()
except Exception as e:
    st.error(f"Failed to connect to database: {e}")
    st.stop()

# Get sites from database
try:
    sites = session.query(Site).all()
    site_names = ["All Sites"] + [s.display_name or s.name for s in sites]
    site_map = {s.display_name or s.name: s.id for s in sites}
except Exception as e:
    st.error(f"Failed to load sites: {e}")
    sites = []
    site_names = ["All Sites"]
    site_map = {}

# Sidebar filters
st.sidebar.header("Filters")
selected_site = st.sidebar.selectbox("Select Site", site_names)

date_range = st.sidebar.date_input(
    "Inspection Date Range",
    value=(datetime.now() - timedelta(days=365), datetime.now()),
    max_value=datetime.now()
)

# Main content
tab1, tab2, tab3 = st.tabs(["Inspections", "Anomalies", "Analysis"])

with tab1:
    st.subheader("Recent Inspections")

    # Query inspections from database
    query = session.query(
        Inspection.inspection_date,
        Site.display_name.label('site_name'),
        Inspection.total_images,
        func.count(Anomaly.id).label('anomaly_count'),
        Inspection.status
    ).join(Site).outerjoin(ThermalImage).outerjoin(Anomaly)

    if selected_site != "All Sites":
        query = query.filter(Site.id == site_map.get(selected_site))

    query = query.group_by(Inspection.id).order_by(Inspection.inspection_date.desc())
    inspections = query.all()

    if inspections:
        inspections_data = pd.DataFrame([
            {
                'Date': insp.inspection_date,
                'Site': insp.site_name or 'Unknown',
                'Images': insp.total_images or 0,
                'Anomalies': insp.anomaly_count,
                'Status': insp.status.title() if insp.status else 'Unknown'
            }
            for insp in inspections
        ])
        st.dataframe(inspections_data, use_container_width=True)
    else:
        st.info("No inspections found for the selected criteria.")
        inspections_data = pd.DataFrame()

    # Calculate metrics from database
    total_inspections = session.query(func.count(Inspection.id)).scalar() or 0
    total_images = session.query(func.count(ThermalImage.id)).scalar() or 0
    total_anomalies = session.query(func.count(Anomaly.id)).scalar() or 0
    detection_rate = (total_anomalies / total_images * 100) if total_images > 0 else 0

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Total Inspections", str(total_inspections))
    with col2:
        st.metric("Images Analyzed", str(total_images))
    with col3:
        st.metric("Anomalies Found", str(total_anomalies))
    with col4:
        st.metric("Detection Rate", f"{detection_rate:.1f}%")

with tab2:
    st.subheader("Anomaly Distribution")

    # Query anomaly types from database
    anomaly_type_counts = session.query(
        AnomalyType.name,
        func.count(Anomaly.id).label('count'),
        AnomalyType.energy_loss_pct
    ).join(Anomaly).group_by(AnomalyType.id).all()

    if anomaly_type_counts:
        anomaly_types = pd.DataFrame([
            {
                'Type': at.name.replace('_', ' '),
                'Count': at.count,
                'Energy Loss %': float(at.energy_loss_pct) if at.energy_loss_pct else 0
            }
            for at in anomaly_type_counts
        ])

        col1, col2 = st.columns(2)

        with col1:
            fig = px.pie(
                anomaly_types,
                values='Count',
                names='Type',
                title='Anomalies by Type',
                color_discrete_sequence=px.colors.sequential.Oranges_r
            )
            st.plotly_chart(fig, use_container_width=True)

        with col2:
            fig = px.bar(
                anomaly_types,
                x='Type',
                y='Energy Loss %',
                title='Energy Loss by Anomaly Type',
                color='Energy Loss %',
                color_continuous_scale='Reds'
            )
            st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No anomaly data available.")

    # Severity distribution from database
    st.subheader("Severity Distribution")

    severity_counts = session.query(
        SeverityLevel.name,
        func.count(Anomaly.id).label('count'),
        SeverityLevel.priority
    ).join(Anomaly).group_by(SeverityLevel.id).order_by(SeverityLevel.priority).all()

    if severity_counts:
        severity_data = pd.DataFrame([
            {
                'Severity': sv.name,
                'Count': sv.count,
                'Priority': PRIORITY_LABELS.get(sv.priority, 'Unknown')
            }
            for sv in severity_counts
        ])

        fig = px.bar(
            severity_data,
            x='Severity',
            y='Count',
            color='Priority',
            title='Anomalies by Severity',
            color_discrete_map=PRIORITY_COLORS
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No severity data available.")

    # Temperature distribution
    st.subheader("Temperature Delta Distribution")

    temp_data = session.query(Anomaly.delta_t).filter(Anomaly.delta_t.isnot(None)).all()

    if temp_data:
        temps = pd.DataFrame([{'Delta T (C)': float(t.delta_t)} for t in temp_data])
        fig = px.histogram(
            temps,
            x='Delta T (C)',
            nbins=20,
            title='Temperature Delta Distribution',
            color_discrete_sequence=['#ff6b6b']
        )
        st.plotly_chart(fig, use_container_width=True)

with tab3:
    st.subheader("Thermal Analysis Configuration")

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("""
        ### Detection Model
        - **Algorithm**: XGBoost Classifier
        - **Features**: 30-feature vector
        - **Training**: Temperature differential thresholds

        ### Classification Thresholds
        | Severity | Temperature Delta |
        |----------|------------------|
        | Critical | > 25C |
        | Hot | 10-25C |
        | Standard | 3-10C |
        | Minor | < 3C |
        """)

    with col2:
        st.markdown("""
        ### Data Sources
        - **Drone**: DJI H30T
        - **Camera**: Thermal + RGB paired
        - **Palette**: IronRed
        - **Resolution**: 640x512 thermal

        ### Processing Pipeline
        1. Image ingestion
        2. Panel segmentation
        3. Cell grid detection
        4. Temperature extraction
        5. Anomaly classification
        """)

    # Site Statistics
    st.subheader("Site Statistics")

    site_stats = session.query(
        Site.display_name,
        Site.capacity_kw,
        func.count(Inspection.id).label('inspection_count')
    ).outerjoin(Inspection).group_by(Site.id).all()

    if site_stats:
        stats_df = pd.DataFrame([
            {
                'Site': s.display_name or 'Unknown',
                'Capacity (kW)': float(s.capacity_kw) if s.capacity_kw else 0,
                'Inspections': s.inspection_count
            }
            for s in site_stats
        ])
        st.dataframe(stats_df, use_container_width=True)

    # Upload new images
    st.subheader("Upload New Images")
    uploaded_files = st.file_uploader(
        "Upload thermal images for analysis",
        type=['jpg', 'jpeg', 'png', 'tiff'],
        accept_multiple_files=True
    )

    if uploaded_files:
        st.success(f"Uploaded {len(uploaded_files)} images")
        if st.button("Run Analysis"):
            with st.spinner("Analyzing images..."):
                st.info("Analysis would run here. Connect to API for actual processing.")
