"""
Shared module — CSS, helpers, và tất cả render functions dùng chung
cho cả trang Admin (/pages/admin.py) và HR (/pages/hr.py).

Import trong trang Streamlit:
    from frontend.shared_admin import (
        inject_css, fmt_date, fmt_datetime, validate_phone,
        status_badge_html, ppe_badge_html, gate_pass_badge_html,
        render_login_page, render_workers_management,
        render_gate_pass_management, render_attendance_history_view,
        render_user_profile, render_admin_dashboard,
        render_account_management, render_departments_and_areas,
        render_system_settings_view, render_audit_logs_view,
        render_hr_dashboard,
        PROJECT_ROOT, FRONTEND_DIR, _b64_file, _ASSETS_DIR,
        _FAVICON_PATH, _AVATAR_PATH, do_logout,
    )
"""

import sys
import base64
import csv
import io
import re
from datetime import datetime, date, timedelta
from pathlib import Path

# ── Path setup ────────────────────────────────
CURRENT_DIR  = Path(__file__).resolve().parent          # frontend/
PROJECT_ROOT = CURRENT_DIR.parent                        # project root
FRONTEND_DIR = CURRENT_DIR
_ASSETS_DIR  = CURRENT_DIR / "assets"
_FAVICON_PATH = _ASSETS_DIR / "favicon.png"
_AVATAR_PATH  = _ASSETS_DIR / "avatar_small.png"

