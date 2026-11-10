"""
Trang Quản lý Nhân sự HR — Safe Worker System.
Chỉ dành cho tài khoản có role = HR.
Admin đăng nhập vào đây sẽ thấy thông báo và link chuyển sang trang Admin.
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
    render_hr_dashboard, render_workers_management,
    render_gate_pass_management, render_attendance_history_view,
    render_user_profile, get_system_settings,
    _b64_file, _FAVICON_PATH, _AVATAR_PATH,
)

# ── Page config ───────────────────────────────
st.set_page_config(
    page_title="Nhân sự HR — Safe Worker",
    page_icon=str(_FAVICON_PATH) if _FAVICON_PATH.exists() else "🏢",
    layout="wide",
)

inject_css()

# ── Session restore ───────────────────────────
user, token = init_session()

# ══════════════════════════════════════════════
# CHƯA ĐĂNG NHẬP
# ══════════════════════════════════════════════
if not user:
    render_login_page(redirect_role="HR")
    st.stop()

# ══════════════════════════════════════════════
# ĐÃ ĐĂNG NHẬP — kiểm tra role
# ══════════════════════════════════════════════
user_role = user.get("role", "")

if user_role != "HR":
    # Admin vào nhầm trang HR → hiển thị thông báo rõ ràng
    st.error(
        f"⛔ Tài khoản **@{user.get('username')}** có vai trò **{user_role}**, "
        f"không phải HR."
    )
    st.info("👉 Vui lòng truy cập **Trang Quản trị ADMIN** bằng link bên dưới.")
    st.page_link("pages/admin.py", label="🛡️ Đến trang ADMIN", icon="🛡️")
    st.divider()
    if st.button("🚪 Đăng xuất", type="secondary"):
        do_logout()
    st.stop()

# ══════════════════════════════════════════════
# GIAO DIỆN HR
# ══════════════════════════════════════════════
now_str    = datetime.now().strftime("%d/%m/%Y %H:%M")
avatar_b64 = _b64_file(_AVATAR_PATH)
logo_html  = (
    f"<img src='data:image/png;base64,{avatar_b64}' "
    f"style='width:46px;height:46px;border-radius:50%;background:#fff;"
    f"padding:2px;object-fit:contain;'/>"
    if avatar_b64 else "🏢"
)

scope_text = user.get("department_scope") or "Toàn bộ"

st.markdown(f"""
<div class="portal-header-hr">
    <div style="display:flex;justify-content:space-between;align-items:center;">
        <div style="display:flex;align-items:center;gap:14px;">
            {logo_html}
            <div>
                <h1>🏢 Hệ thống Quản lý Nhân sự (HR)</h1>
                <p>Xin chào, <strong>{user.get('full_name')}</strong>
                   (@{user.get('username')}) &nbsp;•&nbsp;
                   Vai trò: <strong>HR</strong> &nbsp;•&nbsp;
                   Phạm vi: <strong>{scope_text}</strong> &nbsp;•&nbsp;
                   {now_str}</p>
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
    st.markdown("### 🏢 Safe Worker HR")
    st.markdown(f"👤 **{user.get('full_name')}**")
    st.markdown(
        f"<small>Vai trò: <strong>HR</strong></small>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<small>Phạm vi: <strong>{scope_text}</strong></small>",
        unsafe_allow_html=True,
    )
    st.divider()
    if st.button("🚪 Đăng xuất", use_container_width=True, type="secondary"):
        do_logout()
    st.divider()
    st.page_link("Home.py",       label="🏠 Kiosk Chấm công", icon="🏠")
    st.page_link("pages/admin.py", label="🛡️ Trang Admin",    icon="🛡️")

# Tabs HR (6 tabs)
tabs = st.tabs([
    "📊 Bàn làm việc",
    "👥 Hồ sơ Nhân viên",
    "🚪 Duyệt Yêu cầu Ra ngoài",
    "🕐 Lịch sử Chấm công",
    "📅 Lịch làm & Nghỉ trưa",
    "👤 Cá nhân",
])

with tabs[0]:
    render_hr_dashboard(token)

with tabs[1]:
    render_workers_management(token, is_admin=False)

with tabs[2]:
    render_gate_pass_management(token, user)

with tabs[3]:
    render_attendance_history_view(token)

with tabs[4]:
    st.subheader("📅 Lịch làm việc & Thời gian Nghỉ trưa")
    st.caption("HR chỉ có quyền xem. Liên hệ ADMIN để thay đổi cấu hình.")
    ok_s, res_s, msg_s = get_system_settings(token)
    if ok_s and res_s:
        s_map = {s["key"]: s["value"] for s in res_s.get("data", [])}
        st.info(f"""
- ⏰ **Giờ bắt đầu làm việc:** `{s_map.get('work_start_time', '08:00')}`
- ⏰ **Giờ kết thúc ca làm việc:** `{s_map.get('work_end_time', '17:00')}`
- 🍱 **Nghỉ trưa:** `{s_map.get('lunch_break_start', '12:00')} - {s_map.get('lunch_break_end', '13:00')}`
- ⏳ **Thời gian ân hạn đi trễ:** `{s_map.get('late_grace_period_mins', '15')} phút`
        """)
    else:
        st.warning(f"Không thể tải thông tin lịch làm việc: {msg_s}")

with tabs[5]:
    render_user_profile(user, token)
