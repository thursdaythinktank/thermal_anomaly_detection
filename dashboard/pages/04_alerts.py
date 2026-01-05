"""
Alerts Dashboard Page

Displays investigation queue, maintenance priorities, and alert history.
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
    AnomalyType, SeverityLevel, Alert, AlertStatus, AlertSeverity
)
from dashboard.config import get_session, SEVERITY_COLORS

st.set_page_config(page_title="Alerts", page_icon="", layout="wide")

st.title("Alerts & Investigations")
st.markdown("Investigation queue, maintenance priorities, and alert management")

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
status_filter = st.sidebar.multiselect(
    "Status",
    ["New", "Acknowledged", "In Progress", "Resolved"],
    default=["New", "Acknowledged", "In Progress"]
)

severity_filter = st.sidebar.multiselect(
    "Severity",
    ["Critical", "High", "Medium", "Low"],
    default=["Critical", "High", "Medium"]
)

site_filter = st.sidebar.selectbox("Site", site_names)

# Main content
tab1, tab2, tab3 = st.tabs(["Active Anomalies", "Investigation Queue", "Statistics"])

with tab1:
    st.subheader("Active Anomalies by Severity")

    # Get anomalies grouped by severity
    severity_counts = session.query(
        SeverityLevel.name,
        SeverityLevel.priority,
        func.count(Anomaly.id).label('count')
    ).join(Anomaly).group_by(SeverityLevel.id).order_by(SeverityLevel.priority).all()

    if severity_counts:
        # Alert summary metrics
        col1, col2, col3, col4 = st.columns(4)

        severity_dict = {s.name: s.count for s in severity_counts}

        with col1:
            critical_count = severity_dict.get('Critical', 0)
            st.metric("Critical", str(critical_count))
        with col2:
            hot_count = severity_dict.get('Hot', 0)
            st.metric("Hot", str(hot_count))
        with col3:
            standard_count = severity_dict.get('Standard', 0)
            st.metric("Standard", str(standard_count))
        with col4:
            minor_count = severity_dict.get('Minor', 0)
            st.metric("Minor", str(minor_count))

        # Severity pie chart
        col1, col2 = st.columns(2)

        severity_df = pd.DataFrame([
            {'Severity': s.name, 'Count': s.count}
            for s in severity_counts
        ])

        with col1:
            fig = px.pie(
                severity_df,
                values='Count',
                names='Severity',
                title='Anomalies by Severity',
                color='Severity',
                color_discrete_map=SEVERITY_COLORS
            )
            st.plotly_chart(fig, use_container_width=True)

        # Anomaly type distribution
        type_counts = session.query(
            AnomalyType.name,
            func.count(Anomaly.id).label('count')
        ).join(Anomaly).group_by(AnomalyType.id).all()

        with col2:
            if type_counts:
                type_df = pd.DataFrame([
                    {'Type': t.name.replace('_', ' '), 'Count': t.count}
                    for t in type_counts
                ])
                fig = px.pie(
                    type_df,
                    values='Count',
                    names='Type',
                    title='Anomalies by Type',
                    color_discrete_sequence=['#ff6b35', '#3498db', '#e74c3c', '#2ecc71', '#9b59b6']
                )
                st.plotly_chart(fig, use_container_width=True)

        # Anomaly details table
        st.subheader("Recent Anomalies")

        # Get recent anomalies with details
        recent_anomalies = session.query(
            Anomaly.id,
            Anomaly.delta_t,
            Anomaly.max_temp,
            Anomaly.created_at,
            AnomalyType.name.label('type_name'),
            SeverityLevel.name.label('severity_name'),
            SeverityLevel.priority
        ).join(AnomalyType).join(SeverityLevel).order_by(
            SeverityLevel.priority, Anomaly.created_at.desc()
        ).limit(20).all()

        if recent_anomalies:
            anomaly_df = pd.DataFrame([
                {
                    'ID': str(a.id)[:8],
                    'Type': a.type_name.replace('_', ' '),
                    'Severity': a.severity_name,
                    'Delta T (C)': float(a.delta_t) if a.delta_t else 0,
                    'Max Temp (C)': float(a.max_temp) if a.max_temp else 0,
                    'Created': a.created_at.strftime('%Y-%m-%d %H:%M') if a.created_at else 'N/A'
                }
                for a in recent_anomalies
            ])
            st.dataframe(anomaly_df, use_container_width=True)
    else:
        st.info("No anomaly data available.")

with tab2:
    st.subheader("Investigation Queue")
    st.markdown("Sites requiring attention based on thermal analysis")

    # Get high-priority anomalies
    critical_anomalies = session.query(
        Anomaly.id,
        Anomaly.delta_t,
        Anomaly.feature_vector,
        AnomalyType.name.label('type'),
        SeverityLevel.name.label('severity'),
        SeverityLevel.action_required
    ).join(AnomalyType).join(SeverityLevel).filter(
        SeverityLevel.priority <= 2  # Critical and Hot
    ).order_by(SeverityLevel.priority, Anomaly.delta_t.desc()).limit(10).all()

    if critical_anomalies:
        queue_data = []
        for i, a in enumerate(critical_anomalies, 1):
            feature = a.feature_vector or {}
            queue_data.append({
                'Priority': i,
                'Type': a.type.replace('_', ' '),
                'Severity': a.severity,
                'Delta T': f"{float(a.delta_t):.1f}C" if a.delta_t else 'N/A',
                'Stack': feature.get('stack_id', 'N/A'),
                'Position': feature.get('position_id', 'N/A'),
                'Action': a.action_required or 'Monitor'
            })

        queue_df = pd.DataFrame(queue_data)
        st.dataframe(queue_df, use_container_width=True)

        # Priority breakdown
        st.subheader("Investigation Priority Matrix")

        fig = go.Figure(data=go.Heatmap(
            z=[[3, 2], [2, 1]],
            x=['Recent Inspection', 'No Recent Inspection'],
            y=['High Severity', 'Low Severity'],
            text=[['Medium', 'Critical'], ['Low', 'Medium']],
            texttemplate="%{text}",
            colorscale='RdYlGn_r'
        ))
        fig.update_layout(title='Investigation Priority Matrix')
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.success("No critical or hot anomalies requiring immediate investigation.")

with tab3:
    st.subheader("Anomaly Statistics")

    # Temperature distribution
    temp_data = session.query(Anomaly.delta_t).filter(Anomaly.delta_t.isnot(None)).all()

    if temp_data:
        temps = [float(t.delta_t) for t in temp_data]

        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Total Anomalies", str(len(temps)))
        with col2:
            st.metric("Avg Delta T", f"{np.mean(temps):.1f}C")
        with col3:
            st.metric("Max Delta T", f"{np.max(temps):.1f}C")
        with col4:
            st.metric("Min Delta T", f"{np.min(temps):.1f}C")

        # Temperature histogram
        fig = px.histogram(
            x=temps,
            nbins=25,
            title='Temperature Delta Distribution',
            labels={'x': 'Delta T (C)', 'y': 'Count'},
            color_discrete_sequence=['#ff6b6b']
        )
        fig.add_vline(x=3, line_dash="dot", annotation_text="Minor Threshold")
        fig.add_vline(x=10, line_dash="dash", annotation_text="Standard Threshold")
        fig.add_vline(x=25, line_color="red", annotation_text="Critical Threshold")
        st.plotly_chart(fig, use_container_width=True)

        # Anomaly by type and severity heatmap
        st.subheader("Type vs Severity Matrix")

        type_severity = session.query(
            AnomalyType.name.label('type'),
            SeverityLevel.name.label('severity'),
            func.count(Anomaly.id).label('count')
        ).join(Anomaly, Anomaly.anomaly_type_id == AnomalyType.id).join(
            SeverityLevel, Anomaly.severity_id == SeverityLevel.id
        ).group_by(AnomalyType.id, SeverityLevel.id).all()

        if type_severity:
            # Create matrix
            types = sorted(set(ts.type for ts in type_severity))
            severities = ['Critical', 'Hot', 'Standard', 'Minor']

            matrix = []
            for sev in severities:
                row = []
                for typ in types:
                    count = next((ts.count for ts in type_severity if ts.type == typ and ts.severity == sev), 0)
                    row.append(count)
                matrix.append(row)

            fig = go.Figure(data=go.Heatmap(
                z=matrix,
                x=[t.replace('_', ' ') for t in types],
                y=severities,
                colorscale='Reds',
                text=matrix,
                texttemplate="%{text}"
            ))
            fig.update_layout(title='Anomaly Count by Type and Severity')
            st.plotly_chart(fig, use_container_width=True)

    # Inspection summary
    st.subheader("Inspection Summary")

    inspections = session.query(
        Inspection.inspection_date,
        Site.display_name.label('site'),
        Inspection.total_images,
        Inspection.status
    ).join(Site).order_by(Inspection.inspection_date.desc()).all()

    if inspections:
        insp_df = pd.DataFrame([
            {
                'Date': i.inspection_date,
                'Site': i.site or 'Unknown',
                'Images': i.total_images or 0,
                'Status': i.status.title() if i.status else 'Unknown'
            }
            for i in inspections
        ])
        st.dataframe(insp_df, use_container_width=True)