for _p in [str(PROJECT_ROOT), str(FRONTEND_DIR)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

import streamlit as st
import streamlit.components.v1 as components

from frontend.api_client import (
    login_admin, check_backend_health, get_current_admin_info,
    change_admin_password,
    get_accounts_list, create_account, update_account, delete_account,
    register_worker, get_workers_list, get_worker_detail,
    update_worker, delete_worker, check_worker_code_exists,
    capture_attendance, get_today_attendance,
    get_attendance_history, get_attendance_stats,
    get_admin_dashboard_metrics, get_hr_dashboard_metrics,
    get_unmarked_workers, get_late_workers,
    create_gate_pass, get_gate_passes, approve_gate_pass,
    mark_gate_pass_outside, mark_gate_pass_returned,
    get_departments_list, create_department,
    update_department, delete_department,
    get_work_areas_list, create_work_area,
    update_work_area, delete_work_area,
    get_system_settings, update_system_settings,
    get_audit_logs,
)


# ══════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════

def _b64_file(path: Path) -> str:
    if path.exists():
        try:
            return base64.b64encode(path.read_bytes()).decode()
        except Exception:
            pass
    return ""


def fmt_date(val) -> str:
    if not val:
        return "—"
    try:
        return datetime.strptime(str(val)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        return str(val)


def fmt_datetime(val) -> str:
    if not val:
        return "—"
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(val)[:16]


def validate_phone(phone: str) -> bool:
    clean = phone.strip().replace(" ", "").replace("-", "")
    return bool(re.match(r'^(0|\+84)\d{9,10}$', clean))


def status_badge_html(status_val: str) -> str:
    _map = {
        "ACTIVE":    '<span class="badge-active">🟢 Đang làm việc</span>',
        "LOCKED":    '<span class="badge-locked">🔒 Đã khóa</span>',
        "INACTIVE":  '<span class="badge-inactive">⚪ Đã nghỉ việc</span>',
        "SUSPENDED": '<span class="badge-locked">🔴 Tạm đình chỉ</span>',
    }
    return _map.get(status_val, f"<span>{status_val}</span>")


def ppe_badge_html(result: str) -> str:
    return {
        "PASS":    '<span class="badge-pass">✅ ĐẠT</span>',
        "FAIL":    '<span class="badge-fail">❌ KHÔNG ĐẠT</span>',
        "UNKNOWN": '<span class="badge-unk">❓ Không rõ</span>',
    }.get(result, f"<span>{result}</span>")


def gate_pass_badge_html(status_val: str) -> str:
    return {
        "PENDING":   '<span class="badge-pending">⏳ Chờ duyệt</span>',
        "APPROVED":  '<span class="badge-approved">✅ Đã duyệt</span>',
        "REJECTED":  '<span class="badge-rejected">❌ Từ chối</span>',
        "OUTSIDE":   '<span class="badge-outside">🚶 Đang ở ngoài</span>',
        "RETURNED":  '<span class="badge-returned">🏠 Đã quay lại</span>',
        "OVERDUE":   '<span class="badge-overdue">⚠️ QUÁ THỜI GIAN</span>',
        "CANCELLED": '<span class="badge-inactive">🚫 Đã hủy</span>',
    }.get(status_val, f"<span>{status_val}</span>")


# ══════════════════════════════════════════════
# CSS — inject vào đầu mỗi trang
# ══════════════════════════════════════════════

def inject_css() -> None:
    """Gọi hàm này ở đầu mỗi trang Streamlit để nạp toàn bộ CSS chung."""
    st.markdown("""
<style>
    [data-testid="stSidebarNav"] { display: none !important; }

    .portal-header {
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 60%, #0369a1 100%);
        padding: 20px 24px; border-radius: 12px; color: white; margin-bottom: 16px;
    }
    .portal-header-hr {
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 60%, #047857 100%);
        padding: 20px 24px; border-radius: 12px; color: white; margin-bottom: 16px;
    }
    .portal-header h1, .portal-header-hr h1 { font-size: 22px; font-weight: 800; margin: 0 0 2px; }
    .portal-header p,  .portal-header-hr p  { font-size: 13px; color: #bae6fd; margin: 0; }

    .metric-card {
        background: #1e293b; border: 1px solid #334155; border-radius: 10px;
        padding: 14px 16px; text-align: center;
    }
    .metric-card .val { font-size: 28px; font-weight: 800; color: #38bdf8; }
    .metric-card .lbl { font-size: 12px; color: #94a3b8; margin-top: 3px; }

    .metric-card-danger {
        background: #450a0a; border: 1px solid #ef4444; border-radius: 10px;
        padding: 14px 16px; text-align: center;
    }
    .metric-card-danger .val { font-size: 28px; font-weight: 800; color: #f87171; }
    .metric-card-danger .lbl { font-size: 12px; color: #fecaca; margin-top: 3px; }

    .metric-card-warning {
        background: #451a03; border: 1px solid #f59e0b; border-radius: 10px;
        padding: 14px 16px; text-align: center;
    }
    .metric-card-warning .val { font-size: 28px; font-weight: 800; color: #fbbf24; }
    .metric-card-warning .lbl { font-size: 12px; color: #fde68a; margin-top: 3px; }

    .badge-admin    { background:#1e3a8a;color:#93c5fd;border:1px solid #3b82f6;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700; }
    .badge-hr       { background:#064e3b;color:#6ee7b7;border:1px solid #10b981;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700; }
    .badge-active   { background:#064e3b;color:#34d399;border:1px solid #10b981;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700; }
    .badge-locked   { background:#450a0a;color:#fca5a5;border:1px solid #ef4444;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700; }
    .badge-inactive { background:#1c1917;color:#a8a29e;border:1px solid #57534e;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700; }
    .badge-pending  { background:#451a03;color:#fde68a;border:1px solid #f59e0b;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700; }
    .badge-approved { background:#064e3b;color:#6ee7b7;border:1px solid #10b981;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700; }
    .badge-rejected { background:#450a0a;color:#fca5a5;border:1px solid #ef4444;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700; }
    .badge-outside  { background:#1e3a8a;color:#bfdbfe;border:1px solid #3b82f6;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700; }
    .badge-returned { background:#065f46;color:#d1fae5;border:1px solid #34d399;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700; }
    .badge-overdue  { background:#7f1d1d;color:#fecaca;border:1px solid #dc2626;padding:2px 8px;border-radius:10px;font-size:11px;font-weight:800;animation:blink 1.5s infinite; }
    .badge-pass     { background:#064e3b;color:#34d399;border:1px solid #10b981;padding:1px 7px;border-radius:8px;font-size:11px;font-weight:700; }
    .badge-fail     { background:#450a0a;color:#fca5a5;border:1px solid #ef4444;padding:1px 7px;border-radius:8px;font-size:11px;font-weight:700; }
    .badge-unk      { background:#1c1917;color:#a8a29e;border:1px solid #57534e;padding:1px 7px;border-radius:8px;font-size:11px;font-weight:700; }

    @keyframes blink { 0%,100%{opacity:1} 50%{opacity:.4} }
</style>
""", unsafe_allow_html=True)


# ══════════════════════════════════════════════
# LOGOUT
# ══════════════════════════════════════════════

def do_logout() -> None:
    """Xóa session, xóa localStorage/cookie rồi rerun."""
    for k in ["admin_user", "admin_token"]:
        st.session_state[k] = None
    st.session_state["_session_restored"]  = True
    st.session_state["_logout_triggered"] = True
    # Xóa token khỏi browser storage
    components.html("""
    <script>
    (function(){
        try {
            localStorage.removeItem('sw_admin_token');
            document.cookie = "sw_admin_token=;path=/;expires=Thu, 01 Jan 1970 00:00:00 UTC;SameSite=Lax";
            if(window.parent){
                try{window.parent.localStorage.removeItem('sw_admin_token');}catch(e){}
                try{window.parent.document.cookie="sw_admin_token=;path=/;expires=Thu, 01 Jan 1970 00:00:00 UTC;SameSite=Lax";}catch(e){}
                const url = new URL(window.parent.location.href);
                url.searchParams.delete('_tk');
                window.parent.location.replace(url.pathname);
            }
        } catch(e){}
    })();
    </script>
    """, height=0)
    st.rerun()


# ══════════════════════════════════════════════
# FORM ĐĂNG NHẬP CHUNG
# ══════════════════════════════════════════════

def render_login_page(redirect_role: str = "") -> None:
    """
    Hiển thị form đăng nhập.

    Args:
        redirect_role: Nếu đặt là "ADMIN" hoặc "HR", sau đăng nhập thành công
                       sẽ kiểm tra role khớp. Nếu sai role hiển thị thông báo
                       rõ ràng thay vì redirect nhầm trang.
    """
    c1, c2, c3 = st.columns([1, 1.8, 1])
    with c2:
        st.markdown("<div style='margin-top:32px'></div>", unsafe_allow_html=True)
        avatar_b64 = _b64_file(_AVATAR_PATH)
        logo_html = (
            f"<img src='data:image/png;base64,{avatar_b64}' "
            f"style='width:76px;height:76px;border-radius:50%;background:#fff;padding:2px;"
            f"box-shadow:0 6px 20px rgba(0,0,0,.4);margin-bottom:12px;object-fit:contain;'/>"
            if avatar_b64 else "<div style='font-size:48px;'>🛡️</div>"
        )

        # Tiêu đề khác nhau cho từng trang
        if redirect_role == "ADMIN":
            page_label = "Quản trị hệ thống (ADMIN)"
            hint = "`admin` / `admin123`"
            hint_role = "ADMIN"
        elif redirect_role == "HR":
            page_label = "Quản lý Nhân sự (HR)"
            hint = "`hr_demo` / `hr123`"
            hint_role = "HR"
        else:
            page_label = "Cổng Quản trị & Nhân sự"
            hint = "`admin` / `admin123`  hoặc  `hr_demo` / `hr123`"
            hint_role = ""

        st.markdown(f"""
        <div style='text-align:center;margin-bottom:20px;'>
            {logo_html}
            <h2 style='margin:4px 0;'>{page_label}</h2>
            <p style='color:#94a3b8;font-size:14px;'>Safe Worker — Vui lòng đăng nhập</p>
        </div>
        """, unsafe_allow_html=True)

        backend_ok, health_msg = check_backend_health()
        if not backend_ok:
            st.error(f"⚠️ {health_msg}")
            st.info("💡 Khởi chạy backend: `uvicorn backend.app.main:app --reload`")

        with st.form("login_form", clear_on_submit=False):
            username = st.text_input("Tên đăng nhập", placeholder="admin hoặc hr_demo",
                                     autocomplete="username")
            password = st.text_input("Mật khẩu", type="password",
                                     placeholder="••••••••", autocomplete="current-password")
            submitted = st.form_submit_button("🚀 Đăng nhập", use_container_width=True,
                                              type="primary")

            if submitted:
                if not username.strip() or not password.strip():
                    st.error("❌ Vui lòng nhập đầy đủ tên đăng nhập và mật khẩu.")
                else:
                    with st.spinner("⏳ Đang xác thực..."):
                        ok, data, msg = login_admin(username.strip(), password.strip())

                    if ok and data:
                        actual_role = data.get("admin", {}).get("role", "")
                        # Kiểm tra role có khớp với trang đang đăng nhập không
                        if redirect_role and actual_role != redirect_role:
                            other_page = "hr" if redirect_role == "ADMIN" else "admin"
                            st.warning(
                                f"⚠️ Tài khoản này có vai trò **{actual_role}**, "
                                f"không phải **{redirect_role}**. "
                                f"Vui lòng truy cập trang [{other_page.upper()}](/{other_page}) "
                                f"hoặc dùng đúng tài khoản {redirect_role}."
                            )
                        else:
                            # Lưu vào session và localStorage
                            token = data.get("access_token")
                            st.session_state["admin_token"] = token
                            st.session_state["admin_user"]  = data.get("admin")
                            # Lưu vào browser localStorage để restore khi reload
                            components.html(f"""
                            <script>
                            try {{
                                localStorage.setItem('sw_admin_token', {repr(token)});
                                if(window.parent) {{
                                    try{{window.parent.localStorage.setItem('sw_admin_token', {repr(token)});}}catch(e){{}}
                                    try{{
                                        document.cookie="sw_admin_token="+encodeURIComponent({repr(token)})+";path=/;max-age=86400;SameSite=Lax";
                                        window.parent.document.cookie="sw_admin_token="+encodeURIComponent({repr(token)})+";path=/;max-age=86400;SameSite=Lax";
                                    }}catch(e){{}}
                                }}
                            }} catch(e) {{}}
                            </script>
                            """, height=0)
                            st.success("✅ Đăng nhập thành công!")
                            st.rerun()
                    else:
                        st.error(f"❌ {msg}")

        st.caption(f"🔒 Tài khoản mặc định: {hint}")


# ══════════════════════════════════════════════
# TABLE HELPER
# ══════════════════════════════════════════════

def _render_attendance_table(records: list) -> None:
    COL_W   = [1.2, 2.0, 1.5, 1.4, 1.4, 1.2, 1.1]
    HEADERS = ["Mã CN", "Họ tên", "Bộ phận", "Vào ca", "Ra ca", "Trạng thái", "PPE"]
    hd = st.columns(COL_W)
    for c, h in zip(hd, HEADERS):
        c.markdown(
            f"<span style='font-size:11px;font-weight:700;color:#64748b;"
            f"text-transform:uppercase'>{h}</span>",
            unsafe_allow_html=True,
        )
    st.markdown("<hr style='margin:3px 0 6px;border-color:#1e293b;'>", unsafe_allow_html=True)
    for r in records:
        row = st.columns(COL_W)
        row[0].markdown(f"`{r.get('worker_code','')}`")
        row[1].markdown(f"**{r.get('worker_name','')}**")
        row[2].markdown(r.get("department") or "—")
        row[3].markdown(fmt_datetime(r.get("check_in")))
        row[4].markdown(fmt_datetime(r.get("check_out")))
        status_map = {"PRESENT": "🟢 Đúng giờ", "ABSENT": "🔴 Vắng", "LATE": "🟡 Đi trễ"}
        row[5].markdown(status_map.get(r.get("status", ""), r.get("status", "—")))
        checks = r.get("checks", [])
        if checks:
            row[6].markdown(ppe_badge_html(checks[-1].get("result", "UNKNOWN")),
                            unsafe_allow_html=True)
        else:
            row[6].markdown("—")
        st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>", unsafe_allow_html=True)


# ══════════════════════════════════════════════
# RENDER: ADMIN DASHBOARD
# ══════════════════════════════════════════════

def render_admin_dashboard(token: str) -> None:
    st.subheader("📊 Dashboard Quản trị Toàn cảnh")
    ok, metrics, msg = get_admin_dashboard_metrics(token)
    if not ok or not metrics:
        st.warning(f"Không thể tải số liệu: {msg}")
        return

    m1, m2, m3, m4, m5 = st.columns(5)
    for col, val, lbl in [
        (m1, metrics.get("total_workers", 0),          "Tổng Nhân viên"),
        (m2, metrics.get("total_hr_accounts", 0),      "Tài khoản HR"),
        (m3, metrics.get("checked_in_count", 0),       "Đã CHECK IN"),
        (m4, metrics.get("not_checked_in_count", 0),   "Chưa CHECK IN"),
        (m5, metrics.get("checked_out_count", 0),      "Đã CHECK OUT"),
    ]:
        cls = "metric-card-warning" if "Chưa" in lbl else "metric-card"
        col.markdown(
            f'<div class="{cls}"><div class="val">{val}</div>'
            f'<div class="lbl">{lbl}</div></div>',
            unsafe_allow_html=True,
        )

    st.write("")
    g1, g2, g3, g4 = st.columns(4)
    for col, val, lbl, cls in [
        (g1, metrics.get("pending_gate_pass_count", 0),  "Đơn ra ngoài chờ duyệt",    "metric-card-warning"),
        (g2, metrics.get("outside_workers_count", 0),    "Đang ở ngoài công trường",   "metric-card"),
        (g3, metrics.get("overdue_gate_pass_count", 0),  "Quá hạn chưa quay lại",      "metric-card-danger"),
        (g4, metrics.get("ppe_alerts_today", 0),         "Cảnh báo PPE vi phạm",        "metric-card-danger"),
    ]:
        col.markdown(
            f'<div class="{cls}"><div class="val">{val}</div>'
            f'<div class="lbl">{lbl}</div></div>',
            unsafe_allow_html=True,
        )

    st.caption(f"Dữ liệu hôm nay ({metrics.get('today')})")
    st.divider()

    st.markdown("#### 📋 10 Lượt Chấm công Mới nhất")
    att_ok, att_data, _ = get_today_attendance(token, limit=10)
    if att_ok and att_data and att_data.get("data"):
        _render_attendance_table(att_data.get("data", []))
    else:
        st.info("Chưa có lượt chấm công nào trong ngày hôm nay.")

    st.divider()
    st.markdown("#### 📜 Nhật ký Hoạt động Gần đây")
    log_ok, log_data, _ = get_audit_logs(token, limit=6)
    if log_ok and log_data and log_data.get("data"):
        for lrow in log_data.get("data", []):
            st.markdown(
                f"- **{fmt_datetime(lrow.get('created_at'))}** | "
                f"`@{lrow.get('username')}` ({lrow.get('role')}) — "
                f"`{lrow.get('action')}`: {lrow.get('details') or ''}"
            )
    else:
        st.caption("Chưa có nhật ký hoạt động gần đây.")


# ══════════════════════════════════════════════
# RENDER: HR DASHBOARD
# ══════════════════════════════════════════════

def render_hr_dashboard(token: str) -> None:
    st.subheader("📊 Bàn Làm việc Nhân sự")
    ok, metrics, msg = get_hr_dashboard_metrics(token)
    if not ok or not metrics:
        st.warning(f"Không thể tải số liệu: {msg}")
        return

    st.markdown(f"""
    <div style="background:#1e293b;border:1px solid #334155;border-radius:10px;
    padding:12px 18px;margin-bottom:14px;display:flex;
    justify-content:space-between;align-items:center;">
        <div>⏰ <strong>Ca làm việc:</strong>
             <code style="color:#38bdf8;">{metrics.get('work_time_info')}</code></div>
        <div>🍱 <strong>Nghỉ trưa:</strong>
             <code style="color:#34d399;">{metrics.get('lunch_break_info')}</code></div>
        <div>📅 <strong>Hôm nay:</strong> <code>{metrics.get('today')}</code></div>
    </div>
    """, unsafe_allow_html=True)

    m1, m2, m3, m4 = st.columns(4)
    for col, val, lbl, cls in [
        (m1, metrics.get("managed_workers_count", 0),  "Nhân viên Quản lý",         "metric-card"),
        (m2, metrics.get("checked_in_count", 0),       "Đã CHECK IN hôm nay",        "metric-card"),
        (m3, metrics.get("not_checked_in_count", 0),   "Chưa CHECK IN (Vắng)",       "metric-card-warning"),
        (m4, metrics.get("checked_out_count", 0),      "Đã CHECK OUT",               "metric-card"),
    ]:
        col.markdown(
            f'<div class="{cls}"><div class="val">{val}</div>'
            f'<div class="lbl">{lbl}</div></div>',
            unsafe_allow_html=True,
        )

    st.write("")
    g1, g2, g3, g4 = st.columns(4)
    for col, val, lbl, cls in [
        (g1, metrics.get("late_workers_count", 0),      "Nhân viên đi trễ hôm nay",   "metric-card-warning"),
        (g2, metrics.get("pending_gate_pass_count", 0), "Đơn ra ngoài chờ duyệt",     "metric-card-warning"),
        (g3, metrics.get("outside_workers_count", 0),   "Đang ở ngoài",               "metric-card"),
        (g4, metrics.get("overdue_gate_pass_count", 0), "Quá hạn chưa về",            "metric-card-danger"),
    ]:
        col.markdown(
            f'<div class="{cls}"><div class="val">{val}</div>'
            f'<div class="lbl">{lbl}</div></div>',
            unsafe_allow_html=True,
        )

    st.divider()
    tab_unmarked, tab_late = st.tabs([
        "⚠️ Chưa CHECK IN Hôm nay",
        "🟡 Đi trễ",
    ])
    with tab_unmarked:
        u_ok, u_data, _ = get_unmarked_workers(token)
        if u_ok and u_data and u_data.get("data"):
            ulist = u_data.get("data", [])
            st.warning(f"**{len(ulist)}** nhân viên chưa CHECK IN hôm nay.")
            for w in ulist:
                col = st.columns([1.5, 2.5, 2, 2, 2])
                col[0].markdown(f"`{w.get('worker_code')}`")
                col[1].markdown(f"**{w.get('full_name')}**")
                col[2].markdown(w.get("department") or "—")
                col[3].markdown(w.get("phone") or "—")
                col[4].markdown('<span class="badge-fail">🔴 Chưa chấm công</span>',
                                unsafe_allow_html=True)
                st.markdown("<hr style='margin:2px 0;border-color:#1e293b;'>",
                            unsafe_allow_html=True)
        else:
            st.success("Tất cả nhân viên đã CHECK IN hôm nay.")

    with tab_late:
        l_ok, l_data, _ = get_late_workers(token)
        if l_ok and l_data and l_data.get("data"):
            llist = l_data.get("data", [])
            st.info(f"**{len(llist)}** lượt vào ca sau giờ quy định.")
            _render_attendance_table(llist)
        else:
            st.success("Không có nhân viên đi trễ hôm nay.")


# ── Cấu hình & Ánh xạ trạng thái Công nhân (Tiếng Việt) ──
WORKER_STATUS_OPTIONS = ["Đang làm việc", "Đã nghỉ việc", "Tạm đình chỉ"]
WORKER_STATUS_TO_CODE = {
    "Đang làm việc": "ACTIVE",
    "Đã nghỉ việc": "INACTIVE",
    "Tạm đình chỉ": "SUSPENDED",
}
WORKER_CODE_TO_TEXT = {
    "ACTIVE": "Đang làm việc",
    "INACTIVE": "Đã nghỉ việc",
    "SUSPENDED": "Tạm đình chỉ",
}


# ══════════════════════════════════════════════
# RENDER: WORKERS (dùng chung ADMIN & HR)
# ══════════════════════════════════════════════

def render_workers_management(token: str, is_admin: bool) -> None:
    st.subheader("👥 Quản lý Hồ sơ Công nhân")
    # Tab đăng ký chỉ hiện với HR (is_admin=False)
    # Admin chỉ xem danh sách, sửa, xóa — không đăng ký mới
    if is_admin:
        # Admin: chỉ danh sách
        tab_list, = st.tabs(["📋 Danh sách Công nhân"])
    else:
        tab_list, tab_create = st.tabs(["📋 Danh sách Công nhân", "➕ Đăng ký Công nhân Mới"])

    # ── Đăng ký mới — chỉ HR ──
    if not is_admin:
        with tab_create:
            c_cam, c_form = st.columns([1, 1], gap="large")
        with c_cam:
            st.markdown("#### 📷 Chụp ảnh khuôn mặt")
            cam_photo = st.camera_input("Chụp ảnh khuôn mặt", key="worker_reg_cam")
            if cam_photo is not None:
                st.session_state["_worker_reg_photo"] = base64.b64encode(
                    cam_photo.getvalue()
                ).decode("utf-8")
                st.success("✅ Đã chụp ảnh thành công!")

        with c_form:
            st.markdown("#### 📋 Thông tin hồ sơ")
            with st.form("reg_worker_form"):
                w_code   = st.text_input("Mã công nhân *", placeholder="VD: CN002")
                w_name   = st.text_input("Họ và tên *", placeholder="Trần Văn B")
                d1, d2   = st.columns(2)
                with d1:
                    w_dob = st.date_input("Ngày sinh", value=None,
                                          min_value=date(1950, 1, 1),
                                          max_value=date.today(), format="DD/MM/YYYY")
                with d2:
                    w_gender = st.selectbox("Giới tính", ["", "Nam", "Nữ", "Khác"])
                w_phone  = st.text_input("Số điện thoại", placeholder="0901234567")
                w_hire   = st.date_input("Ngày vào làm", value=date.today(),
                                         format="DD/MM/YYYY")
                w_st     = st.selectbox("Trạng thái", WORKER_STATUS_OPTIONS, index=0)

                if st.form_submit_button("🚀 ĐĂNG KÝ CÔNG NHÂN", type="primary",
                                         use_container_width=True):
                    errors = []
                    if not w_code.strip() or not w_name.strip():
                        errors.append("Mã công nhân và Họ tên không được để trống.")
                    if not st.session_state.get("_worker_reg_photo"):
                        errors.append("Bắt buộc phải chụp ảnh khuôn mặt công nhân.")
                    if w_phone and not validate_phone(w_phone):
                        errors.append("Số điện thoại không đúng định dạng.")
                    if errors:
                        for e in errors:
                            st.error(f"❌ {e}")
                    else:
                        payload = {
                            "worker_code": w_code.strip().upper(),
                            "full_name": w_name.strip(),
                            "date_of_birth": str(w_dob) if w_dob else None,
                            "gender": w_gender if w_gender else None,
                            "phone": w_phone.strip() if w_phone else None,
                            "department": None,
                            "work_area": None,
                            "position": None,
                            "hire_date": str(w_hire) if w_hire else None,
                            "status": WORKER_STATUS_TO_CODE.get(w_st, "ACTIVE"),
                            "face_image_base64": (
                                f"data:image/jpeg;base64,"
                                f"{st.session_state['_worker_reg_photo']}"
                            ),
                        }
                        ok, _, msg = register_worker(payload, token)
                        if ok:
                            st.success(f"✅ Đăng ký công nhân '{w_code.strip().upper()}' thành công!")
                            st.session_state["_worker_reg_photo"] = None
                            st.rerun()
                        else:
                            st.error(f"❌ {msg}")

    # ── Danh sách ──
    with tab_list:
        w_ok, w_data, w_msg = get_workers_list(token, limit=200)
        if not w_ok or not w_data:
            st.error(f"Lỗi tải danh sách: {w_msg}")
            return

        workers = w_data.get("data", [])
        st.info(f"Tổng số công nhân: **{len(workers)}**")

        if is_admin:
            COL_W = [0.8, 1.2, 2.0, 1.5, 1.5, 1.2, 1.2, 1.2]
            hd_names = ["Ảnh", "Mã CN", "Họ tên", "Bộ phận", "Khu vực", "Điện thoại", "Trạng thái", "Thao tác"]
        else:
            # HR: Bỏ Bộ phận, Khu vực
            COL_W = [0.8, 1.5, 2.5, 1.5, 1.5, 1.2]
            hd_names = ["Ảnh", "Mã CN", "Họ tên", "Điện thoại", "Trạng thái", "Thao tác"]

        hd = st.columns(COL_W)
        for c, h in zip(hd, hd_names):
            c.markdown(
                f"<span style='font-size:11px;font-weight:700;color:#64748b;'>{h}</span>",
                unsafe_allow_html=True,
            )
        st.markdown("<hr style='margin:3px 0 6px;border-color:#1e293b;'>",
                    unsafe_allow_html=True)

        for w in workers:
            wid  = w["id"]
            row  = st.columns(COL_W)

            with row[0]:
                face_img = w.get("face_image")
                img_path = PROJECT_ROOT / face_img if face_img else None
                rendered = False
                if img_path and img_path.exists():
                    try:
                        st.image(str(img_path), width=44)
                        rendered = True
                    except Exception:
                        rendered = False
                if not rendered:
                    st.markdown("👤")

            if is_admin:
                row[1].markdown(f"`{w.get('worker_code')}`")
                row[2].markdown(f"**{w.get('full_name')}**")
                row[3].markdown(w.get("department") or "—")
                row[4].markdown(w.get("work_area") or "—")
                row[5].markdown(w.get("phone") or "—")
                row[6].markdown(status_badge_html(w.get("status")), unsafe_allow_html=True)
                act_col = row[7]
            else:
                row[1].markdown(f"`{w.get('worker_code')}`")
                row[2].markdown(f"**{w.get('full_name')}**")
                row[3].markdown(w.get("phone") or "—")
                row[4].markdown(status_badge_html(w.get("status")), unsafe_allow_html=True)
                act_col = row[5]

            with act_col:
                b_edit, b_del = st.columns(2)
                with b_edit:
                    if st.button("✏️", key=f"edit_w_{wid}", help="Sửa hồ sơ"):
                        st.session_state[f"exp_w_{wid}"] = not st.session_state.get(
                            f"exp_w_{wid}", False
                        )
                        st.rerun()
                with b_del:
                    if is_admin:
                        if st.button("🗑️", key=f"del_w_{wid}", help="Xóa (Admin only)"):
                            st.session_state[f"del_w_confirm_{wid}"] = True
                            st.rerun()
                    else:
                        st.caption("—")

            if st.session_state.get(f"del_w_confirm_{wid}"):
                st.warning(
                    f"Xóa công nhân **{w.get('worker_code')} - {w.get('full_name')}**?"
                )
                c1, c2 = st.columns(2)
                with c1:
                    if st.button("✅ Đồng ý xóa", key=f"yes_del_w_{wid}", type="primary"):
                        delete_worker(wid, token)
                        st.session_state.pop(f"del_w_confirm_{wid}", None)
                        st.rerun()
                with c2:
                    if st.button("❌ Hủy", key=f"no_del_w_{wid}"):
                        st.session_state.pop(f"del_w_confirm_{wid}", None)
                        st.rerun()

            if st.session_state.get(f"exp_w_{wid}"):
                with st.expander(
                    f"Chỉnh sửa: {w.get('worker_code')} - {w.get('full_name')}",
                    expanded=True,
                ):
                    with st.form(f"edit_worker_form_{wid}"):
                        cur_status_text = WORKER_CODE_TO_TEXT.get(w.get("status", "ACTIVE"), "Đang làm việc")
                        st_idx = WORKER_STATUS_OPTIONS.index(cur_status_text) if cur_status_text in WORKER_STATUS_OPTIONS else 0

                        if is_admin:
                            e1, e2 = st.columns(2)
                            with e1:
                                e_name  = st.text_input("Họ và tên *", value=w.get("full_name"))
                                e_phone = st.text_input("Điện thoại", value=w.get("phone") or "")
                                e_dept  = st.text_input("Bộ phận", value=w.get("department") or "")
                            with e2:
                                e_area  = st.text_input("Khu vực", value=w.get("work_area") or "")
                                e_pos   = st.text_input("Chức danh", value=w.get("position") or "")
                                e_st    = st.selectbox("Trạng thái", WORKER_STATUS_OPTIONS, index=st_idx)
                        else:
                            # HR: Xóa hoàn toàn Bộ phận, Khu vực, Chức danh
                            e1, e2 = st.columns(2)
                            with e1:
                                e_name  = st.text_input("Họ và tên *", value=w.get("full_name"))
                                e_phone = st.text_input("Điện thoại", value=w.get("phone") or "")
                            with e2:
                                e_st    = st.selectbox("Trạng thái", WORKER_STATUS_OPTIONS, index=st_idx)
                                e_dept  = None
                                e_area  = None
                                e_pos   = None

                        st.markdown("**Cập nhật ảnh khuôn mặt mới (tùy chọn)**")
                        new_photo = st.camera_input("Chụp ảnh khuôn mặt mới",
                                                    key=f"cam_upd_{wid}")

                        if st.form_submit_button("Lưu thay đổi", type="primary"):
                            upd = {
                                "full_name":  e_name.strip(),
                                "phone":      e_phone.strip() if e_phone else None,
                                "status":     WORKER_STATUS_TO_CODE.get(e_st, "ACTIVE"),
                            }
                            if is_admin:
                                upd["department"] = e_dept.strip() if e_dept else None
                                upd["work_area"]  = e_area.strip() if e_area else None
                                upd["position"]   = e_pos.strip() if e_pos else None

                            if new_photo is not None:
                                upd["face_image_base64"] = (
                                    "data:image/jpeg;base64,"
                                    + base64.b64encode(new_photo.getvalue()).decode("utf-8")
                                )
                            ok, _, msg = update_worker(wid, upd, token)
                            if ok:
                                st.success("Cập nhật thành công!")
                                st.session_state.pop(f"exp_w_{wid}", None)
                                st.rerun()
                            else:
                                st.error(msg)

            st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>",
                        unsafe_allow_html=True)


# ══════════════════════════════════════════════
# RENDER: GATE PASS (dùng chung ADMIN & HR)
# ══════════════════════════════════════════════

def render_gate_pass_management(token: str, current_user: dict) -> None:
    is_admin = bool(current_user and current_user.get("role") == "ADMIN")
    if is_admin:
        st.subheader("🚪 Theo dõi Yêu cầu Ra ngoài (Gate Pass — Chỉ xem)")
    else:
        st.subheader("🚪 Quản lý & Duyệt Yêu cầu Ra ngoài (Gate Pass)")

    # Form tạo yêu cầu mới: Chỉ hiển thị cho HR
    if not is_admin:
        with st.expander("➕ Tạo Yêu cầu Ra ngoài Mới", expanded=False):
            with st.form("create_gp_form"):
                g1, g2 = st.columns(2)
                with g1:
                    gp_code   = st.text_input("Mã công nhân *", placeholder="VD: CN001")
                    gp_reason = st.selectbox(
                        "Lý do ra ngoài *",
                        ["Tai nạn", "Khác"],
                        index=0,
                        help="Chọn 'Tai nạn' hoặc 'Khác' (công tác, việc cá nhân...)"
                    )
                with g2:
                    gp_notes  = st.text_area(
                        "Ghi chú chi tiết lý do *",
                        placeholder="Ghi chi tiết lý do ra ngoài (nội dung cụ thể khi chọn 'Khác' hoặc tình trạng khi chọn 'Tai nạn')...",
                        height=90
                    )

                if st.form_submit_button("🚀 Gửi Yêu cầu Ra ngoài", type="primary"):
                    if not gp_code.strip():
                        st.error("Vui lòng nhập Mã công nhân.")
                    elif gp_reason == "Khác" and not gp_notes.strip():
                        st.error("Vui lòng ghi chi tiết lý do ra ngoài vào ô Ghi chú khi chọn 'Khác'.")
                    else:
                        now_dt = datetime.now()
                        payload = {
                            "worker_code": gp_code.strip().upper(),
                            "reason": gp_reason.strip(),
                            "notes":  gp_notes.strip() if gp_notes else None,
                            "expected_out_time": now_dt.isoformat(),
                            "expected_in_time": (now_dt + timedelta(hours=2)).isoformat(),
                        }
                        ok, _, msg = create_gate_pass(payload, token)
                        if ok:
                            st.success("Tạo yêu cầu ra ngoài thành công!")
                            st.rerun()
                        else:
                            st.error(msg)

    flt1, flt2, flt3 = st.columns([1.5, 1.5, 1])
    with flt1:
        st_filter   = st.selectbox("Lọc trạng thái",
                                   ["TẤT CẢ", "PENDING", "APPROVED", "OUTSIDE",
                                    "RETURNED", "OVERDUE", "REJECTED"])
    with flt2:
        date_filter = st.date_input("Lọc ngày", value=date.today(), format="DD/MM/YYYY")
    with flt3:
        st.write(""); st.write("")
        if st.button("🔄 Làm mới", key="btn_refresh_gp"):
            st.rerun()

    status_val = None if st_filter == "TẤT CẢ" else st_filter
    ok, res, msg = get_gate_passes(token, status_filter=status_val,
                                   date_str=str(date_filter))
    if not ok or not res:
        st.error(f"Lỗi: {msg}")
        return

    reqs = res.get("data", [])
    st.info(f"Tổng số yêu cầu: **{len(reqs)}**")

    COL_W = [1.2, 1.8, 1.5, 1.4, 2.2]
    hd    = st.columns(COL_W)
    col_action_name = "Thao tác" if not is_admin else "Trạng thái xử lý"
    for c, h in zip(hd, ["Mã CN", "Họ tên",
                           "Trạng thái", "Người duyệt", col_action_name]):
        c.markdown(
            f"<span style='font-size:11px;font-weight:700;color:#64748b;'>{h}</span>",
            unsafe_allow_html=True,
        )
    st.markdown("<hr style='margin:3px 0 6px;border-color:#1e293b;'>",
                unsafe_allow_html=True)

    for r in reqs:
        rid  = r["id"]
        row  = st.columns(COL_W)
        row[0].markdown(f"`{r.get('worker_code')}`")
        row[1].markdown(
            f"**{r.get('worker_name')}**\n\n"
            f"<small>{r.get('department') or ''}</small>",
            unsafe_allow_html=True,
        )
        row[2].markdown(gate_pass_badge_html(r.get("status")), unsafe_allow_html=True)
        row[3].markdown(r.get("approver_name") or "—")

        with row[4]:
            sc = r.get("status")
            if is_admin:
                st.caption("👁️ Chỉ xem (HR duyệt)")
            else:
                if sc == "PENDING":
                    b_app, b_rej = st.columns(2)
                    with b_app:
                        if st.button("✅ Duyệt", key=f"app_{rid}", type="primary"):
                            approve_gate_pass(rid, "APPROVED", "HR duyệt đồng ý", token)
                            st.rerun()
                    with b_rej:
                        if st.button("❌ Từ chối", key=f"rej_{rid}"):
                            approve_gate_pass(rid, "REJECTED", "Không đủ điều kiện", token)
                            st.rerun()
                elif sc == "APPROVED":
                    if st.button("🚶 Đã ra ngoài", key=f"out_{rid}"):
                        mark_gate_pass_outside(rid, "Xác nhận công nhân rời cổng", token)
                        st.rerun()
                elif sc in ("OUTSIDE", "OVERDUE"):
                    if st.button("🏠 Đã quay lại", key=f"ret_{rid}", type="primary"):
                        mark_gate_pass_returned(rid, "Xác nhận đã về trạm", token)
                        st.rerun()
                else:
                    st.caption(f"Hoàn tất ({sc})")

        actual = ""
        if r.get("actual_out_time"):
            actual = (
                f"| Thực tế: ra {fmt_datetime(r.get('actual_out_time'))} "
                f"— về {fmt_datetime(r.get('actual_in_time'))}"
            )
        notes_str = f" | Ghi chú/Chi tiết: <strong>{r.get('notes')}</strong>" if r.get('notes') else ""
        st.markdown(
            f"<div style='font-size:12px;color:#94a3b8;margin-bottom:4px;'>"
            f"Lý do: <span style='color:#e2e8f0;font-weight:600;'>{r.get('reason')}</span>{notes_str} {actual}</div>",
            unsafe_allow_html=True,
        )
        st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>",
                    unsafe_allow_html=True)


