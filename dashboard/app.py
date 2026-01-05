"""
Unified Solar Analysis Dashboard

Main entry point for the Streamlit dashboard combining:
- Thermal anomaly analysis
- Energy forecasting
- Reconciliation monitoring
"""

import streamlit as st
import sys

sys.path.insert(0, '/home/beyex/solar-analysis')

st.set_page_config(
    page_title="Solar Analysis System",
    page_icon="",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
<style>
    .main-header {
        font-size: 2.5rem;
        font-weight: bold;
        color: #FF6B35;
        margin-bottom: 1rem;
    }
    .metric-card {
        background-color: #f0f2f6;
        border-radius: 10px;
        padding: 1rem;
        margin: 0.5rem 0;
    }
    .status-healthy { color: #28a745; }
    .status-warning { color: #ffc107; }
    .status-critical { color: #dc3545; }
</style>
""", unsafe_allow_html=True)

st.markdown('<p class="main-header">Solar Analysis System</p>', unsafe_allow_html=True)

st.markdown("""
Welcome to the unified Solar Analysis System dashboard. This platform integrates:

- **Thermal Analysis**: Drone-based thermal imaging for panel defect detection
- **Energy Forecasting**: ML-powered energy generation predictions
- **Reconciliation**: Bi-directional integration for holistic monitoring
""")

# System Status
st.subheader("System Status")
col1, col2, col3 = st.columns(3)

with col1:
    st.metric(
        label="Thermal Module",
        value="Operational",
        delta="XGBoost Ready"
    )

with col2:
    st.metric(
        label="Forecasting Module",
        value="Operational",
        delta="LightGBM 13.2% MAPE"
    )

with col3:
    st.metric(
        label="Reconciliation",
        value="Active",
        delta="Bi-directional"
    )

# Quick Navigation
st.subheader("Quick Navigation")
col1, col2, col3, col4 = st.columns(4)

with col1:
    st.markdown("""
    ### Thermal Analysis
    - View inspection results
    - Anomaly detection maps
    - Classification reports

    Navigate: **Thermal Analysis** page
    """)

with col2:
    st.markdown("""
    ### Forecasting
    - Energy predictions
    - Weather-corrected forecasts
    - Site performance

    Navigate: **Forecasting** page
    """)

with col3:
    st.markdown("""
    ### Reconciliation
    - Degradation factors
    - Discrepancy detection
    - Impact analysis

    Navigate: **Reconciliation** page
    """)

with col4:
    st.markdown("""
    ### Alerts
    - Investigation queue
    - Maintenance priorities
    - Alert history

    Navigate: **Alerts** page
    """)

# Recent Activity
st.subheader("Recent Activity")
st.info("Connect to database to view recent activity. Run `python api/main.py` to start the API server.")

# Site Overview
st.subheader("Site Portfolio")
st.markdown("""
| # | Site | Inverters | Status |
|---|------|-----------|--------|
| 1 | SDS Sun Power | 2 | Active |
| 2 | Sri Krishna Sun Power | 2 | Active |
| 3 | ARS Sunpower | 1 | Active |
| 4 | VRS Sun Power | 1 | Active |
| 5 | Chellam Sun Power | 1 | Active |
| 6 | Anithaa Weaving Mill | 1 | Active |
| 7 | Saihridham Infraa | 3 | Active |
| 8 | Strio Kaizen Hitech | 1 | Active |
| 9 | SMR Green Industry | 1 | Active |
| 10 | Dharan Green Energy | 1 | Active |
| 11 | Mahendra Next Wealth | 1 | Active |

**Total: 11 sites, 15 inverters**
""")

# Footer
st.markdown("---")
st.markdown("""
<small>
Solar Analysis System v1.0 | Thermal: ThermalGIS | Forecasting: beyex-solar |
Reconciliation: Degradation + Discrepancy Detection
</small>
""", unsafe_allow_html=True)
