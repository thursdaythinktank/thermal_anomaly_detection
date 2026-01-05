"""
Shared color definitions for Streamlit dashboard pages.
"""

# Severity colors (consistent with database severity levels)
SEVERITY_COLORS = {
    'Critical': '#dc3545',  # Red
    'Hot': '#fd7e14',       # Orange
    'Standard': '#ffc107',  # Yellow
    'Minor': '#28a745'      # Green
}

# Priority labels mapping
PRIORITY_LABELS = {
    1: 'Immediate',
    2: 'High',
    3: 'Medium',
    4: 'Low'
}

# Priority colors (for UI elements)
PRIORITY_COLORS = {
    'Immediate': '#dc3545',
    'High': '#fd7e14',
    'Medium': '#ffc107',
    'Low': '#28a745'
}

# Plotly color sequences
THERMAL_COLORS = ['#ff6b35', '#3498db', '#e74c3c', '#2ecc71', '#9b59b6']
ORANGE_SEQUENCE = ['#fff5eb', '#fee6ce', '#fdd0a2', '#fdae6b', '#fd8d3c', '#f16913', '#d94801', '#8c2d04']

# Gauge chart colors
GAUGE_STEPS = [
    {'range': [70, 85], 'color': '#ffcccc'},   # Poor health
    {'range': [85, 95], 'color': '#ffffcc'},   # Warning
    {'range': [95, 100], 'color': '#ccffcc'}   # Good health
]