# ══════════════════════════════════════════════
# RENDER: ATTENDANCE HISTORY (dùng chung)
# ══════════════════════════════════════════════

def render_attendance_history_view(token: str) -> None:
    st.subheader("🕐 Lịch sử Chấm công & Báo cáo")

    f1, f2, f3, f4, f5 = st.columns([1.2, 1.2, 1.4, 1.4, 0.8])
    with f1:
        from_d = st.date_input("Từ ngày",
                               value=date.today() - timedelta(days=6),
                               format="DD/MM/YYYY", key="h_from")
    with f2:
        to_d   = st.date_input("Đến ngày", value=date.today(),
                               format="DD/MM/YYYY", key="h_to")
    with f3:
        f_code = st.text_input("Mã công nhân", placeholder="Lọc theo mã...",
                               key="h_code")
    with f4:
        f_dept = st.text_input("Bộ phận", placeholder="Lọc theo bộ phận...",
                               key="h_dept")
    with f5:
        st.write(""); st.write("")
        st.button("🔍 Lọc", key="h_search")

    ok, res, msg = get_attendance_history(
        token=token,
        from_date=str(from_d),
        to_date=str(to_d),
        worker_code=f_code.strip().upper() if f_code.strip() else None,
        department=f_dept.strip() if f_dept.strip() else None,
    )
    if not ok or not res:
        st.error(f"Lỗi: {msg}")
        return

    records = res.get("data", [])
    st.info(
        f"**{len(records)}** bản ghi từ "
        f"{from_d.strftime('%d/%m/%Y')} đến {to_d.strftime('%d/%m/%Y')}"
    )

    if records:
        _render_attendance_table(records)
        st.divider()
        buf    = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Mã CN", "Họ tên", "Bộ phận", "Ngày làm",
                          "Vào ca", "Ra ca", "Trạng thái", "PPE"])
        for r in records:
            checks = r.get("checks", [])
            ppe    = checks[-1].get("result", "—") if checks else "—"
            writer.writerow([
                r.get("worker_code"),    r.get("worker_name"),
                r.get("department") or "—", r.get("work_date"),
                fmt_datetime(r.get("check_in")),
                fmt_datetime(r.get("check_out")),
                r.get("status"), ppe,
            ])
        st.download_button(
            label="📥 Tải báo cáo CSV",
            data=buf.getvalue().encode("utf-8-sig"),
            file_name=f"cham_cong_{from_d}_{to_d}.csv",
            mime="text/csv",
            type="primary",
        )
    else:
        st.info("Không có dữ liệu trong khoảng thời gian này.")


