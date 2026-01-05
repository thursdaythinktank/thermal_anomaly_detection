"""
Shared database configuration for Streamlit dashboard pages.
"""

import streamlit as st
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

DATABASE_URL = "sqlite:////home/beyex/solar-analysis/data/solar_analysis.db"


@st.cache_resource
def get_engine():
    """Get cached SQLAlchemy engine."""
    return create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


@st.cache_resource
def get_session():
    """Get cached database session."""
    engine = get_engine()
    Session = sessionmaker(bind=engine)
    return Session()


def execute_with_error_handling(query_func, error_message="Database error"):
    """Execute a database query with error handling.

    Args:
        query_func: A callable that executes the query
        error_message: Message to display on error

    Returns:
        Query result or None on error
    """
    try:
        return query_func()
    except Exception as e:
        st.error(f"{error_message}: {str(e)}")
        return None
