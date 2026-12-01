"""
Trang Quản trị ADMIN — Safe Worker System v2.0.
Tập trung vào giám sát kết quả chấm công, PPE, báo cáo, audit logs và quản trị cấu hình hệ thống.
Không trùng lặp chức năng đăng ký khuôn mặt / quản lý hồ sơ công nhân của HR.
"""

import sys
from datetime import datetime
from pathlib import Path

CURRENT_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = CURRENT_DIR.parent
PROJECT_ROOT = FRONTEND_DIR.parent
for _p in [str(PROJECT_ROOT), str(FRONTEND_DIR)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

import streamlit as st

from frontend.auth_guard import init_session
from frontend.shared_admin import (
    _AVATAR_PATH,
    _FAVICON_PATH,
    _b64_file,
    do_logout,
    inject_css,
    render_account_management,
    render_admin_dashboard,
    render_attendance_history_view,
    render_audit_logs_view,
    render_departments_and_areas,
    render_face_recognition_logs_view,
    render_gate_pass_management,
    render_login_page,
    render_ppe_monitoring_view,
    render_reports_view,
    render_system_settings_view,
    render_user_profile,
)

st.set_page_config(
    page_title="Quản trị ADMIN — Safe Worker",
    page_icon=str(_FAVICON_PATH) if _FAVICON_PATH.exists() else "🛡️",
    layout="wide",
)

inject_css()

user, token = init_session()

if not user:
    render_login_page(redirect_role="ADMIN")
    st.stop()

user_role = user.get("role", "")
if user_role != "ADMIN":
    st.error(
        f"Tài khoản **@{user.get('username')}** có vai trò **{user_role}**, "
        "không có quyền truy cập trang Quản trị ADMIN."
    )
    st.info("Vui lòng truy cập Trang Nhân sự HR bên dưới.")
    st.page_link("pages/hr.py", label="Đến trang HR")
    st.divider()
    if st.button("Đăng xuất", type="secondary"):
        do_logout()
    st.stop()

now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
avatar_b64 = _b64_file(_AVATAR_PATH)
logo_html = (
    f"<img src='data:image/png;base64,{avatar_b64}' "
    f"style='width:46px;height:46px;border-radius:50%;background:#fff;"
    f"padding:2px;object-fit:contain;'/>"
    if avatar_b64
    else ""
)

st.markdown(
    f"""
<div class="portal-header">
    <div style="display:flex;justify-content:space-between;align-items:center;">
        <div style="display:flex;align-items:center;gap:14px;">
            {logo_html}
            <div>
                <h1>Cổng Quản trị &amp; Giám sát Hệ thống (ADMIN)</h1>
                <p>Xin chào, <strong>{user.get('full_name')}</strong>
                   (@{user.get('username')}) &nbsp;•&nbsp;
                   Vai trò: <strong>ADMIN</strong> &nbsp;•&nbsp; {now_str}</p>
            </div>
        </div>
    </div>
</div>
""",
    unsafe_allow_html=True,
)

with st.sidebar:
    if _AVATAR_PATH.exists():
        try:
            st.image(str(_AVATAR_PATH), width=56)
        except Exception:
            pass
    st.markdown("### Safe Worker ADMIN")
    st.markdown(f"**{user.get('full_name')}** (`@{user.get('username')}`)")
    st.caption("Vai trò: Quản trị viên (ADMIN)")
    st.divider()
    if st.button("Đăng xuất", use_container_width=True, type="secondary"):
        do_logout()
    st.divider()
    st.page_link("Home.py", label="Kiosk Chấm công")
    st.page_link("pages/hr.py", label="Cổng Nhân sự HR")

tabs = st.tabs([
    "Dashboard",
    "Giám sát PPE",
    "Nhận diện khuôn mặt",
    "Lịch sử chấm công",
    "Báo cáo & Xuất file",
    "Yêu cầu ra ngoài",
    "Phòng ban & Khu vực",
    "Tài khoản ADMIN/HR",
    "Cấu hình hệ thống",
    "Audit Logs",
    "Cá nhân",
])

with tabs[0]:
    render_admin_dashboard(token)
with tabs[1]:
    render_ppe_monitoring_view(token)
with tabs[2]:
    render_face_recognition_logs_view(token)
with tabs[3]:
    render_attendance_history_view(token, current_user=user)
with tabs[4]:
    render_reports_view(token)
with tabs[5]:
    render_gate_pass_management(token, user)
with tabs[6]:
    render_departments_and_areas(token)
with tabs[7]:
    render_account_management(token, user)
with tabs[8]:
    render_system_settings_view(token)
with tabs[9]:
    render_audit_logs_view(token)
with tabs[10]:
    render_user_profile(user, token)