# ══════════════════════════════════════════════
# RENDER: ACCOUNT MANAGEMENT (chỉ ADMIN)
# ══════════════════════════════════════════════

def render_account_management(token: str, current_admin: dict) -> None:
    st.subheader("🔑 Quản lý Tài khoản & Phân quyền HR")

    with st.expander("➕ Tạo Tài khoản HR / Admin mới", expanded=False):
        with st.form("create_acc_form"):
            c1, c2 = st.columns(2)
            with c1:
                u_name  = st.text_input("Tên đăng nhập *", placeholder="VD: hr_le_hoa")
                u_pass  = st.text_input("Mật khẩu *", type="password",
                                        placeholder="Tối thiểu 6 ký tự")
                u_full  = st.text_input("Họ và tên *", placeholder="Lê Thị Hoa")
            with c2:
                u_role  = st.selectbox("Vai trò", ["HR"], index=0)
                u_dept  = st.text_input("Phạm vi phòng ban", value="ALL")
                u_email = st.text_input("Email", placeholder="hoa@safeworker.vn")
                u_phone = st.text_input("Số điện thoại", placeholder="0901234567")

            if st.form_submit_button("🚀 Tạo tài khoản", type="primary",
                                     use_container_width=True):
                if not u_name.strip() or not u_pass.strip() or not u_full.strip():
                    st.error("❌ Vui lòng điền đủ Tên đăng nhập, Mật khẩu và Họ tên.")
                elif len(u_pass.strip()) < 6:
                    st.error("❌ Mật khẩu phải tối thiểu 6 ký tự.")
                else:
                    payload = {
                        "username":         u_name.strip(),
                        "password":         u_pass.strip(),
                        "full_name":        u_full.strip(),
                        "role":             u_role,
                        "status":           "ACTIVE",
                        "department_scope": u_dept.strip() or "ALL",
                        "email":            u_email.strip() if u_email else None,
                        "phone":            u_phone.strip() if u_phone else None,
                    }
                    ok, _, msg = create_account(payload, token)
                    if ok:
                        st.success(f"✅ Đã tạo tài khoản '{u_name.strip()}' thành công!")
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

    acc_ok, acc_data, acc_msg = get_accounts_list(token)
    if not acc_ok:
        st.error(f"Lỗi: {acc_msg}")
        return

    users = acc_data.get("data", [])
    st.info(f"Tổng số tài khoản: **{len(users)}**")

    COL_W = [1.2, 1.8, 1.0, 1.2, 1.5, 1.2, 1.5]
    hd    = st.columns(COL_W)
    for c, h in zip(hd, ["Tên đăng nhập", "Họ tên", "Vai trò",
                           "Trạng thái", "Phạm vi", "Điện thoại", "Thao tác"]):
        c.markdown(
            f"<span style='font-size:11px;font-weight:700;color:#64748b;'>{h}</span>",
            unsafe_allow_html=True,
        )
    st.markdown("<hr style='margin:3px 0 6px;border-color:#1e293b;'>",
                unsafe_allow_html=True)

    for u in users:
        uid = u["id"]
        row = st.columns(COL_W)
        row[0].markdown(f"**@{u.get('username')}**")
        row[1].markdown(u.get("full_name"))
        role_badge = (
            '<span class="badge-admin">ADMIN</span>'
            if u.get("role") == "ADMIN"
            else '<span class="badge-hr">HR</span>'
        )
        row[2].markdown(role_badge, unsafe_allow_html=True)
        row[3].markdown(status_badge_html(u.get("status", "ACTIVE")), unsafe_allow_html=True)
        row[4].markdown(f"`{u.get('department_scope') or 'ALL'}`")
        row[5].markdown(u.get("phone") or "—")

        with row[6]:
            b1, b2 = st.columns(2)
            with b1:
                cur_st    = u.get("status", "ACTIVE")
                target_st = "LOCKED" if cur_st == "ACTIVE" else "ACTIVE"
                icon_st   = "🔒" if cur_st == "ACTIVE" else "🔓"
                if st.button(icon_st, key=f"lock_{uid}"):
                    if uid == current_admin.get("id"):
                        st.error("Không thể tự khóa tài khoản của mình!")
                    else:
                        up_ok, _, up_msg = update_account(uid, {"status": target_st}, token)
                        if up_ok:
                            st.rerun()
                        else:
                            st.error(up_msg)
            with b2:
                if st.button("🗑️", key=f"del_acc_{uid}"):
                    st.session_state[f"del_acc_confirm_{uid}"] = True
                    st.rerun()

        if st.session_state.get(f"del_acc_confirm_{uid}"):
            st.warning(f"Xác nhận xóa tài khoản **@{u.get('username')}**?")
            dc1, dc2 = st.columns(2)
            with dc1:
                if st.button("✅ Đồng ý xóa", key=f"yes_del_acc_{uid}", type="primary"):
                    del_ok, _, del_msg = delete_account(uid, token)
                    if del_ok:
                        st.success("Đã xóa tài khoản.")
                        st.session_state.pop(f"del_acc_confirm_{uid}", None)
                        st.rerun()
                    else:
                        st.error(del_msg)
            with dc2:
                if st.button("❌ Hủy", key=f"no_del_acc_{uid}"):
                    st.session_state.pop(f"del_acc_confirm_{uid}", None)
                    st.rerun()

        st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>",
                    unsafe_allow_html=True)


