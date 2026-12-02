import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import streamlit as st
from frontend.shared_admin import inject_css, render_workers_management

inject_css()
st.set_page_config(layout="wide")
render_workers_management(token=st.session_state.get("admin_token"), current_user=st.session_state.get("admin_user"), is_admin=False)
