"""
Trang Quản trị ADMIN — Safe Worker System.
Chỉ dành cho tài khoản có role = ADMIN.
HR đăng nhập vào đây sẽ thấy thông báo và link chuyển sang trang HR.
"""

import sys
from pathlib import Path

CURRENT_DIR  = Path(__file__).resolve().parent
FRONTEND_DIR = CURRENT_DIR.parent
PROJECT_ROOT = FRONTEND_DIR.parent
for _p in [str(PROJECT_ROOT), str(FRONTEND_DIR)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

from datetime import datetime

import streamlit as st
import streamlit.components.v1 as components

from frontend.auth_guard import init_session
from frontend.shared_admin import (
    inject_css, do_logout, render_login_page,
    render_admin_dashboard, render_workers_management,
    render_account_management, render_gate_pass_management,
    render_attendance_history_view,
    render_system_settings_view, render_audit_logs_view,
    render_user_profile,
    _b64_file, _FAVICON_PATH, _AVATAR_PATH,
)

# ── Page config ───────────────────────────────
st.set_page_config(
    page_title="Quản trị ADMIN — Safe Worker",
    page_icon=str(_FAVICON_PATH) if _FAVICON_PATH.exists() else "🛡️",
    layout="wide",
)

inject_css()

# ── Session restore ───────────────────────────
user, token = init_session()

# ══════════════════════════════════════════════
# CHƯA ĐĂNG NHẬP
# ══════════════════════════════════════════════
if not user:
    render_login_page(redirect_role="ADMIN")
    st.stop()

# ══════════════════════════════════════════════
# ĐÃ ĐĂNG NHẬP — kiểm tra role
# ══════════════════════════════════════════════
user_role = user.get("role", "")

if user_role != "ADMIN":
    # HR vào nhầm trang Admin → hiển thị thông báo rõ ràng
    st.error(
        f"⛔ Tài khoản **@{user.get('username')}** có vai trò **{user_role}**, "
        f"không có quyền truy cập trang Quản trị ADMIN."
    )
    st.info("👉 Vui lòng truy cập **Trang Nhân sự HR** bằng link bên dưới.")
    st.page_link("pages/hr.py", label="🏢 Đến trang HR", icon="🏢")
    st.divider()
    if st.button("🚪 Đăng xuất", type="secondary"):
        do_logout()
    st.stop()

# ══════════════════════════════════════════════
# GIAO DIỆN ADMIN
# ══════════════════════════════════════════════
now_str    = datetime.now().strftime("%d/%m/%Y %H:%M")
avatar_b64 = _b64_file(_AVATAR_PATH)
logo_html  = (
    f"<img src='data:image/png;base64,{avatar_b64}' "
    f"style='width:46px;height:46px;border-radius:50%;background:#fff;"
    f"padding:2px;object-fit:contain;'/>"
    if avatar_b64 else "🛡️"
)

st.markdown(f"""
<div class="portal-header">
    <div style="display:flex;justify-content:space-between;align-items:center;">
        <div style="display:flex;align-items:center;gap:14px;">
            {logo_html}
            <div>
                <h1>🛡️ Hệ thống Quản trị Toàn quyền (ADMIN)</h1>
                <p>Xin chào, <strong>{user.get('full_name')}</strong>
                   (@{user.get('username')}) &nbsp;•&nbsp;
                   Vai trò: <strong>ADMIN</strong> &nbsp;•&nbsp; {now_str}</p>
            </div>
        </div>
    </div>
</div>
""", unsafe_allow_html=True)

# Sidebar
with st.sidebar:
    if _AVATAR_PATH.exists():
        try:
            st.image(str(_AVATAR_PATH), width=60)
        except Exception:
            pass
    st.markdown("### 🛡️ Safe Worker ADMIN")
    st.markdown(f"👤 **{user.get('full_name')}**")
    st.markdown(
        f"<small>Vai trò: <strong>ADMIN</strong></small>",
        unsafe_allow_html=True,
    )
    st.divider()
    if st.button("🚪 Đăng xuất", use_container_width=True, type="secondary"):
        do_logout()
    st.divider()
    st.page_link("Home.py",    label="🏠 Kiosk Chấm công", icon="🏠")
    st.page_link("pages/hr.py", label="🏢 Trang HR",        icon="🏢")

# Tabs ADMIN (9 tabs)
tabs = st.tabs([
    "📊 Dashboard",
    "👥 Quản lý Nhân viên",
    "🔑 Tài khoản HR & Admin",
    "🚪 Yêu cầu Ra ngoài",
    "🕐 Lịch sử Chấm công",
    "⚙️ Cấu hình Hệ thống",
    "📜 Nhật ký Hoạt động",
    "👤 Cá nhân",
])

with tabs[0]: render_admin_dashboard(token)
with tabs[1]: render_workers_management(token, is_admin=True)
with tabs[2]: render_account_management(token, user)
with tabs[3]: render_gate_pass_management(token, user)
with tabs[4]: render_attendance_history_view(token)
with tabs[5]: render_system_settings_view(token)
with tabs[6]: render_audit_logs_view(token)
with tabs[7]: render_user_profile(user, token)