# ══════════════════════════════════════════════
# RENDER: DEPARTMENTS & WORK AREAS (chỉ ADMIN)
# ══════════════════════════════════════════════

def render_departments_and_areas(token: str) -> None:
    st.subheader("🏢 Quản lý Phòng ban & Khu vực Làm việc")
    tab_dept, tab_area = st.tabs(["🏛️ Phòng ban", "📍 Khu vực Làm việc"])

    with tab_dept:
        with st.expander("➕ Thêm Phòng ban", expanded=False):
            with st.form("create_dept_form"):
                d1, d2 = st.columns(2)
                with d1:
                    d_code = st.text_input("Mã phòng ban *", placeholder="VD: XD")
                    d_name = st.text_input("Tên phòng ban *", placeholder="Khối Thi công XD")
                with d2:
                    d_mgr  = st.text_input("Trưởng phòng")
                    d_desc = st.text_input("Mô tả")
                if st.form_submit_button("Thêm phòng ban", type="primary"):
                    if not d_code.strip() or not d_name.strip():
                        st.error("Vui lòng nhập Mã và Tên phòng ban.")
                    else:
                        ok, _, msg = create_department({
                            "code":         d_code.strip().upper(),
                            "name":         d_name.strip(),
                            "manager_name": d_mgr.strip() if d_mgr else None,
                            "description":  d_desc.strip() if d_desc else None,
                        }, token)
                        if ok:
                            st.success("Đã thêm phòng ban!")
                            st.rerun()
                        else:
                            st.error(msg)

        d_ok, d_data, _ = get_departments_list(token)
        if d_ok and d_data:
            for d in d_data.get("data", []):
                col = st.columns([1.5, 2.5, 2, 2, 1])
                col[0].markdown(f"**{d.get('code')}**")
                col[1].markdown(d.get("name"))
                col[2].markdown(f"👤 {d.get('manager_name') or '—'}")
                col[3].markdown(d.get("description") or "—")
                with col[4]:
                    if st.button("🗑️", key=f"del_dept_{d['id']}"):
                        delete_department(d["id"], token)
                        st.rerun()
                st.markdown("<hr style='margin:2px 0;border-color:#1e293b;'>",
                            unsafe_allow_html=True)

    with tab_area:
        with st.expander("➕ Thêm Khu vực", expanded=False):
            with st.form("create_area_form"):
                a1, a2 = st.columns(2)
                with a1:
                    a_code = st.text_input("Mã khu vực *", placeholder="VD: KV-D")
                    a_name = st.text_input("Tên khu vực *", placeholder="Tầng cao tháp A")
                with a2:
                    a_risk = st.selectbox("Mức rủi ro", ["LOW", "MEDIUM", "HIGH"], index=1)
                    a_desc = st.text_input("Mô tả an toàn PPE")
                if st.form_submit_button("Thêm khu vực", type="primary"):
                    if not a_code.strip() or not a_name.strip():
                        st.error("Vui lòng nhập Mã và Tên khu vực.")
                    else:
                        ok, _, msg = create_work_area({
                            "code":        a_code.strip().upper(),
                            "name":        a_name.strip(),
                            "risk_level":  a_risk,
                            "description": a_desc.strip() if a_desc else None,
                        }, token)
                        if ok:
                            st.success("Đã thêm khu vực!")
                            st.rerun()
                        else:
                            st.error(msg)

        a_ok, a_data, _ = get_work_areas_list(token)
        if a_ok and a_data:
            r_map = {"HIGH": "🔴 Cao", "MEDIUM": "🟡 Trung bình", "LOW": "🟢 Thấp"}
            for a in a_data.get("data", []):
                col = st.columns([1.5, 2.5, 1.5, 2.5, 1])
                col[0].markdown(f"**{a.get('code')}**")
                col[1].markdown(a.get("name"))
                col[2].markdown(r_map.get(a.get("risk_level"), a.get("risk_level")))
                col[3].markdown(a.get("description") or "—")
                with col[4]:
                    if st.button("🗑️", key=f"del_area_{a['id']}"):
                        delete_work_area(a["id"], token)
                        st.rerun()
                st.markdown("<hr style='margin:2px 0;border-color:#1e293b;'>",
                            unsafe_allow_html=True)


