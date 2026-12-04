import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
for p in [str(PROJECT_ROOT), str(BASE_DIR)]:
    if p not in sys.path:
        sys.path.insert(0, p)

import streamlit as st

try:
    from frontend.api_client import check_backend_health
    from frontend.webcam_component import render_webcam_component
    from frontend.kiosk_header import render_kiosk_header
except ModuleNotFoundError:
    from api_client import check_backend_health
    from webcam_component import render_webcam_component
    from kiosk_header import render_kiosk_header

_FAVICON_PATH = BASE_DIR / "assets" / "favicon.png"
st.set_page_config(
    page_title="Safe Worker — Trạm Chấm Công Tự Động",
    page_icon=str(_FAVICON_PATH) if _FAVICON_PATH.exists() else "🛡️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Ẩn hoàn toàn sidebar và navigation — kiosk không cần điều hướng
st.markdown("""
<style>
    [data-testid="stSidebarNav"],
    [data-testid="stSidebar"],
    [data-testid="collapsedControl"] { display: none !important; }
    .block-container { padding-top: 1.2rem !important; padding-bottom: 1rem !important; }
</style>
""", unsafe_allow_html=True)

render_kiosk_header()

backend_ok, health_msg = check_backend_health()
if not backend_ok:
    st.warning(f"⚠️ Máy chủ chưa phản hồi: {health_msg}")

# Toàn bộ UI kiosk nằm trong webcam_component (layout 2 cột)
render_webcam_component()

st.divider()
col_l, col_r = st.columns([1, 1])
with col_l:
    st.caption("Safe Worker System © 2026 • Trạm Chấm công Kiosk Công trường")
with col_r:
    st.caption("🔗 Trang quản trị: [Admin](/admin) &nbsp;|&nbsp; [HR](/hr)", unsafe_allow_html=True)
