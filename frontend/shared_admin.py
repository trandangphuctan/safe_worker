"""
Shared UI & Enterprise Components cho Safe Worker v2.0 (ADMIN & HR Portals).
Thiết kế theo chuẩn Modern Enterprise Dashboard: sạch sẽ, tách bạch vai trò HR và ADMIN,
không giả lập dữ liệu sinh trắc học hoặc AI.
"""

import base64
import csv
import io
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ── Path setup ────────────────────────────────
CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent
FRONTEND_DIR = CURRENT_DIR
_ASSETS_DIR = CURRENT_DIR / "assets"
_FAVICON_PATH = _ASSETS_DIR / "favicon.png"
_AVATAR_PATH = _ASSETS_DIR / "avatar_small.png"

for _p in [str(PROJECT_ROOT), str(FRONTEND_DIR)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from frontend.api_client import (
    approve_gate_pass,
    cancel_face_registration,
    cancel_gate_pass,
    change_admin_password,
    check_backend_health,
    check_worker_code_exists,
    create_account,
    create_department,
    create_gate_pass,
    create_work_area,
    delete_account,
    delete_department,
    delete_work_area,
    download_attendance_report,
    get_accounts_list,
    get_admin_dashboard_metrics,
    get_attendance_history,
    get_attendance_reports,
    get_audit_logs,
    get_departments_list,
    get_face_logs,
    get_gate_passes,
    get_hr_dashboard_metrics,
    get_late_workers,
    get_ppe_logs,
    get_ppe_model_info,
    get_system_settings,
    get_today_attendance,
    get_unmarked_workers,
    get_work_areas_list,
    get_worker_detail,
    get_workers_list,
    get_workers_summary,
    login_admin,
    logout_session,
    mark_gate_pass_outside,
    mark_gate_pass_returned,
    prepare_face_registration,
    register_worker,
    update_account,
    update_department,
    update_system_settings,
    update_work_area,
    update_worker,
)


# ══════════════════════════════════════════════
# CONSTANTS & HELPERS
# ══════════════════════════════════════════════

WORKER_STATUS_LABELS = {
    "ACTIVE": "Đang làm việc",
    "INACTIVE": "Ngừng hoạt động",
    "SUSPENDED": "Tạm đình chỉ",
}

FACE_STATUS_LABELS = {
    "NOT_REGISTERED": "Chưa đăng ký",
    "REGISTERING": "Đã thu thập (chờ ArcFace)",
    "REGISTERED": "Đã đăng ký",
    "REGISTRATION_FAILED": "Thu thập lỗi",
}


def _b64_file(path: Path) -> str:
    if path.exists():
        try:
            return base64.b64encode(path.read_bytes()).decode()
        except Exception:
            pass
    return ""


def fmt_date(val: Any) -> str:
    if not val:
        return "—"
    try:
        return datetime.strptime(str(val)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        return str(val)


def fmt_datetime(val: Any) -> str:
    if not val:
        return "—"
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(val)[:16]


def fmt_duration(minutes: Optional[int]) -> str:
    if minutes is None or minutes < 0:
        return "—"
    hrs, mins = divmod(int(minutes), 60)
    return f"{hrs}h {mins:02d}m"


def validate_phone(phone: str) -> bool:
    clean = phone.strip().replace(" ", "").replace("-", "")
    return bool(re.match(r"^(0|\+84)\d{9,10}$", clean))


def status_badge_html(status_val: str) -> str:
    cfg = {
        "ACTIVE": ("badge-ok", "Đang làm việc"),
        "LOCKED": ("badge-danger", "Đã khóa"),
        "INACTIVE": ("badge-muted", "Ngừng hoạt động"),
        "SUSPENDED": ("badge-danger", "Tạm đình chỉ"),
    }.get(status_val or "", ("badge-muted", str(status_val or "—")))
    return f'<span class="sw-badge {cfg[0]}">{cfg[1]}</span>'


def face_status_badge_html(face_status: Optional[str]) -> str:
    st_val = (face_status or "NOT_REGISTERED").upper()
    cfg = {
        "REGISTERED": ("badge-ok", "Đã đăng ký"),
        "REGISTERING": ("badge-info", "Chờ Phase 2"),
        "NOT_REGISTERED": ("badge-warn", "Chưa đăng ký"),
        "REGISTRATION_FAILED": ("badge-danger", "Thu thập lỗi"),
    }.get(st_val, ("badge-muted", st_val))
    return f'<span class="sw-badge {cfg[0]}">{cfg[1]}</span>'


def ppe_badge_html(result: str) -> str:
    st_val = (result or "UNKNOWN").upper()
    cfg = {
        "PASS": ("badge-ok", "PASS"),
        "COMPLIANT": ("badge-ok", "COMPLIANT"),
        "FAIL": ("badge-danger", "FAIL"),
        "NON_COMPLIANT": ("badge-danger", "NON_COMPLIANT"),
        "UNKNOWN": ("badge-warn", "UNKNOWN"),
    }.get(st_val, ("badge-muted", st_val))
    return f'<span class="sw-badge {cfg[0]}">{cfg[1]}</span>'


def gate_pass_badge_html(status_val: str) -> str:
    cfg = {
        "PENDING": ("badge-warn", "Chờ duyệt"),
        "APPROVED": ("badge-info", "Đã duyệt"),
        "REJECTED": ("badge-danger", "Từ chối"),
        "OUTSIDE": ("badge-info", "Đang ở ngoài"),
        "RETURNED": ("badge-ok", "Đã quay lại"),
        "OVERDUE": ("badge-danger", "Quá hạn"),
        "CANCELLED": ("badge-muted", "Đã hủy"),
    }.get(status_val or "", ("badge-muted", str(status_val or "—")))
    return f'<span class="sw-badge {cfg[0]}">{cfg[1]}</span>'


def _kpi_card(col: Any, value: Any, label: str, tone: str = "default", subtext: str = "") -> None:
    tone_cls = {
        "default": "sw-kpi",
        "ok": "sw-kpi sw-kpi-ok",
        "warn": "sw-kpi sw-kpi-warn",
        "danger": "sw-kpi sw-kpi-danger",
    }.get(tone, "sw-kpi")
    sub_html = f'<div class="sw-kpi-sub">{subtext}</div>' if subtext else ""
    col.markdown(
        f'<div class="{tone_cls}"><div class="sw-kpi-val">{value}</div>'
        f'<div class="sw-kpi-lbl">{label}</div>{sub_html}</div>',
        unsafe_allow_html=True,
    )


def _effective_hr_scope(user: Optional[dict]) -> Optional[str]:
    if not user or user.get("role") != "HR":
        return None
    sc = (user.get("department_scope") or "ALL").strip()
    if not sc or sc.upper() == "ALL":
        return None
    return sc


def _load_dept_and_area_names(token: str) -> Tuple[List[str], List[str]]:
    dept_names: List[str] = []
    area_names: List[str] = []
    ok_d, res_d, _ = get_departments_list(token)
    if ok_d and res_d:
        dept_names = [d["name"] for d in res_d.get("data", []) if d.get("status", "ACTIVE") == "ACTIVE"]
    ok_a, res_a, _ = get_work_areas_list(token)
    if ok_a and res_a:
        area_names = [a["name"] for a in res_a.get("data", []) if a.get("status", "ACTIVE") == "ACTIVE"]
    return dept_names, area_names


# ══════════════════════════════════════════════
# CSS — Modern Enterprise Design System
# ══════════════════════════════════════════════

def inject_css() -> None:
    """Nạp stylesheet enterprise tối giản, đồng nhất cho cả ADMIN và HR."""
    st.markdown(
        """
<style>
    [data-testid="stSidebarNav"] { display: none !important; }

    .portal-header, .portal-header-hr {
        background: #0f172a;
        border: 1px solid #1e293b;
        border-left: 4px solid #0284c7;
        padding: 18px 22px;
        border-radius: 10px;
        color: #f8fafc;
        margin-bottom: 18px;
    }
    .portal-header-hr { border-left-color: #059669; }
    .portal-header h1, .portal-header-hr h1 {
        font-size: 20px; font-weight: 700; margin: 0 0 4px 0; letter-spacing: -0.01em;
    }
    .portal-header p, .portal-header-hr p {
        font-size: 13px; color: #94a3b8; margin: 0;
    }

    .sw-kpi {
        background: #0f172a;
        border: 1px solid #1e293b;
        border-radius: 10px;
        padding: 14px 16px;
        margin-bottom: 8px;
    }
    .sw-kpi-ok     { border-top: 3px solid #10b981; }
    .sw-kpi-warn   { border-top: 3px solid #f59e0b; }
    .sw-kpi-danger { border-top: 3px solid #ef4444; }
    .sw-kpi-val    { font-size: 24px; font-weight: 700; color: #f8fafc; line-height: 1.2; }
    .sw-kpi-lbl    { font-size: 12px; color: #94a3b8; margin-top: 4px; font-weight: 500; }
    .sw-kpi-sub    { font-size: 11px; color: #64748b; margin-top: 2px; }

    .sw-badge {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 6px;
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.01em;
    }
    .badge-ok     { background: rgba(16, 185, 129, 0.14); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.35); }
    .badge-info   { background: rgba(56, 189, 248, 0.14); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.35); }
    .badge-warn   { background: rgba(245, 158, 11, 0.14); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.35); }
    .badge-danger { background: rgba(239, 68, 68, 0.14);  color: #f87171; border: 1px solid rgba(239, 68, 68, 0.35); }
    .badge-muted  { background: rgba(148, 163, 184, 0.12); color: #94a3b8; border: 1px solid rgba(148, 163, 184, 0.25); }

    .sw-section-bar {
        background: #0f172a;
        border: 1px solid #1e293b;
        border-radius: 8px;
        padding: 10px 14px;
        margin-bottom: 12px;
        font-size: 13px;
        color: #cbd5e1;
    }
    .sw-table-head {
        font-size: 11px;
        font-weight: 700;
        color: #64748b;
        text-transform: uppercase;
        letter-spacing: 0.04em;
    }
</style>
""",
        unsafe_allow_html=True,
    )


# ══════════════════════════════════════════════
# LOGOUT & LOGIN
# ══════════════════════════════════════════════

def do_logout() -> None:
    """Ghi nhận đăng xuất backend, xóa session và browser token rồi rerun."""
    tok = st.session_state.get("admin_token") or ""
    if tok:
        try:
            logout_session(tok)
        except Exception:
            pass
    for k in ["admin_user", "admin_token"]:
        st.session_state[k] = None
    st.session_state["_session_restored"] = True
    st.session_state["_logout_triggered"] = True
    components.html(
        """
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
    """,
        height=0,
    )
    st.rerun()


def render_login_page(redirect_role: str = "") -> None:
    """Hiển thị màn hình đăng nhập sạch sẽ cho ADMIN hoặc HR (không lộ mật khẩu mặc định)."""
    _, c2, _ = st.columns([1, 1.6, 1])
    with c2:
        st.markdown("<div style='margin-top:36px'></div>", unsafe_allow_html=True)
        avatar_b64 = _b64_file(_AVATAR_PATH)
        logo_html = (
            f"<img src='data:image/png;base64,{avatar_b64}' "
            f"style='width:68px;height:68px;border-radius:50%;background:#fff;padding:2px;"
            f"border:1px solid #334155;margin-bottom:10px;object-fit:contain;'/>"
            if avatar_b64
            else ""
        )

        if redirect_role == "ADMIN":
            page_label = "Cổng Quản trị Hệ thống (ADMIN)"
        elif redirect_role == "HR":
            page_label = "Cổng Quản lý Nhân sự (HR)"
        else:
            page_label = "Cổng Đăng nhập Hệ thống"

        st.markdown(
            f"""
        <div style='text-align:center;margin-bottom:20px;'>
            {logo_html}
            <h2 style='margin:4px 0;font-size:22px;'>{page_label}</h2>
            <p style='color:#94a3b8;font-size:13px;'>Safe Worker v2.0 • Xác thực tài khoản nội bộ</p>
        </div>
        """,
            unsafe_allow_html=True,
        )

        backend_ok, health_msg = check_backend_health()
        if not backend_ok:
            st.error(health_msg)
            st.info("Khởi chạy backend: `uvicorn backend.app.main:app --reload`")

        with st.form("login_form", clear_on_submit=False):
            username = st.text_input("Tên đăng nhập", placeholder="Nhập tên đăng nhập", autocomplete="username")
            password = st.text_input("Mật khẩu", type="password", placeholder="••••••••", autocomplete="current-password")
            submitted = st.form_submit_button("Đăng nhập", use_container_width=True, type="primary")

            if submitted:
                if not username.strip() or not password.strip():
                    st.error("Vui lòng nhập đầy đủ tên đăng nhập và mật khẩu.")
                else:
                    with st.spinner("Đang xác thực..."):
                        ok, data, msg = login_admin(username.strip(), password.strip())

                    if ok and data:
                        actual_role = data.get("admin", {}).get("role", "")
                        if redirect_role and actual_role != redirect_role:
                            other_page = "hr" if redirect_role == "ADMIN" else "admin"
                            st.warning(
                                f"Tài khoản này thuộc vai trò **{actual_role}**, không phải **{redirect_role}**. "
                                f"Vui lòng chuyển sang trang `/{other_page}`."
                            )
                        else:
                            token = data.get("access_token")
                            st.session_state["admin_token"] = token
                            st.session_state["admin_user"] = data.get("admin")
                            components.html(
                                f"""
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
                            """,
                                height=0,
                            )
                            st.success("Đăng nhập thành công.")
                            st.rerun()
                    else:
                        st.error(msg)


# ══════════════════════════════════════════════
# TABLE HELPERS
# ══════════════════════════════════════════════

def _render_attendance_table(records: list) -> None:
    col_w = [1.0, 1.8, 1.3, 1.2, 1.2, 1.2, 0.9, 1.1, 1.0]
    headers = ["Mã CN", "Họ tên", "Phòng ban", "Ngày", "Vào ca", "Ra ca", "Thời lượng", "Trạng thái", "PPE cuối"]
    hd = st.columns(col_w)
    for c, h in zip(hd, headers):
        c.markdown(f"<span class='sw-table-head'>{h}</span>", unsafe_allow_html=True)
    st.markdown("<hr style='margin:4px 0 6px;border-color:#1e293b;'>", unsafe_allow_html=True)

    status_map = {
        "PRESENT": ("badge-ok", "Đúng giờ"),
        "LATE": ("badge-warn", "Đi trễ"),
        "CHECK_IN_FAILED": ("badge-danger", "Vào ca lỗi"),
        "ABSENT": ("badge-muted", "Vắng"),
    }
    for r in records:
        row = st.columns(col_w)
        row[0].markdown(f"`{r.get('worker_code', '')}`")
        row[1].markdown(f"**{r.get('worker_name', '')}**")
        row[2].markdown(r.get("department") or "—")
        row[3].markdown(fmt_date(r.get("work_date")))
        row[4].markdown(fmt_datetime(r.get("check_in")))
        row[5].markdown(fmt_datetime(r.get("check_out")))
        row[6].markdown(fmt_duration(r.get("work_duration_minutes")))
        st_cls, st_txt = status_map.get(r.get("status", ""), ("badge-muted", r.get("status", "—")))
        row[7].markdown(f"<span class='sw-badge {st_cls}'>{st_txt}</span>", unsafe_allow_html=True)
        checks = r.get("checks", [])
        if checks:
            row[8].markdown(ppe_badge_html(checks[-1].get("result", "UNKNOWN")), unsafe_allow_html=True)
        else:
            row[8].markdown("—")
        st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>", unsafe_allow_html=True)


# ══════════════════════════════════════════════
# ADMIN: DASHBOARD, PPE MONITORING, FACE LOGS, REPORTS
# ══════════════════════════════════════════════

def render_admin_dashboard(token: str) -> None:
    st.subheader("Dashboard Quản trị & Giám sát Hệ thống")

    f1, f2, f3 = st.columns([1.4, 1.4, 1.2])
    with f1:
        from_d = st.date_input("Từ ngày", value=date.today(), format="DD/MM/YYYY", key="adm_dash_from")
    with f2:
        to_d = st.date_input("Đến ngày", value=date.today(), format="DD/MM/YYYY", key="adm_dash_to")
    with f3:
        st.write("")
        st.write("")
        if st.button("Làm mới số liệu", key="adm_dash_refresh", use_container_width=True):
            st.rerun()

    if from_d > to_d:
        st.error("Ngày bắt đầu phải nhỏ hơn hoặc bằng ngày kết thúc.")
        return

    with st.spinner("Đang tải chỉ số hệ thống..."):
        ok, metrics, msg = get_admin_dashboard_metrics(token, from_date=str(from_d), to_date=str(to_d))

    if not ok or not metrics:
        st.error(f"Không thể tải số liệu Dashboard: {msg}")
        return

    # Hàng 1: Nhân sự & Chấm công
    r1 = st.columns(5)
    _kpi_card(r1[0], metrics.get("total_workers", 0), "Công nhân đang hoạt động", "default", f"Tổng hồ sơ: {metrics.get('total_workers_all', 0)}")
    _kpi_card(r1[1], metrics.get("checked_in_count", 0), "Lượt CHECK IN", "ok", f"Tỷ lệ hôm nay: {metrics.get('attendance_rate', 0)}%")
    _kpi_card(r1[2], metrics.get("checked_out_count", 0), "Lượt CHECK OUT", "default")
    _kpi_card(r1[3], metrics.get("on_time_count", 0), "Đúng giờ", "ok")
    _kpi_card(r1[4], metrics.get("late_count", 0), "Đi trễ", "warn", f"Thất bại: {metrics.get('failed_attendance_count', 0)}")

    # Hàng 2: PPE Compliance & Gate Pass
    r2 = st.columns(5)
    _kpi_card(r2[0], f"{metrics.get('ppe_pass_rate', 0)}%", "Tỷ lệ PPE PASS", "ok", f"{metrics.get('ppe_pass_count', 0)} lượt đạt")
    _kpi_card(r2[1], f"{metrics.get('ppe_fail_rate', 0)}%", "Tỷ lệ PPE FAIL", "danger", f"{metrics.get('ppe_fail_count', 0)} lượt vi phạm")
    _kpi_card(r2[2], f"{metrics.get('ppe_unknown_rate', 0)}%", "Tỷ lệ PPE UNKNOWN", "warn", f"{metrics.get('ppe_unknown_count', 0)} lượt chưa rõ")
    _kpi_card(r2[3], metrics.get("outside_workers_count", 0), "Đang ở ngoài (Gate Pass)", "default", f"Chờ duyệt: {metrics.get('pending_gate_pass_count', 0)}")
    _kpi_card(r2[4], metrics.get("overdue_gate_pass_count", 0), "Gate Pass quá hạn", "danger", f"Tài khoản HR: {metrics.get('total_hr_accounts', 0)}")

    st.caption(f"Khoảng dữ liệu: {metrics.get('today')}")
    st.divider()

    c_left, c_right = st.columns([1.4, 1], gap="large")
    with c_left:
        st.markdown("#### Lượt chấm công hôm nay (10 mới nhất)")
        att_ok, att_data, _ = get_today_attendance(token, limit=10)
        if att_ok and att_data and att_data.get("data"):
            _render_attendance_table(att_data.get("data", []))
        else:
            st.info("Chưa có lượt chấm công nào trong ngày hôm nay.")

    with c_right:
        st.markdown("#### Nhật ký thao tác gần đây")
        log_ok, log_data, _ = get_audit_logs(token, limit=8)
        if log_ok and log_data and log_data.get("data"):
            for lrow in log_data.get("data", []):
                st.markdown(
                    f"- **{fmt_datetime(lrow.get('created_at'))}** · "
                    f"`@{lrow.get('username')}` ({lrow.get('role')}) · "
                    f"`{lrow.get('action')}`: {lrow.get('details') or '—'}"
                )
        else:
            st.info("Chưa có nhật ký hoạt động.")


def render_ppe_monitoring_view(token: str) -> None:
    st.subheader("Giám sát Tuân thủ Bảo hộ PPE")
    st.caption("Hiển thị đầy đủ 3 trạng thái: COMPLIANT, NON_COMPLIANT, UNKNOWN. Hệ thống không chuyển UNKNOWN thành PASS.")

    dept_names, area_names = _load_dept_and_area_names(token)
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        from_d = st.date_input("Từ ngày", value=date.today() - timedelta(days=6), format="DD/MM/YYYY", key="ppe_from")
    with c2:
        to_d = st.date_input("Đến ngày", value=date.today(), format="DD/MM/YYYY", key="ppe_to")
    with c3:
        res_flt = st.selectbox("Kết quả tổng", ["ALL", "PASS", "FAIL", "UNKNOWN"], key="ppe_res")
    with c4:
        search_kw = st.text_input("Tìm mã / tên công nhân", placeholder="VD: CN001", key="ppe_kw")

    c5, c6, c7, c8 = st.columns(4)
    with c5:
        h_flt = st.selectbox("Mũ bảo hộ", ["ALL", "COMPLIANT", "NON_COMPLIANT", "UNKNOWN"], key="ppe_h")
    with c6:
        v_flt = st.selectbox("Áo phản quang", ["ALL", "COMPLIANT", "NON_COMPLIANT", "UNKNOWN"], key="ppe_v")
    with c7:
        dept_flt = st.selectbox("Phòng ban", ["ALL"] + dept_names, key="ppe_dept")
    with c8:
        area_flt = st.selectbox("Khu vực làm việc", ["ALL"] + area_names, key="ppe_area")

    page_size = 20
    page = st.number_input("Trang", min_value=1, value=1, step=1, key="ppe_page")
    skip = (int(page) - 1) * page_size

    ok, data, msg = get_ppe_logs(
        token=token,
        from_date=str(from_d),
        to_date=str(to_d),
        result=None if res_flt == "ALL" else res_flt,
        helmet_status=None if h_flt == "ALL" else h_flt,
        vest_status=None if v_flt == "ALL" else v_flt,
        department=None if dept_flt == "ALL" else dept_flt,
        work_area=None if area_flt == "ALL" else area_flt,
        search=search_kw.strip() if search_kw.strip() else None,
        skip=skip,
        limit=page_size,
    )
    if not ok or not data:
        st.error(f"Không thể tải nhật ký PPE: {msg}")
        return

    logs = data.get("data", [])
    total = data.get("total", 0)
    st.info(f"Tìm thấy **{total}** lượt kiểm tra PPE (đang hiển thị trang {page}).")

    if not logs:
        st.info("Không có bản ghi kiểm tra PPE nào khớp bộ lọc.")
        return

    col_w = [1.3, 1.0, 1.6, 1.2, 1.2, 1.1, 1.1, 1.0, 0.9, 1.8]
    hd = st.columns(col_w)
    for col, title in zip(hd, ["Thời gian", "Mã CN", "Họ tên", "Khu vực", "Mũ", "Áo", "Tổng thể", "Tin cậy", "Ảnh", "Lý do / Ghi chú"]):
        col.markdown(f"<span class='sw-table-head'>{title}</span>", unsafe_allow_html=True)
    st.markdown("<hr style='margin:4px 0 6px;border-color:#1e293b;'>", unsafe_allow_html=True)

    for item in logs:
        row = st.columns(col_w)
        row[0].markdown(fmt_datetime(item.get("created_at")))
        row[1].markdown(f"`{item.get('worker_code')}`")
        row[2].markdown(f"**{item.get('worker_name')}**")
        row[3].markdown(item.get("work_area") or "—")
        row[4].markdown(ppe_badge_html(item.get("helmet_status", "UNKNOWN")), unsafe_allow_html=True)
        row[5].markdown(ppe_badge_html(item.get("vest_status", "UNKNOWN")), unsafe_allow_html=True)
        row[6].markdown(ppe_badge_html(item.get("overall_status", "UNKNOWN")), unsafe_allow_html=True)
        conf = item.get("ppe_confidence")
        row[7].markdown(f"{conf * 100:.1f}%" if isinstance(conf, (int, float)) else "—")
        img_rel = item.get("image_path")
        with row[8]:
            if img_rel and (PROJECT_ROOT / img_rel).exists():
                if st.button("Xem", key=f"ppe_img_{item['id']}"):
                    st.session_state[f"show_ppe_img_{item['id']}"] = not st.session_state.get(f"show_ppe_img_{item['id']}", False)
            else:
                st.caption("—")
        row[9].markdown(item.get("failure_reason") or "—")

        if st.session_state.get(f"show_ppe_img_{item['id']}") and img_rel and (PROJECT_ROOT / img_rel).exists():
            st.image(str(PROJECT_ROOT / img_rel), caption=f"Snapshot #{item['id']} - {item.get('worker_code')}", width=320)
        st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>", unsafe_allow_html=True)


def render_face_recognition_logs_view(token: str) -> None:
    st.subheader("Nhật ký Nhận diện Khuôn mặt (Phase 2 Ready)")

    c1, c2, c3 = st.columns([1.4, 1.4, 1])
    with c1:
        from_d = st.date_input("Từ ngày", value=date.today() - timedelta(days=6), format="DD/MM/YYYY", key="face_from")
    with c2:
        to_d = st.date_input("Đến ngày", value=date.today(), format="DD/MM/YYYY", key="face_to")
    with c3:
        st.write("")
        st.write("")
        if st.button("Làm mới", key="face_refresh", use_container_width=True):
            st.rerun()

    ok, res, msg = get_face_logs(token, from_date=str(from_d), to_date=str(to_d), limit=100)
    if not ok or not res:
        st.error(f"Không thể tải nhật ký nhận diện khuôn mặt: {msg}")
        return

    if not res.get("arcface_integrated", False):
        st.warning(res.get("status_message") or "ArcFace và MiniFASNet chưa tích hợp (Phase 2).")

    items = res.get("data", [])
    if not items:
        st.info("Chưa có lượt xác thực nào trong khoảng thời gian đã chọn.")
        return

    df = pd.DataFrame(
        [
            {
                "Thời gian": fmt_datetime(x.get("created_at")),
                "Mã công nhân": x.get("worker_code"),
                "Họ tên": x.get("worker_name"),
                "Hành động": x.get("action_type"),
                "Similarity": f"{x['similarity']:.4f}" if isinstance(x.get("similarity"), (int, float)) else "Chưa tích hợp",
                "Liveness Score": f"{x['liveness_score']:.4f}" if isinstance(x.get("liveness_score"), (int, float)) else "Chưa tích hợp",
                "Kết quả": x.get("face_status"),
                "Lý do": x.get("failure_reason") or "—",
            }
            for x in items
        ]
    )
    st.dataframe(df, use_container_width=True, hide_index=True)


def render_reports_view(token: str) -> None:
    st.subheader("Báo cáo Tổng hợp Chấm công & An toàn PPE")

    dept_names, area_names = _load_dept_and_area_names(token)
    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        from_d = st.date_input("Từ ngày", value=date.today() - timedelta(days=29), format="DD/MM/YYYY", key="rep_from")
    with c2:
        to_d = st.date_input("Đến ngày", value=date.today(), format="DD/MM/YYYY", key="rep_to")
    with c3:
        group_map = {
            "Theo ngày": "day",
            "Theo tuần": "week",
            "Theo tháng": "month",
            "Theo phòng ban": "department",
            "Theo khu vực": "work_area",
        }
        grp_lbl = st.selectbox("Nhóm báo cáo", list(group_map.keys()), key="rep_grp")
        grp_val = group_map[grp_lbl]
    with c4:
        dept_flt = st.selectbox("Phòng ban", ["ALL"] + dept_names, key="rep_dept")
    with c5:
        area_flt = st.selectbox("Khu vực", ["ALL"] + area_names, key="rep_area")

    if from_d > to_d:
        st.error("Khoảng ngày không hợp lệ.")
        return

    dept_param = None if dept_flt == "ALL" else dept_flt
    area_param = None if area_flt == "ALL" else area_flt

    ok, res, msg = get_attendance_reports(
        token=token,
        from_date=str(from_d),
        to_date=str(to_d),
        group_by=grp_val,
        department=dept_param,
        work_area=area_param,
    )
    if not ok or not res:
        st.error(f"Không thể tải báo cáo: {msg}")
        return

    rows = res.get("rows", [])
    if not rows:
        st.info("Không có dữ liệu trong khoảng thời gian đã chọn.")
        return

    df = pd.DataFrame(rows).rename(
        columns={
            "group_key": grp_lbl,
            "total_records": "Tổng hồ sơ ngày",
            "check_in_count": "CHECK IN",
            "check_out_count": "CHECK OUT",
            "on_time_count": "Đúng giờ",
            "late_count": "Đi trễ",
            "failed_count": "Vào ca thất bại",
            "ppe_pass_count": "PPE PASS",
            "ppe_fail_count": "PPE FAIL",
            "ppe_unknown_count": "PPE UNKNOWN",
            "ppe_pass_rate": "Tỷ lệ PPE PASS (%)",
        }
    )
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.markdown("#### Biểu đồ so sánh CHECK IN & Tuân thủ PPE")
    chart_df = df.set_index(grp_lbl)[["CHECK IN", "Đi trễ", "PPE PASS", "PPE FAIL"]]
    st.bar_chart(chart_df)

    d1, d2, _ = st.columns([1, 1, 2])
    with d1:
        ok_csv, csv_bytes, csv_name, msg_csv = download_attendance_report(
            token, "csv", str(from_d), str(to_d), grp_val, dept_param, area_param
        )
        if ok_csv and csv_bytes:
            st.download_button("Tải báo cáo CSV", data=csv_bytes, file_name=csv_name, mime="text/csv", use_container_width=True)
        else:
            st.caption(msg_csv)
    with d2:
        ok_xls, xls_bytes, xls_name, msg_xls = download_attendance_report(
            token, "xlsx", str(from_d), str(to_d), grp_val, dept_param, area_param
        )
        if ok_xls and xls_bytes:
            st.download_button(
                "Tải báo cáo Excel (.xlsx)",
                data=xls_bytes,
                file_name=xls_name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
                type="primary",
            )
        else:
            st.caption(msg_xls)


# ══════════════════════════════════════════════
# HR: DASHBOARD & QUẢN LÝ NHÂN SỰ + CHUẨN BỊ FACE REGISTRATION
# ══════════════════════════════════════════════

def render_hr_dashboard(token: str, current_user: Optional[dict] = None) -> None:
    st.subheader("Bàn làm việc Quản lý Nhân sự (HR)")
    ok, metrics, msg = get_hr_dashboard_metrics(token)
    if not ok or not metrics:
        st.error(f"Không thể tải số liệu HR: {msg}")
        return

    scope_val = _effective_hr_scope(current_user) or "Toàn bộ phòng ban"
    st.markdown(
        f"""
    <div class="sw-section-bar" style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:12px;">
        <div><strong>Phạm vi quản lý:</strong> <code>{scope_val}</code></div>
        <div><strong>Ca làm việc:</strong> <code>{metrics.get('work_time_info')}</code></div>
        <div><strong>Nghỉ trưa:</strong> <code>{metrics.get('lunch_break_info')}</code></div>
        <div><strong>Ngày:</strong> <code>{metrics.get('today')}</code></div>
    </div>
    """,
        unsafe_allow_html=True,
    )

    # KPI Nhân sự & Sinh trắc học
    r1 = st.columns(4)
    _kpi_card(r1[0], metrics.get("total_workers_all", metrics.get("managed_workers_count", 0)), "Tổng công nhân", "default", f"Hoạt động: {metrics.get('managed_workers_count', 0)} · Ngừng: {metrics.get('inactive_workers_count', 0)}")
    _kpi_card(r1[1], metrics.get("face_registered", 0), "Đã đăng ký khuôn mặt", "ok")
    _kpi_card(r1[2], metrics.get("face_not_registered", 0), "Chưa đăng ký khuôn mặt", "warn")
    _kpi_card(r1[3], metrics.get("face_registering", 0), "Đang chờ ArcFace / Cần xử lý", "default", f"Lỗi thu thập: {metrics.get('face_registration_failed', 0)}")

    # KPI Chấm công & Gate Pass hôm nay
    r2 = st.columns(4)
    _kpi_card(r2[0], metrics.get("checked_in_count", 0), "Đã CHECK IN hôm nay", "ok", f"Chưa CHECK IN: {metrics.get('not_checked_in_count', 0)}")
    _kpi_card(r2[1], metrics.get("checked_out_count", 0), "Đã CHECK OUT", "default")
    _kpi_card(r2[2], metrics.get("late_workers_count", 0), "Đi trễ hôm nay", "warn", f"Cảnh báo PPE: {metrics.get('ppe_alerts_today', 0)}")
    _kpi_card(r2[3], metrics.get("pending_gate_pass_count", 0), "Đơn ra ngoài chờ duyệt", "warn", f"Đang ngoài: {metrics.get('outside_workers_count', 0)} · Quá hạn: {metrics.get('overdue_gate_pass_count', 0)}")

    # Thống kê theo Phòng ban & Khu vực thực tế từ DB
    sum_ok, sum_data, _ = get_workers_summary(token)
    if sum_ok and sum_data:
        c_dept, c_area = st.columns(2, gap="large")
        with c_dept:
            st.markdown("#### Phân bổ theo Phòng ban")
            depts = sum_data.get("by_department", [])
            if depts:
                st.dataframe(pd.DataFrame(depts).rename(columns={"department": "Phòng ban", "count": "Số công nhân"}), use_container_width=True, hide_index=True)
            else:
                st.info("Chưa có dữ liệu phòng ban.")
        with c_area:
            st.markdown("#### Phân bổ theo Khu vực làm việc")
            areas = sum_data.get("by_work_area", [])
            if areas:
                st.dataframe(pd.DataFrame(areas).rename(columns={"work_area": "Khu vực", "count": "Số công nhân"}), use_container_width=True, hide_index=True)
            else:
                st.info("Chưa có dữ liệu khu vực.")

    st.divider()
    tab_unmarked, tab_late = st.tabs(["Chưa CHECK IN hôm nay", "Danh sách đi trễ hôm nay"])
    with tab_unmarked:
        u_ok, u_data, _ = get_unmarked_workers(token)
        if u_ok and u_data and u_data.get("data"):
            ulist = u_data["data"]
            st.warning(f"Có **{len(ulist)}** công nhân đang hoạt động chưa CHECK IN hôm nay.")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Mã CN": w.get("worker_code"),
                            "Họ tên": w.get("full_name"),
                            "Phòng ban": w.get("department") or "—",
                            "Khu vực": w.get("work_area") or "—",
                            "SĐT": w.get("phone") or "—",
                        }
                        for w in ulist
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.success("Tất cả công nhân trong phạm vi đều đã CHECK IN hôm nay.")

    with tab_late:
        l_ok, l_data, _ = get_late_workers(token)
        if l_ok and l_data and l_data.get("data"):
            _render_attendance_table(l_data["data"])
        else:
            st.success("Không có lượt đi trễ nào trong ngày hôm nay.")


def _render_face_registration_prep_panel(token: str, worker: dict) -> None:
    """
    Giao diện chuẩn bị đăng ký / đăng ký lại khuôn mặt đa góc (FRONT / LEFT / RIGHT) cho Phase 2.
    KHÔNG giả lập embedding ArcFace, KHÔNG báo REGISTERED khi chưa có model thật.
    """
    wid = worker["id"]
    wcode = worker["worker_code"]
    face_st = worker.get("face_registration_status", "NOT_REGISTERED")
    is_re_register = bool(worker.get("has_face_embedding")) or face_st == "REGISTERED"

    st.markdown(f"#### Chuẩn bị Đăng ký Khuôn mặt: `{wcode}` — {worker.get('full_name')}")
    st.markdown(f"Trạng thái hiện tại: {face_status_badge_html(face_st)}", unsafe_allow_html=True)
    if worker.get("face_registration_notes"):
        st.caption(f"Ghi chú: {worker['face_registration_notes']}")

    if is_re_register:
        st.info("Chế độ Đăng ký lại: Dữ liệu sinh trắc học cũ (nếu có) sẽ được giữ nguyên nếu quy trình mới thất bại hoặc bị hủy.")

    st.markdown(
        """
        **Quy trình thu thập 3 góc chuẩn bị Phase 2 (ArcFace):**
        1. **Nhìn thẳng (FRONT)** vào giữa khung hình, đủ sáng.
        2. **Xoay nhẹ sang trái (LEFT)** khoảng 15–20 độ.
        3. **Xoay nhẹ sang phải (RIGHT)** khoảng 15–20 độ.
        """
    )

    state_key = f"face_prep_frames_{wid}"
    if state_key not in st.session_state:
        st.session_state[state_key] = {}
    frames_map: Dict[str, str] = st.session_state[state_key]

    steps = [("FRONT", "Bước 1: Nhìn thẳng (FRONT)"), ("LEFT", "Bước 2: Xoay trái (LEFT)"), ("RIGHT", "Bước 3: Xoay phải (RIGHT)")]
    collected_count = sum(1 for p, _ in steps if p in frames_map)
    st.progress(collected_count / 3.0, text=f"Tiến trình thu thập: {collected_count}/3 góc")

    cols = st.columns(3)
    for idx, (pose_code, pose_title) in enumerate(steps):
        with cols[idx]:
            st.markdown(f"**{pose_title}**")
            cam_file = st.camera_input(f"Chụp góc {pose_code}", key=f"cam_pose_{wid}_{pose_code}")
            if cam_file is not None:
                frames_map[pose_code] = "data:image/jpeg;base64," + base64.b64encode(cam_file.getvalue()).decode("utf-8")
            if pose_code in frames_map:
                st.success(f"Đã thu thập {pose_code}")
            else:
                st.caption("Chưa chụp")

    a1, a2, a3 = st.columns([1.4, 1.2, 1])
    with a1:
        submit_prep = st.button(
            "Kiểm tra chất lượng & Lưu chuẩn bị Phase 2",
            key=f"btn_prep_submit_{wid}",
            type="primary",
            disabled=(collected_count < 3),
            use_container_width=True,
        )
    with a2:
        cancel_prep = st.button(
            "Hủy phiên chuẩn bị",
            key=f"btn_prep_cancel_{wid}",
            use_container_width=True,
        )
    with a3:
        if st.button("Đóng", key=f"btn_prep_close_{wid}", use_container_width=True):
            st.session_state.pop("hr_face_prep_worker_id", None)
            st.rerun()

    if submit_prep:
        payload_frames = [{"pose_type": p, "image_base64": frames_map[p]} for p, _ in steps]
        with st.spinner("Đang kiểm tra độ nét, độ sáng và lưu hồ sơ chuẩn bị..."):
            ok, res, msg = prepare_face_registration(wid, payload_frames, is_re_register, token)
        if res and res.get("pose_results"):
            for pr in res["pose_results"]:
                badge = "✅" if pr["accepted"] else "❌"
                st.write(
                    f"{badge} **{pr['pose_type']}**: {pr['width']}x{pr['height']}px | "
                    f"Độ nét={pr['blur_score']} | Độ sáng={pr['brightness']} — {pr['message']}"
                )
        if ok:
            st.warning(msg)
            st.session_state.pop(state_key, None)
        else:
            st.error(msg)

    if cancel_prep:
        ok_c, _, msg_c = cancel_face_registration(wid, token)
        st.session_state.pop(state_key, None)
        if ok_c:
            st.info(msg_c)
            st.rerun()
        else:
            st.error(msg_c)


def _render_worker_detail_panel(token: str, worker_id: int) -> None:
    ok, det, msg = get_worker_detail(worker_id, token)
    if not ok or not det:
        st.error(f"Không thể tải chi tiết hồ sơ: {msg}")
        return

    with st.container(border=True):
        st.markdown(f"### Hồ sơ Chi tiết: `{det.get('worker_code')}` — {det.get('full_name')}")
        c1, c2, c3 = st.columns([0.9, 1.5, 1.5])
        with c1:
            face_img = det.get("face_image")
            if face_img and (PROJECT_ROOT / face_img).exists():
                st.image(str(PROJECT_ROOT / face_img), width=140, caption="Ảnh hồ sơ")
            else:
                st.info("Chưa có ảnh hồ sơ")
        with c2:
            st.write(f"**Mã công nhân:** `{det.get('worker_code')}`")
            st.write(f"**Họ tên:** {det.get('full_name')}")
            st.write(f"**Ngày sinh:** {fmt_date(det.get('date_of_birth'))}")
            st.write(f"**Giới tính:** {det.get('gender') or '—'}")
            st.write(f"**Số điện thoại:** {det.get('phone') or '—'}")
        with c3:
            st.write(f"**Phòng ban:** {det.get('department') or '—'}")
            st.write(f"**Khu vực làm việc:** {det.get('work_area') or '—'}")
            st.write(f"**Chức vụ:** {det.get('position') or '—'}")
            st.markdown(f"**Trạng thái hoạt động:** {status_badge_html(det.get('status', 'ACTIVE'))}", unsafe_allow_html=True)
            st.markdown(f"**Trạng thái khuôn mặt:** {face_status_badge_html(det.get('face_registration_status'))}", unsafe_allow_html=True)
            st.write(f"**Đăng ký khuôn mặt lúc:** {fmt_datetime(det.get('face_registered_at'))}")

        if det.get("face_registration_notes"):
            st.caption(f"Ghi chú sinh trắc học: {det['face_registration_notes']}")

        st.markdown("#### Lịch sử chấm công 14 ngày gần nhất")
        from_d = date.today() - timedelta(days=13)
        att_ok, att_res, _ = get_attendance_history(
            token, from_date=str(from_d), to_date=str(date.today()), worker_code=det.get("worker_code"), limit=20
        )
        if att_ok and att_res and att_res.get("data"):
            _render_attendance_table(att_res["data"])
        else:
            st.info("Chưa có lịch sử chấm công trong 14 ngày qua.")

        if st.button("Đóng chi tiết", key=f"close_det_{worker_id}"):
            st.session_state.pop("hr_detail_worker_id", None)
            st.rerun()


def render_workers_management(token: str, current_user: Optional[dict] = None, is_admin: bool = False) -> None:
    """
    Quản lý hồ sơ nhân sự & chuẩn bị đăng ký khuôn mặt (dành cho HR).
    Tuân thủ department_scope, hỗ trợ tìm kiếm, lọc, phân trang, xem chi tiết, sửa, khóa và đăng ký khuôn mặt 3 góc.
    """
    st.subheader("Quản lý Hồ sơ Công nhân & Đăng ký Khuôn mặt")
    if is_admin:
        st.info("Nghiệp vụ quản lý hồ sơ công nhân và đăng ký khuôn mặt thuộc phân hệ HR.")
        return

    hr_scope = _effective_hr_scope(current_user)
    dept_names, area_names = _load_dept_and_area_names(token)

    tab_list, tab_create, tab_face = st.tabs([
        "Danh sách Công nhân",
        "Thêm Công nhân mới",
        "Đăng ký Khuôn mặt (Phase 2 Ready)",
    ])

    # ── TAB 1: DANH SÁCH + LỌC + PHÂN TRANG + CHI TIẾT + SỬA ──
    with tab_list:
        f1, f2, f3, f4, f5 = st.columns([1.6, 1.2, 1.2, 1.1, 1.3])
        with f1:
            kw = st.text_input("Tìm mã hoặc họ tên", placeholder="VD: CN001, Nguyễn...", key="hr_w_search")
        with f2:
            if hr_scope:
                dept_sel = hr_scope
                st.text_input("Phòng ban (Scope)", value=hr_scope, disabled=True, key="hr_w_dept_locked")
            else:
                dept_sel = st.selectbox("Phòng ban", ["ALL"] + dept_names, key="hr_w_dept")
        with f3:
            area_sel = st.selectbox("Khu vực", ["ALL"] + area_names, key="hr_w_area")
        with f4:
            st_sel = st.selectbox("Trạng thái", ["ALL", "ACTIVE", "INACTIVE", "SUSPENDED"], key="hr_w_status")
        with f5:
            face_sel = st.selectbox(
                "Khuôn mặt",
                ["ALL", "NOT_REGISTERED", "REGISTERING", "REGISTERED", "REGISTRATION_FAILED"],
                key="hr_w_face",
            )

        p1, p2, _ = st.columns([1, 1, 3])
        with p1:
            page_size = st.selectbox("Số dòng / trang", [10, 15, 25, 50], index=1, key="hr_w_psize")
        with p2:
            page_num = st.number_input("Trang", min_value=1, value=1, step=1, key="hr_w_pnum")

        skip = (int(page_num) - 1) * int(page_size)
        w_ok, w_data, w_msg = get_workers_list(
            token=token,
            department=None if dept_sel == "ALL" else dept_sel,
            work_area=None if area_sel == "ALL" else area_sel,
            status=None if st_sel == "ALL" else st_sel,
            face_registration_status=None if face_sel == "ALL" else face_sel,
            search=kw.strip() if kw.strip() else None,
            skip=skip,
            limit=int(page_size),
        )
        if not w_ok or not w_data:
            st.error(f"Lỗi tải danh sách công nhân: {w_msg}")
        else:
            workers = w_data.get("data", [])
            total = w_data.get("total", 0)
            st.info(f"Tổng kết quả phù hợp: **{total}** công nhân (Trang {page_num}).")

            if st.session_state.get("hr_detail_worker_id"):
                _render_worker_detail_panel(token, st.session_state["hr_detail_worker_id"])

            if not workers:
                st.info("Không có công nhân nào khớp tiêu chí tìm kiếm.")
            else:
                col_w = [0.7, 1.1, 1.8, 1.4, 1.3, 1.1, 1.3, 1.9]
                hd = st.columns(col_w)
                for col, title in zip(hd, ["Ảnh", "Mã CN", "Họ tên", "Phòng ban", "Khu vực", "Trạng thái", "Khuôn mặt", "Thao tác"]):
                    col.markdown(f"<span class='sw-table-head'>{title}</span>", unsafe_allow_html=True)
                st.markdown("<hr style='margin:4px 0 6px;border-color:#1e293b;'>", unsafe_allow_html=True)

                for w in workers:
                    wid = w["id"]
                    row = st.columns(col_w)
                    with row[0]:
                        face_img = w.get("face_image")
                        if face_img and (PROJECT_ROOT / face_img).exists():
                            st.image(str(PROJECT_ROOT / face_img), width=42)
                        else:
                            st.caption("—")
                    row[1].markdown(f"`{w.get('worker_code')}`")
                    row[2].markdown(f"**{w.get('full_name')}**")
                    row[3].markdown(w.get("department") or "—")
                    row[4].markdown(w.get("work_area") or "—")
                    row[5].markdown(status_badge_html(w.get("status", "ACTIVE")), unsafe_allow_html=True)
                    row[6].markdown(face_status_badge_html(w.get("face_registration_status")), unsafe_allow_html=True)

                    with row[7]:
                        b1, b2, b3 = st.columns(3)
                        with b1:
                            if st.button("Xem", key=f"hr_det_{wid}"):
                                st.session_state["hr_detail_worker_id"] = wid
                                st.rerun()
                        with b2:
                            if st.button("Sửa", key=f"hr_edt_{wid}"):
                                st.session_state[f"exp_w_{wid}"] = not st.session_state.get(f"exp_w_{wid}", False)
                                st.rerun()
                        with b3:
                            next_st = "INACTIVE" if w.get("status") == "ACTIVE" else "ACTIVE"
                            lbl = "Khóa" if w.get("status") == "ACTIVE" else "Mở"
                            if st.button(lbl, key=f"hr_tgl_{wid}"):
                                ok_t, _, msg_t = update_worker(wid, {"status": next_st}, token)
                                if ok_t:
                                    st.rerun()
                                else:
                                    st.error(msg_t)

                    if st.session_state.get(f"exp_w_{wid}"):
                        with st.expander(f"Chỉnh sửa hồ sơ: {w.get('worker_code')} — {w.get('full_name')}", expanded=True):
                            with st.form(f"edit_worker_form_{wid}"):
                                e1, e2 = st.columns(2)
                                with e1:
                                    e_name = st.text_input("Họ và tên *", value=w.get("full_name") or "")
                                    e_phone = st.text_input("Số điện thoại", value=w.get("phone") or "")
                                    e_pos = st.text_input("Chức vụ", value=w.get("position") or "")
                                with e2:
                                    if hr_scope:
                                        e_dept = hr_scope
                                        st.text_input("Phòng ban", value=hr_scope, disabled=True)
                                    else:
                                        dept_opts = [""] + dept_names
                                        cur_d = w.get("department") or ""
                                        if cur_d and cur_d not in dept_opts:
                                            dept_opts.append(cur_d)
                                        e_dept = st.selectbox("Phòng ban", dept_opts, index=dept_opts.index(cur_d))

                                    area_opts = [""] + area_names
                                    cur_a = w.get("work_area") or ""
                                    if cur_a and cur_a not in area_opts:
                                        area_opts.append(cur_a)
                                    e_area = st.selectbox("Khu vực làm việc", area_opts, index=area_opts.index(cur_a))

                                    st_opts = ["ACTIVE", "INACTIVE", "SUSPENDED"]
                                    cur_s = w.get("status", "ACTIVE")
                                    e_st = st.selectbox(
                                        "Trạng thái hoạt động",
                                        st_opts,
                                        index=st_opts.index(cur_s) if cur_s in st_opts else 0,
                                        format_func=lambda x: WORKER_STATUS_LABELS.get(x, x),
                                    )

                                if st.form_submit_button("Lưu thay đổi", type="primary"):
                                    if not e_name.strip():
                                        st.error("Họ và tên không được để trống.")
                                    elif e_phone and not validate_phone(e_phone):
                                        st.error("Số điện thoại không hợp lệ.")
                                    else:
                                        upd = {
                                            "full_name": e_name.strip(),
                                            "phone": e_phone.strip() if e_phone else "",
                                            "department": e_dept or "",
                                            "work_area": e_area or "",
                                            "position": e_pos.strip() if e_pos else "",
                                            "status": e_st,
                                        }
                                        ok_u, _, msg_u = update_worker(wid, upd, token)
                                        if ok_u:
                                            st.success("Đã cập nhật hồ sơ công nhân.")
                                            st.session_state.pop(f"exp_w_{wid}", None)
                                            st.rerun()
                                        else:
                                            st.error(msg_u)

                    st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>", unsafe_allow_html=True)

    # ── TAB 2: THÊM CÔNG NHÂN MỚI ──
    with tab_create:
        c_cam, c_form = st.columns([1, 1.3], gap="large")
        with c_cam:
            st.markdown("#### Ảnh đại diện hồ sơ (tùy chọn)")
            st.caption("Để đăng ký khuôn mặt đa góc chuẩn bị cho ArcFace, hãy hoàn tất tạo hồ sơ rồi thực hiện ở tab Đăng ký Khuôn mặt.")
            cam_photo = st.camera_input("Chụp ảnh hồ sơ", key="worker_reg_cam")
            if cam_photo is not None:
                st.session_state["_worker_reg_photo"] = base64.b64encode(cam_photo.getvalue()).decode("utf-8")
                st.success("Đã ghi nhận ảnh hồ sơ.")

        with c_form:
            st.markdown("#### Thông tin hồ sơ công nhân mới")
            with st.form("reg_worker_form"):
                f_c1, f_c2 = st.columns(2)
                with f_c1:
                    w_code = st.text_input("Mã công nhân *", placeholder="VD: CN002")
                    w_name = st.text_input("Họ và tên *", placeholder="Nguyễn Văn B")
                    w_dob = st.date_input("Ngày sinh", value=None, min_value=date(1950, 1, 1), max_value=date.today(), format="DD/MM/YYYY")
                    w_gender = st.selectbox("Giới tính", ["", "Nam", "Nữ", "Khác"])
                with f_c2:
                    w_phone = st.text_input("Số điện thoại", placeholder="0901234567")
                    if hr_scope:
                        w_dept = hr_scope
                        st.text_input("Phòng ban *", value=hr_scope, disabled=True)
                    else:
                        w_dept = st.selectbox("Phòng ban", [""] + dept_names)
                    w_area = st.selectbox("Khu vực làm việc", [""] + area_names)
                    w_pos = st.text_input("Chức vụ", placeholder="Công nhân, Tổ trưởng...")

                w_hire = st.date_input("Ngày vào làm", value=date.today(), format="DD/MM/YYYY")
                w_st = st.selectbox(
                    "Trạng thái",
                    ["ACTIVE", "INACTIVE", "SUSPENDED"],
                    format_func=lambda x: WORKER_STATUS_LABELS.get(x, x),
                )

                if st.form_submit_button("Tạo hồ sơ công nhân", type="primary", use_container_width=True):
                    errors: List[str] = []
                    code_up = w_code.strip().upper()
                    if not code_up or not w_name.strip():
                        errors.append("Mã công nhân và Họ tên là bắt buộc.")
                    if w_phone and not validate_phone(w_phone):
                        errors.append("Số điện thoại không đúng định dạng Việt Nam.")
                    if not errors:
                        chk_ok, exists = check_worker_code_exists(code_up, token)
                        if chk_ok and exists:
                            errors.append(f"Mã công nhân '{code_up}' đã tồn tại trong hệ thống.")

                    if errors:
                        for err in errors:
                            st.error(err)
                    else:
                        b64_pic = st.session_state.get("_worker_reg_photo")
                        payload = {
                            "worker_code": code_up,
                            "full_name": w_name.strip(),
                            "date_of_birth": str(w_dob) if w_dob else None,
                            "gender": w_gender or None,
                            "phone": w_phone.strip() if w_phone else None,
                            "department": w_dept or None,
                            "work_area": w_area or None,
                            "position": w_pos.strip() if w_pos else None,
                            "hire_date": str(w_hire) if w_hire else None,
                            "status": w_st,
                            "face_image_base64": f"data:image/jpeg;base64,{b64_pic}" if b64_pic else None,
                        }
                        ok_reg, _, msg_reg = register_worker(payload, token)
                        if ok_reg:
                            st.success(f"Đã tạo hồ sơ công nhân '{code_up}' thành công.")
                            st.session_state.pop("_worker_reg_photo", None)
                            st.rerun()
                        else:
                            st.error(msg_reg)

    # ── TAB 3: CHUẨN BỊ ĐĂNG KÝ KHUÔN MẶT (3 GÓC) ──
    with tab_face:
        all_ok, all_data, all_msg = get_workers_list(token, department=hr_scope, limit=300)
        if not all_ok or not all_data:
            st.error(f"Không thể tải danh sách công nhân: {all_msg}")
            return
        wlist = all_data.get("data", [])
        if not wlist:
            st.info("Chưa có công nhân nào trong phạm vi quản lý. Hãy thêm công nhân ở tab bên cạnh.")
            return

        labels = {
            w["id"]: f"{w['worker_code']} — {w['full_name']} ({FACE_STATUS_LABELS.get(w.get('face_registration_status', 'NOT_REGISTERED'), 'Chưa ĐK')})"
            for w in wlist
        }
        selected_id = st.selectbox("Chọn công nhân cần thu thập khuôn mặt", list(labels.keys()), format_func=lambda i: labels[i], key="hr_face_select_worker")
        selected_worker = next((w for w in wlist if w["id"] == selected_id), None)
        if selected_worker:
            _render_face_registration_prep_panel(token, selected_worker)


# ══════════════════════════════════════════════
# GATE PASS (ADMIN chỉ xem, HR tạo/duyệt trong scope)
# ══════════════════════════════════════════════

def render_gate_pass_management(token: str, current_user: dict) -> None:
    is_admin = bool(current_user and current_user.get("role") == "ADMIN")
    if is_admin:
        st.subheader("Theo dõi Yêu cầu Ra ngoài (Gate Pass — Chỉ xem)")
    else:
        st.subheader("Quản lý & Duyệt Yêu cầu Ra ngoài (Gate Pass)")

    if not is_admin:
        with st.expander("Tạo Yêu cầu Ra ngoài mới", expanded=False):
            with st.form("create_gp_form"):
                g1, g2 = st.columns(2)
                with g1:
                    gp_code = st.text_input("Mã công nhân *", placeholder="VD: CN001")
                    gp_reason = st.selectbox("Lý do ra ngoài *", ["Tai nạn", "Công tác", "Việc cá nhân", "Khác"])
                with g2:
                    gp_notes = st.text_area("Ghi chú chi tiết *", placeholder="Nhập lý do cụ thể...", height=90)

                if st.form_submit_button("Gửi yêu cầu ra ngoài", type="primary"):
                    if not gp_code.strip():
                        st.error("Vui lòng nhập Mã công nhân.")
                    elif gp_reason == "Khác" and not gp_notes.strip():
                        st.error("Vui lòng ghi chi tiết lý do khi chọn 'Khác'.")
                    else:
                        now_dt = datetime.now()
                        payload = {
                            "worker_code": gp_code.strip().upper(),
                            "reason": gp_reason.strip(),
                            "notes": gp_notes.strip() if gp_notes else None,
                            "expected_out_time": now_dt.isoformat(),
                            "expected_in_time": (now_dt + timedelta(hours=2)).isoformat(),
                        }
                        ok, _, msg = create_gate_pass(payload, token)
                        if ok:
                            st.success("Tạo yêu cầu ra ngoài thành công.")
                            st.rerun()
                        else:
                            st.error(msg)

    flt1, flt2, flt3 = st.columns([1.5, 1.5, 1])
    with flt1:
        st_filter = st.selectbox(
            "Lọc trạng thái",
            ["TẤT CẢ", "PENDING", "APPROVED", "OUTSIDE", "RETURNED", "OVERDUE", "REJECTED", "CANCELLED"],
            key="gp_st_flt",
        )
    with flt2:
        date_filter = st.date_input("Lọc ngày", value=date.today(), format="DD/MM/YYYY", key="gp_dt_flt")
    with flt3:
        st.write("")
        st.write("")
        if st.button("Làm mới", key="btn_refresh_gp", use_container_width=True):
            st.rerun()

    status_val = None if st_filter == "TẤT CẢ" else st_filter
    ok, res, msg = get_gate_passes(token, status_filter=status_val, date_str=str(date_filter))
    if not ok or not res:
        st.error(f"Lỗi: {msg}")
        return

    reqs = res.get("data", [])
    st.info(f"Tổng số yêu cầu: **{len(reqs)}**")
    if not reqs:
        return

    col_w = [1.1, 1.8, 1.4, 1.4, 2.5]
    hd = st.columns(col_w)
    col_action_name = "Thao tác" if not is_admin else "Trạng thái xử lý"
    for c, h in zip(hd, ["Mã CN", "Họ tên", "Trạng thái", "Người duyệt", col_action_name]):
        c.markdown(f"<span class='sw-table-head'>{h}</span>", unsafe_allow_html=True)
    st.markdown("<hr style='margin:4px 0 6px;border-color:#1e293b;'>", unsafe_allow_html=True)

    for r in reqs:
        rid = r["id"]
        row = st.columns(col_w)
        row[0].markdown(f"`{r.get('worker_code')}`")
        row[1].markdown(f"**{r.get('worker_name')}**  \n<small>{r.get('department') or ''}</small>", unsafe_allow_html=True)
        row[2].markdown(gate_pass_badge_html(r.get("status")), unsafe_allow_html=True)
        row[3].markdown(r.get("approver_name") or "—")

        with row[4]:
            sc = r.get("status")
            if is_admin:
                st.caption("Chỉ xem (HR xử lý)")
            else:
                if sc == "PENDING":
                    b1, b2, b3 = st.columns(3)
                    with b1:
                        if st.button("Duyệt", key=f"app_{rid}", type="primary"):
                            approve_gate_pass(rid, "APPROVED", "HR duyệt đồng ý", token)
                            st.rerun()
                    with b2:
                        if st.button("Từ chối", key=f"rej_{rid}"):
                            approve_gate_pass(rid, "REJECTED", "Không đủ điều kiện", token)
                            st.rerun()
                    with b3:
                        if st.button("Hủy", key=f"can_{rid}"):
                            cancel_gate_pass(rid, "Hủy đơn", token)
                            st.rerun()
                elif sc == "APPROVED":
                    b1, b2 = st.columns(2)
                    with b1:
                        if st.button("Đã ra ngoài", key=f"out_{rid}"):
                            mark_gate_pass_outside(rid, "Xác nhận công nhân rời cổng", token)
                            st.rerun()
                    with b2:
                        if st.button("Hủy", key=f"can2_{rid}"):
                            cancel_gate_pass(rid, "Hủy trước khi ra ngoài", token)
                            st.rerun()
                elif sc in ("OUTSIDE", "OVERDUE"):
                    if st.button("Đã quay lại", key=f"ret_{rid}", type="primary"):
                        mark_gate_pass_returned(rid, "Xác nhận đã về trạm", token)
                        st.rerun()
                else:
                    st.caption(f"Hoàn tất ({sc})")

        actual = ""
        if r.get("actual_out_time"):
            actual = f" | Thực tế: ra {fmt_datetime(r.get('actual_out_time'))} — về {fmt_datetime(r.get('actual_in_time'))}"
        notes_str = f" | Ghi chú: {r.get('notes')}" if r.get("notes") else ""
        st.caption(f"Lý do: {r.get('reason')}{notes_str}{actual}")
        st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>", unsafe_allow_html=True)


# ══════════════════════════════════════════════
# ATTENDANCE HISTORY (dùng chung ADMIN & HR)
# ══════════════════════════════════════════════

def render_attendance_history_view(token: str, current_user: Optional[dict] = None) -> None:
    st.subheader("Lịch sử Chấm công")

    hr_scope = _effective_hr_scope(current_user)
    dept_names, area_names = _load_dept_and_area_names(token)

    f1, f2, f3, f4, f5 = st.columns([1.1, 1.1, 1.2, 1.3, 1.3])
    with f1:
        from_d = st.date_input("Từ ngày", value=date.today() - timedelta(days=6), format="DD/MM/YYYY", key="h_from")
    with f2:
        to_d = st.date_input("Đến ngày", value=date.today(), format="DD/MM/YYYY", key="h_to")
    with f3:
        f_code = st.text_input("Mã / Tên CN", placeholder="VD: CN001...", key="h_code")
    with f4:
        if hr_scope:
            f_dept = hr_scope
            st.text_input("Phòng ban (Scope)", value=hr_scope, disabled=True, key="h_dept_locked")
        else:
            f_dept = st.selectbox("Phòng ban", ["ALL"] + dept_names, key="h_dept")
    with f5:
        f_st = st.selectbox("Trạng thái", ["ALL", "PRESENT", "LATE", "CHECK_IN_FAILED"], key="h_st")

    p1, p2, _ = st.columns([1, 1, 3])
    with p1:
        page_size = st.selectbox("Số dòng / trang", [15, 30, 50, 100], index=0, key="h_psize")
    with p2:
        page_num = st.number_input("Trang", min_value=1, value=1, step=1, key="h_pnum")

    skip = (int(page_num) - 1) * int(page_size)
    ok, res, msg = get_attendance_history(
        token=token,
        from_date=str(from_d),
        to_date=str(to_d),
        search=f_code.strip() if f_code.strip() else None,
        department=None if f_dept == "ALL" else f_dept,
        status=None if f_st == "ALL" else f_st,
        skip=skip,
        limit=int(page_size),
    )
    if not ok or not res:
        st.error(f"Lỗi tải lịch sử: {msg}")
        return

    records = res.get("data", [])
    total = res.get("total", 0)
    st.info(f"Tìm thấy **{total}** bản ghi ({from_d.strftime('%d/%m/%Y')} – {to_d.strftime('%d/%m/%Y')}), trang {page_num}.")

    if records:
        _render_attendance_table(records)
        st.divider()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Mã CN", "Họ tên", "Bộ phận", "Ngày làm", "Vào ca", "Ra ca", "Thời lượng (phút)", "Trạng thái", "PPE cuối"])
        for r in records:
            checks = r.get("checks", [])
            ppe = checks[-1].get("result", "—") if checks else "—"
            writer.writerow([
                r.get("worker_code"), r.get("worker_name"), r.get("department") or "—",
                r.get("work_date"), fmt_datetime(r.get("check_in")), fmt_datetime(r.get("check_out")),
                r.get("work_duration_minutes") if r.get("work_duration_minutes") is not None else "—",
                r.get("status"), ppe,
            ])
        st.download_button(
            label="Xuất CSV trang hiện tại",
            data=buf.getvalue().encode("utf-8-sig"),
            file_name=f"lich_su_cham_cong_{from_d}_{to_d}.csv",
            mime="text/csv",
        )
    else:
        st.info("Không có dữ liệu chấm công trong khoảng thời gian này.")


# ══════════════════════════════════════════════
# ADMIN: ACCOUNTS, DEPARTMENTS & AREAS, SETTINGS, AUDIT LOGS
# ══════════════════════════════════════════════

def render_account_management(token: str, current_admin: dict) -> None:
    st.subheader("Quản lý Tài khoản & Phân quyền (ADMIN / HR)")
    dept_names, _ = _load_dept_and_area_names(token)
    scope_choices = ["ALL"] + dept_names

    with st.expander("Tạo tài khoản mới (ADMIN hoặc HR)", expanded=False):
        with st.form("create_acc_form"):
            c1, c2 = st.columns(2)
            with c1:
                u_name = st.text_input("Tên đăng nhập *", placeholder="VD: hr_xaydung")
                u_pass = st.text_input("Mật khẩu *", type="password", placeholder="Tối thiểu 6 ký tự")
                u_full = st.text_input("Họ và tên *", placeholder="Nguyễn Thị Hoa")
            with c2:
                u_role = st.selectbox("Vai trò *", ["HR", "ADMIN"], index=0)
                u_dept = st.selectbox("Phạm vi phòng ban (department_scope)", scope_choices, index=0)
                u_email = st.text_input("Email", placeholder="hr@company.vn")
                u_phone = st.text_input("Số điện thoại", placeholder="0901234567")

            if st.form_submit_button("Tạo tài khoản", type="primary", use_container_width=True):
                if not u_name.strip() or not u_pass.strip() or not u_full.strip():
                    st.error("Vui lòng điền đủ Tên đăng nhập, Mật khẩu và Họ tên.")
                elif len(u_pass.strip()) < 6:
                    st.error("Mật khẩu phải tối thiểu 6 ký tự.")
                else:
                    payload = {
                        "username": u_name.strip(),
                        "password": u_pass.strip(),
                        "full_name": u_full.strip(),
                        "role": u_role,
                        "status": "ACTIVE",
                        "department_scope": "ALL" if u_role == "ADMIN" else (u_dept or "ALL"),
                        "email": u_email.strip() if u_email else None,
                        "phone": u_phone.strip() if u_phone else None,
                    }
                    ok, _, msg = create_account(payload, token)
                    if ok:
                        st.success(f"Đã tạo tài khoản '{u_name.strip()}' ({u_role}).")
                        st.rerun()
                    else:
                        st.error(msg)

    acc_ok, acc_data, acc_msg = get_accounts_list(token)
    if not acc_ok or not acc_data:
        st.error(f"Lỗi tải danh sách tài khoản: {acc_msg}")
        return

    users = acc_data.get("data", [])
    st.info(f"Tổng số tài khoản: **{len(users)}**")

    col_w = [1.2, 1.8, 0.9, 1.2, 1.4, 1.2, 1.8]
    hd = st.columns(col_w)
    for c, h in zip(hd, ["Username", "Họ tên", "Vai trò", "Trạng thái", "Phạm vi", "SĐT", "Thao tác"]):
        c.markdown(f"<span class='sw-table-head'>{h}</span>", unsafe_allow_html=True)
    st.markdown("<hr style='margin:4px 0 6px;border-color:#1e293b;'>", unsafe_allow_html=True)

    for u in users:
        uid = u["id"]
        row = st.columns(col_w)
        row[0].markdown(f"**@{u.get('username')}**")
        row[1].markdown(u.get("full_name"))
        role_cls = "badge-info" if u.get("role") == "ADMIN" else "badge-ok"
        row[2].markdown(f"<span class='sw-badge {role_cls}'>{u.get('role')}</span>", unsafe_allow_html=True)
        row[3].markdown(status_badge_html(u.get("status", "ACTIVE")), unsafe_allow_html=True)
        row[4].markdown(f"`{u.get('department_scope') or 'ALL'}`")
        row[5].markdown(u.get("phone") or "—")

        with row[6]:
            b1, b2, b3 = st.columns(3)
            with b1:
                if st.button("Sửa", key=f"edt_acc_{uid}"):
                    st.session_state[f"exp_acc_{uid}"] = not st.session_state.get(f"exp_acc_{uid}", False)
                    st.rerun()
            with b2:
                cur_st = u.get("status", "ACTIVE")
                target_st = "LOCKED" if cur_st == "ACTIVE" else "ACTIVE"
                lbl_st = "Khóa" if cur_st == "ACTIVE" else "Mở"
                if st.button(lbl_st, key=f"lock_{uid}"):
                    if uid == current_admin.get("id"):
                        st.error("Không thể tự khóa chính mình.")
                    else:
                        up_ok, _, up_msg = update_account(uid, {"status": target_st}, token)
                        if up_ok:
                            st.rerun()
                        else:
                            st.error(up_msg)
            with b3:
                if st.button("Xóa", key=f"del_acc_{uid}"):
                    st.session_state[f"del_acc_confirm_{uid}"] = True
                    st.rerun()

        if st.session_state.get(f"exp_acc_{uid}"):
            with st.expander(f"Cập nhật tài khoản @{u.get('username')}", expanded=True):
                with st.form(f"form_upd_acc_{uid}"):
                    ec1, ec2 = st.columns(2)
                    with ec1:
                        e_full = st.text_input("Họ tên", value=u.get("full_name") or "")
                        e_role = st.selectbox("Vai trò", ["HR", "ADMIN"], index=0 if u.get("role") == "HR" else 1)
                        e_new_pw = st.text_input("Mật khẩu mới (bỏ trống nếu giữ nguyên)", type="password")
                    with ec2:
                        cur_sc = u.get("department_scope") or "ALL"
                        opts_sc = list(scope_choices)
                        if cur_sc not in opts_sc:
                            opts_sc.append(cur_sc)
                        e_scope = st.selectbox("Phạm vi phòng ban", opts_sc, index=opts_sc.index(cur_sc))
                        e_phone = st.text_input("Số điện thoại", value=u.get("phone") or "")
                        e_email = st.text_input("Email", value=u.get("email") or "")

                    if st.form_submit_button("Lưu thay đổi", type="primary"):
                        upd = {
                            "full_name": e_full.strip(),
                            "role": e_role,
                            "department_scope": "ALL" if e_role == "ADMIN" else e_scope,
                            "phone": e_phone.strip() if e_phone else None,
                            "email": e_email.strip() if e_email else None,
                        }
                        if e_new_pw.strip():
                            if len(e_new_pw.strip()) < 6:
                                st.error("Mật khẩu mới phải tối thiểu 6 ký tự.")
                                st.stop()
                            upd["password"] = e_new_pw.strip()
                        ok_u, _, msg_u = update_account(uid, upd, token)
                        if ok_u:
                            st.success("Đã cập nhật tài khoản.")
                            st.session_state.pop(f"exp_acc_{uid}", None)
                            st.rerun()
                        else:
                            st.error(msg_u)

        if st.session_state.get(f"del_acc_confirm_{uid}"):
            st.warning(f"Xác nhận xóa tài khoản **@{u.get('username')}**?")
            dc1, dc2 = st.columns(2)
            with dc1:
                if st.button("Đồng ý xóa", key=f"yes_del_acc_{uid}", type="primary"):
                    del_ok, _, del_msg = delete_account(uid, token)
                    if del_ok:
                        st.session_state.pop(f"del_acc_confirm_{uid}", None)
                        st.rerun()
                    else:
                        st.error(del_msg)
            with dc2:
                if st.button("Hủy", key=f"no_del_acc_{uid}"):
                    st.session_state.pop(f"del_acc_confirm_{uid}", None)
                    st.rerun()

        st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>", unsafe_allow_html=True)


def render_departments_and_areas(token: str) -> None:
    st.subheader("Quản lý Phòng ban & Khu vực Làm việc")
    tab_dept, tab_area = st.tabs(["Phòng ban", "Khu vực Làm việc"])

    with tab_dept:
        with st.expander("Thêm Phòng ban mới", expanded=False):
            with st.form("create_dept_form"):
                d1, d2 = st.columns(2)
                with d1:
                    d_code = st.text_input("Mã phòng ban *", placeholder="VD: XD")
                    d_name = st.text_input("Tên phòng ban *", placeholder="Khối Thi công Xây dựng")
                with d2:
                    d_mgr = st.text_input("Trưởng phòng")
                    d_desc = st.text_input("Mô tả")
                if st.form_submit_button("Thêm phòng ban", type="primary"):
                    if not d_code.strip() or not d_name.strip():
                        st.error("Vui lòng nhập Mã và Tên phòng ban.")
                    else:
                        ok, _, msg = create_department(
                            {
                                "code": d_code.strip().upper(),
                                "name": d_name.strip(),
                                "manager_name": d_mgr.strip() if d_mgr else None,
                                "description": d_desc.strip() if d_desc else None,
                            },
                            token,
                        )
                        if ok:
                            st.success("Đã thêm phòng ban.")
                            st.rerun()
                        else:
                            st.error(msg)

        d_ok, d_data, _ = get_departments_list(token)
        if d_ok and d_data:
            for d in d_data.get("data", []):
                did = d["id"]
                col = st.columns([1.2, 2.4, 1.8, 2.2, 1.4])
                col[0].markdown(f"**{d.get('code')}**")
                col[1].markdown(d.get("name"))
                col[2].markdown(d.get("manager_name") or "—")
                col[3].markdown(d.get("description") or "—")
                with col[4]:
                    b1, b2 = st.columns(2)
                    with b1:
                        if st.button("Sửa", key=f"edt_dept_{did}"):
                            st.session_state[f"exp_dept_{did}"] = not st.session_state.get(f"exp_dept_{did}", False)
                            st.rerun()
                    with b2:
                        if st.button("Xóa", key=f"del_dept_{did}"):
                            delete_department(did, token)
                            st.rerun()
                if st.session_state.get(f"exp_dept_{did}"):
                    with st.form(f"form_upd_dept_{did}"):
                        u_name = st.text_input("Tên phòng ban", value=d.get("name") or "")
                        u_mgr = st.text_input("Trưởng phòng", value=d.get("manager_name") or "")
                        u_desc = st.text_input("Mô tả", value=d.get("description") or "")
                        if st.form_submit_button("Lưu", type="primary"):
                            ok_u, _, msg_u = update_department(did, {"name": u_name.strip(), "manager_name": u_mgr.strip() or None, "description": u_desc.strip() or None}, token)
                            if ok_u:
                                st.session_state.pop(f"exp_dept_{did}", None)
                                st.rerun()
                            else:
                                st.error(msg_u)
                st.markdown("<hr style='margin:2px 0;border-color:#1e293b;'>", unsafe_allow_html=True)

    with tab_area:
        with st.expander("Thêm Khu vực làm việc mới", expanded=False):
            with st.form("create_area_form"):
                a1, a2 = st.columns(2)
                with a1:
                    a_code = st.text_input("Mã khu vực *", placeholder="VD: KV-D")
                    a_name = st.text_input("Tên khu vực *", placeholder="Tầng cao tháp A")
                with a2:
                    a_risk = st.selectbox("Mức rủi ro", ["LOW", "MEDIUM", "HIGH"], index=1)
                    a_desc = st.text_input("Mô tả yêu cầu an toàn PPE")
                if st.form_submit_button("Thêm khu vực", type="primary"):
                    if not a_code.strip() or not a_name.strip():
                        st.error("Vui lòng nhập Mã và Tên khu vực.")
                    else:
                        ok, _, msg = create_work_area(
                            {
                                "code": a_code.strip().upper(),
                                "name": a_name.strip(),
                                "risk_level": a_risk,
                                "description": a_desc.strip() if a_desc else None,
                            },
                            token,
                        )
                        if ok:
                            st.success("Đã thêm khu vực.")
                            st.rerun()
                        else:
                            st.error(msg)

        a_ok, a_data, _ = get_work_areas_list(token)
        if a_ok and a_data:
            r_map = {"HIGH": ("badge-danger", "Cao"), "MEDIUM": ("badge-warn", "Trung bình"), "LOW": ("badge-ok", "Thấp")}
            for a in a_data.get("data", []):
                aid = a["id"]
                col = st.columns([1.2, 2.4, 1.3, 2.5, 1.4])
                col[0].markdown(f"**{a.get('code')}**")
                col[1].markdown(a.get("name"))
                r_cls, r_lbl = r_map.get(a.get("risk_level"), ("badge-muted", a.get("risk_level")))
                col[2].markdown(f"<span class='sw-badge {r_cls}'>{r_lbl}</span>", unsafe_allow_html=True)
                col[3].markdown(a.get("description") or "—")
                with col[4]:
                    b1, b2 = st.columns(2)
                    with b1:
                        if st.button("Sửa", key=f"edt_area_{aid}"):
                            st.session_state[f"exp_area_{aid}"] = not st.session_state.get(f"exp_area_{aid}", False)
                            st.rerun()
                    with b2:
                        if st.button("Xóa", key=f"del_area_{aid}"):
                            delete_work_area(aid, token)
                            st.rerun()
                if st.session_state.get(f"exp_area_{aid}"):
                    with st.form(f"form_upd_area_{aid}"):
                        ua_name = st.text_input("Tên khu vực", value=a.get("name") or "")
                        risk_opts = ["LOW", "MEDIUM", "HIGH"]
                        cur_r = a.get("risk_level", "MEDIUM")
                        ua_risk = st.selectbox("Mức rủi ro", risk_opts, index=risk_opts.index(cur_r) if cur_r in risk_opts else 1)
                        ua_desc = st.text_input("Mô tả", value=a.get("description") or "")
                        if st.form_submit_button("Lưu", type="primary"):
                            ok_u, _, msg_u = update_work_area(aid, {"name": ua_name.strip(), "risk_level": ua_risk, "description": ua_desc.strip() or None}, token)
                            if ok_u:
                                st.session_state.pop(f"exp_area_{aid}", None)
                                st.rerun()
                            else:
                                st.error(msg_u)
                st.markdown("<hr style='margin:2px 0;border-color:#1e293b;'>", unsafe_allow_html=True)


def render_system_settings_view(token: str) -> None:
    st.subheader("Cấu hình Hệ thống & Trạng thái AI")

    ok, res, msg = get_system_settings(token)
    if not ok or not res:
        st.error(f"Lỗi tải cấu hình: {msg}")
        return

    s_map = {s["key"]: s["value"] for s in res.get("data", [])}

    with st.form("settings_form"):
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("#### Ca làm việc & Nghỉ trưa")
            work_start = st.text_input("Giờ bắt đầu làm (HH:MM)", value=s_map.get("work_start_time", "08:00"))
            work_end = st.text_input("Giờ kết thúc ca (HH:MM)", value=s_map.get("work_end_time", "17:00"))
            lunch_start = st.text_input("Giờ bắt đầu nghỉ trưa (HH:MM)", value=s_map.get("lunch_break_start", "12:00"))
            lunch_end = st.text_input("Giờ kết thúc nghỉ trưa (HH:MM)", value=s_map.get("lunch_break_end", "13:00"))
        with c2:
            st.markdown("#### Chấm công & Chống quét trùng Kiosk")
            grace = st.text_input("Thời gian trễ cho phép (phút)", value=s_map.get("late_grace_period_mins", "15"))
            cooldown = st.text_input("Cooldown chống spam quét lặp tại Kiosk (giây)", value=s_map.get("capture_cooldown_seconds", "5"))

        if st.form_submit_button("Lưu cấu hình", type="primary", use_container_width=True):
            payload = {
                "work_start_time": work_start.strip(),
                "work_end_time": work_end.strip(),
                "lunch_break_start": lunch_start.strip(),
                "lunch_break_end": lunch_end.strip(),
                "late_grace_period_mins": grace.strip(),
                "capture_cooldown_seconds": cooldown.strip(),
            }
            up_ok, _, up_msg = update_system_settings(payload, token)
            if up_ok:
                st.success("Đã cập nhật cấu hình hệ thống.")
                st.rerun()
            else:
                st.error(up_msg)

    st.divider()
    st.markdown("#### Trạng thái Mô-đun AI")
    ppe_ok, ppe_info, _ = get_ppe_model_info()
    if ppe_ok and ppe_info:
        st.write(f"- **YOLOv11 PPE:** `{ppe_info.get('model_path')}` — Loaded: `{ppe_info.get('loaded')}` | Classes: `{ppe_info.get('class_names')}`")
    st.write("- **ArcFace (Face Recognition):** Chưa tích hợp (Phase 2 — đang sử dụng quy trình thu thập chuẩn bị 3 góc ở HR).")
    st.write("- **MiniFASNet (Anti-Spoofing):** Chưa tích hợp (Phase 2).")


def render_audit_logs_view(token: str) -> None:
    st.subheader("Nhật ký Hoạt động & Bảo mật (Audit Logs)")

    c1, c2, c3 = st.columns([2, 1.2, 1])
    with c1:
        flt_action = st.text_input("Lọc theo hành động", placeholder="VD: LOGIN, REGISTER_WORKER, PREPARE_FACE...", key="audit_flt")
    with c2:
        flt_role = st.selectbox("Lọc theo vai trò", ["ALL", "ADMIN", "HR"], key="audit_role")
    with c3:
        page_num = st.number_input("Trang", min_value=1, value=1, step=1, key="audit_page")

    page_size = 25
    skip = (int(page_num) - 1) * page_size
    ok, res, msg = get_audit_logs(
        token,
        action=flt_action.strip() if flt_action.strip() else None,
        role=None if flt_role == "ALL" else flt_role,
        skip=skip,
        limit=page_size,
    )
    if not ok or not res:
        st.error(f"Lỗi tải nhật ký: {msg}")
        return

    logs = res.get("data", [])
    st.info(f"Tổng số bản ghi phù hợp: **{res.get('total', len(logs))}** (Trang {page_num}).")
    if not logs:
        st.info("Chưa có bản ghi nhật ký nào.")
        return

    df = pd.DataFrame(
        [
            {
                "Thời gian": fmt_datetime(l.get("created_at")),
                "Người thực hiện": f"@{l.get('username')}",
                "Vai trò": l.get("role"),
                "Hành động": l.get("action"),
                "Đối tượng": f"{l.get('target_type') or '—'}:{l.get('target_id') or ''}",
                "Chi tiết": l.get("details") or "—",
                "IP": l.get("ip_address") or "—",
            }
            for l in logs
        ]
    )
    st.dataframe(df, use_container_width=True, hide_index=True)


def render_user_profile(user: dict, token: str) -> None:
    st.subheader("Thông tin Tài khoản Cá nhân")
    c1, c2 = st.columns(2)
    with c1:
        st.text_input("Tên đăng nhập", value=user.get("username"), disabled=True)
        st.text_input("Họ và tên", value=user.get("full_name"), disabled=True)
    with c2:
        st.text_input("Vai trò", value=user.get("role"), disabled=True)
        st.text_input("Phạm vi quản lý", value=user.get("department_scope") or "ALL", disabled=True)

    st.divider()
    st.markdown("#### Đổi mật khẩu")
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
                    st.success("Đổi mật khẩu thành công. Vui lòng đăng nhập lại.")
                    do_logout()
                else:
                    st.error(msg)