# ══════════════════════════════════════════════
# RENDER: SYSTEM SETTINGS (chỉ ADMIN)
# ══════════════════════════════════════════════

def render_system_settings_view(token: str) -> None:
    st.subheader("⚙️ Cấu hình Hệ thống")

    ok, res, msg = get_system_settings(token)
    if not ok or not res:
        st.error(f"Lỗi: {msg}")
        return

    s_map = {s["key"]: s["value"] for s in res.get("data", [])}

    with st.form("settings_form"):
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("#### ⏰ Ca làm việc & Nghỉ trưa")
            work_start  = st.text_input("Giờ bắt đầu làm (HH:MM)",
                                        value=s_map.get("work_start_time", "08:00"))
            work_end    = st.text_input("Giờ kết thúc ca (HH:MM)",
                                        value=s_map.get("work_end_time", "17:00"))
            lunch_start = st.text_input("Giờ bắt đầu nghỉ trưa",
                                        value=s_map.get("lunch_break_start", "12:00"))
            lunch_end   = st.text_input("Giờ kết thúc nghỉ trưa",
                                        value=s_map.get("lunch_break_end", "13:00"))
        with c2:
            st.markdown("#### 🛡️ Dung sai chấm công")
            grace    = st.text_input("Thời gian trễ được phép (phút)",
                                     value=s_map.get("late_grace_period_mins", "15"))

        if st.form_submit_button("💾 Lưu Cấu hình", type="primary",
                                 use_container_width=True):
            payload = {
                "work_start_time":          work_start.strip(),
                "work_end_time":            work_end.strip(),
                "lunch_break_start":        lunch_start.strip(),
                "lunch_break_end":          lunch_end.strip(),
                "late_grace_period_mins":   grace.strip(),
            }
            up_ok, _, up_msg = update_system_settings(payload, token)
            if up_ok:
                st.success("✅ Đã cập nhật cấu hình hệ thống!")
                st.rerun()
            else:
                st.error(f"❌ {up_msg}")


# ══════════════════════════════════════════════
# RENDER: AUDIT LOGS (chỉ ADMIN)
# ══════════════════════════════════════════════

def render_audit_logs_view(token: str) -> None:
    st.subheader("📜 Nhật ký Hoạt động & Bảo mật")

    flt_action = st.text_input(
        "🔍 Lọc theo hành động (VD: LOGIN, REGISTER_WORKER, APPROVE_GATE_PASS)",
        key="audit_flt",
    )
    ok, res, msg = get_audit_logs(
        token,
        action=flt_action.strip() if flt_action.strip() else None,
        limit=200,
    )
    if not ok or not res:
        st.error(f"Lỗi: {msg}")
        return

    logs = res.get("data", [])
    st.info(f"Tổng số bản ghi: **{len(logs)}**")

    COL_W = [1.6, 1.2, 1.0, 1.8, 1.2, 3.2]
    hd    = st.columns(COL_W)
    for c, h in zip(hd, ["Thời gian", "Người dùng", "Vai trò",
                           "Hành động", "Đối tượng", "Chi tiết"]):
        c.markdown(
            f"<span style='font-size:11px;font-weight:700;color:#64748b;'>{h}</span>",
            unsafe_allow_html=True,
        )
    st.markdown("<hr style='margin:3px 0 6px;border-color:#1e293b;'>",
                unsafe_allow_html=True)

    for lrow in logs:
        row = st.columns(COL_W)
        row[0].markdown(fmt_datetime(lrow.get("created_at")))
        row[1].markdown(f"**@{lrow.get('username')}**")
        row[2].markdown(f"`{lrow.get('role')}`")
        row[3].markdown(f"**{lrow.get('action')}**")
        row[4].markdown(f"{lrow.get('target_type') or '—'}: {lrow.get('target_id') or ''}")
        row[5].markdown(lrow.get("details") or "—")
        st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>",
                    unsafe_allow_html=True)


# ══════════════════════════════════════════════
# RENDER: USER PROFILE (dùng chung)
# ══════════════════════════════════════════════

def render_user_profile(user: dict, token: str) -> None:
    st.subheader("👤 Thông tin Tài khoản Cá nhân")
    c1, c2 = st.columns(2)
    with c1:
        st.text_input("Tên đăng nhập",   value=user.get("username"),         disabled=True)
        st.text_input("Họ và tên",        value=user.get("full_name"),         disabled=True)
    with c2:
        st.text_input("Vai trò",           value=user.get("role"),             disabled=True)
        st.text_input("Phạm vi quản lý",   value=user.get("department_scope") or "ALL",
                      disabled=True)

    st.divider()
    st.markdown("#### 🔐 Đổi Mật khẩu")
    with st.form("pw_change_form"):
        old_p = st.text_input("Mật khẩu hiện tại", type="password")
        new_p = st.text_input("Mật khẩu mới (tối thiểu 6 ký tự)", type="password")
        cnf_p = st.text_input("Xác nhận mật khẩu mới", type="password")
        if st.form_submit_button("Lưu mật khẩu mới", type="primary"):
            if not old_p or not new_p or not cnf_p:
                st.error("Vui lòng nhập đầy đủ các trường.")
            elif len(new_p) < 6:
                st.error("Mật khẩu mới phải có tối thiểu 6 ký tự.")
            elif new_p != cnf_p:
                st.error("Mật khẩu xác nhận không khớp.")
            else:
                ok, msg = change_admin_password(token, old_p, new_p, cnf_p)
                if ok:
                    st.success("Đổi mật khẩu thành công! Vui lòng đăng nhập lại.")
                    do_logout()
                else:
                    st.error(msg)
