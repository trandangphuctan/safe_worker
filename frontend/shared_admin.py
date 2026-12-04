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
    delete_face_scan,
    delete_work_area,
    download_attendance_report,
    download_face_scan_model,
    get_accounts_list,
    get_admin_dashboard_metrics,
    get_attendance_history,
    get_attendance_reports,
    get_audit_logs,
    get_departments_list,
    get_face_consent,
    get_face_logs,
    get_face_scan_capabilities,
    get_face_scan_technical_logs,
    get_gate_passes,
    get_hr_dashboard_metrics,
    get_late_workers,
    get_latest_face_scan,
    get_ppe_logs,
    get_ppe_model_info,
    get_system_settings,
    get_today_attendance,
    get_unmarked_workers,
    get_work_areas_list,
    get_worker_detail,
    get_workers_list,
    grant_face_consent,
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

from frontend.face_scan_component import render_face_scan_3d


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
    "SCANNING": "Đang quét 3D",
    "SCAN_COMPLETED": "Đã quét xong",
    "PROCESSING": "Đang xử lý",
    "REGISTERED": "Đã đăng ký",
    "WAITING_FOR_MODEL": "Chờ model ArcFace",
    "REGISTRATION_FAILED": "Đăng ký thất bại",
    "REGISTERING": "Đã thu thập (legacy, chờ ArcFace)",
}

# Thứ tự hiển thị trong bộ lọc trạng thái khuôn mặt
FACE_STATUS_FILTER_OPTIONS = [
    "ALL",
    "NOT_REGISTERED",
    "SCANNING",
    "SCAN_COMPLETED",
    "PROCESSING",
    "REGISTERED",
    "WAITING_FOR_MODEL",
    "REGISTRATION_FAILED",
]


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
        "SCANNING": ("badge-info", "Đang quét 3D"),
        "SCAN_COMPLETED": ("badge-info", "Đã quét xong"),
        "PROCESSING": ("badge-info", "Đang xử lý"),
        "WAITING_FOR_MODEL": ("badge-warn", "Chờ model ArcFace"),
        "NOT_REGISTERED": ("badge-warn", "Chưa đăng ký"),
        "REGISTRATION_FAILED": ("badge-danger", "Đăng ký lỗi"),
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

    /* ── Wizard đăng ký công nhân ── */
    .sw-steps {
        display: flex; align-items: center; gap: 12px;
        background: #0f172a; border: 1px solid #1e293b; border-radius: 12px;
        padding: 14px 18px; margin-bottom: 18px;
    }
    .sw-step { display: flex; align-items: center; gap: 9px; flex: 0 0 auto; }
    .sw-step-num {
        width: 30px; height: 30px; border-radius: 50%;
        display: flex; align-items: center; justify-content: center;
        font-size: 12.5px; font-weight: 800;
        background: rgba(148,163,184,.12); color: #94a3b8;
        border: 1px solid rgba(148,163,184,.25);
        flex: 0 0 auto;
    }
    .sw-step-lbl { font-size: 12px; font-weight: 600; color: #64748b; white-space: nowrap; }
    .sw-step.active .sw-step-num {
        background: rgba(34,211,238,.16); color: #22d3ee;
        border-color: rgba(34,211,238,.55); box-shadow: 0 0 14px rgba(34,211,238,.25);
    }
    .sw-step.active .sw-step-lbl { color: #f1f5f9; }
    .sw-step.done .sw-step-num {
        background: rgba(16,185,129,.16); color: #34d399; border-color: rgba(16,185,129,.5);
    }
    .sw-step.done .sw-step-lbl { color: #a7f3d0; }
    .sw-step-line { flex: 1 1 auto; height: 2px; border-radius: 2px; background: #1e293b; min-width: 24px; }
    .sw-step-line.done { background: linear-gradient(90deg, #059669, #22d3ee); }

    .sw-summary {
        display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
        gap: 14px; background: #0f172a; border: 1px solid #1e293b;
        border-radius: 12px; padding: 14px 16px; margin: 6px 0 14px;
    }
    .sw-summary > div { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
    .sw-summary .k {
        font-size: 10px; font-weight: 700; letter-spacing: .06em;
        text-transform: uppercase; color: #64748b;
    }
    .sw-summary .v {
        font-size: 13.5px; font-weight: 600; color: #e2e8f0;
        white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .sw-summary .v.ok { color: #34d399; }

    .sw-success {
        text-align: center; padding: 26px 18px 22px; margin-bottom: 16px;
        border-radius: 16px; border: 1px solid rgba(16,185,129,.35);
        background: radial-gradient(120% 120% at 50% 0%, rgba(16,185,129,.14) 0%, rgba(15,23,42,.6) 60%);
    }
    .sw-success-ico {
        width: 52px; height: 52px; margin: 0 auto 12px; border-radius: 50%;
        display: flex; align-items: center; justify-content: center;
        font-size: 24px; font-weight: 700; color: #052e21;
        background: linear-gradient(135deg, #34d399, #10b981);
        box-shadow: 0 0 26px rgba(16,185,129,.45);
    }
    .sw-success-t {
        font-size: 18px; font-weight: 800; letter-spacing: .04em; color: #f0fdf4;
    }
    .sw-success-s { font-size: 12.5px; color: #94a3b8; margin-top: 6px; }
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

def _render_attendance_table(records: list, show_department: bool = True) -> None:
    if show_department:
        col_w = [1.0, 1.8, 1.3, 1.2, 1.2, 1.2, 0.9, 1.1, 1.0]
        headers = ["Mã CN", "Họ tên", "Phòng ban", "Ngày", "Vào ca", "Ra ca", "Thời lượng", "Trạng thái", "PPE cuối"]
    else:
        col_w = [1.0, 2.0, 1.2, 1.2, 1.2, 0.9, 1.1, 1.0]
        headers = ["Mã CN", "Họ tên", "Ngày", "Vào ca", "Ra ca", "Thời lượng", "Trạng thái", "PPE cuối"]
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
        idx = 2
        if show_department:
            row[idx].markdown(r.get("department") or "—")
            idx += 1
        row[idx].markdown(fmt_date(r.get("work_date")))
        row[idx + 1].markdown(fmt_datetime(r.get("check_in")))
        row[idx + 2].markdown(fmt_datetime(r.get("check_out")))
        row[idx + 3].markdown(fmt_duration(r.get("work_duration_minutes")))
        st_cls, st_txt = status_map.get(r.get("status", ""), ("badge-muted", r.get("status", "—")))
        row[idx + 4].markdown(f"<span class='sw-badge {st_cls}'>{st_txt}</span>", unsafe_allow_html=True)
        checks = r.get("checks", [])
        if checks:
            row[idx + 5].markdown(ppe_badge_html(checks[-1].get("result", "UNKNOWN")), unsafe_allow_html=True)
        else:
            row[idx + 5].markdown("—")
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


def render_face_id_technical_view(token: str) -> None:
    """
    Trang KỸ THUẬT (chỉ ADMIN): thông số pipeline Face ID mà giao diện nghiệp vụ HR đã ẩn.
    Không hiển thị vector embedding hay đường dẫn ảnh sinh trắc.
    """
    st.subheader("Face ID — Nhật ký kỹ thuật")
    st.caption(
        "Trang dành cho quản trị viên: số đỉnh/tam giác của mô hình ước lượng, số embedding, "
        "phiên bản model và trạng thái ArcFace. Không hiển thị trong nghiệp vụ HR."
    )

    ok_cap, cap, _ = get_face_scan_capabilities(token)
    if ok_cap and cap:
        arc = cap.get("arcface", {})
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("ArcFace", "Sẵn sàng" if arc.get("available") else "Chưa có weights")
        c2.metric("Model version", arc.get("model_version") or "—")
        c3.metric("Embedding dim", arc.get("embedding_dim") or "—")
        c4.metric("Depth thật", "Có" if cap.get("depth_supported") else "Không (RGB ước lượng)")
        if not arc.get("available") and arc.get("error"):
            st.warning(arc["error"])

    limit = st.slider("Số phiên gần nhất", 10, 200, 50, step=10, key="tech_scan_limit")
    ok, data, msg = get_face_scan_technical_logs(token, limit=int(limit))
    if not ok or not data:
        st.error(f"Không tải được nhật ký kỹ thuật: {msg}")
        return

    rows = data.get("data") or []
    if not rows:
        st.info("Chưa có phiên quét khuôn mặt nào.")
        return

    df = pd.DataFrame(
        [
            {
                "Thời gian": fmt_datetime(r.get("started_at")),
                "Mã CN": r.get("worker_code"),
                "Họ tên": r.get("worker_name"),
                "Trạng thái": r.get("status"),
                "Loại mô hình": r.get("scan_type"),
                "Đỉnh": r.get("vertex_count"),
                "Tam giác": r.get("triangle_count"),
                "Landmark": r.get("landmark_count"),
                "Frame nhận/từ chối": f"{r.get('frames_accepted')}/{r.get('frames_rejected')}",
                "ArcFace": r.get("arcface_status"),
                "Model version": r.get("arcface_model_version") or "—",
                "Embedding": r.get("embeddings_created"),
                "Kết quả": r.get("resulting_face_status"),
            }
            for r in rows
        ]
    )
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.markdown("#### Tải mô hình 3D (ước lượng)")
    st.caption("Mô hình dựng từ landmark MediaPipe trên webcam RGB — không phải dữ liệu depth thật.")
    sel = st.selectbox(
        "Chọn phiên quét",
        options=[f"{r['worker_code']} · {r['started_at']} · {r['scan_id'][:8]}" for r in rows],
        key="tech_scan_pick",
    )
    if sel:
        idx = [f"{r['worker_code']} · {r['started_at']} · {r['scan_id'][:8]}" for r in rows].index(sel)
        row = rows[idx]
        fmt_map = {"GLB": "glb", "OBJ": "obj", "PLY": "ply"}
        cols = st.columns(3)
        for col, (fmt, ext) in zip(cols, fmt_map.items()):
            with col:
                cache_key = f"_tech_model_{row['scan_id']}_{ext}"
                if st.button(f"Lấy {fmt}", key=f"tech_fetch_{row['scan_id']}_{ext}", use_container_width=True):
                    ok_d, blob, msg_d = download_face_scan_model(
                        row["worker_id"], row["scan_id"], token, ext
                    )
                    if ok_d and blob:
                        st.session_state[cache_key] = blob
                    else:
                        st.error(msg_d)
                if st.session_state.get(cache_key):
                    st.download_button(
                        f"⬇ Lưu {fmt}",
                        data=st.session_state[cache_key],
                        file_name=f"{row['worker_code']}_{row['scan_id'][:8]}.{ext}",
                        mime="application/octet-stream",
                        key=f"tech_dl_{row['scan_id']}_{ext}",
                        use_container_width=True,
                    )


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

    st.markdown(
        f"""
    <div class="sw-section-bar" style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:12px;">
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
                            "SĐT": w.get("phone") or "—",
                        }
                        for w in ulist
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.success("Tất cả công nhân đều đã CHECK IN hôm nay.")

    with tab_late:
        l_ok, l_data, _ = get_late_workers(token)
        if l_ok and l_data and l_data.get("data"):
            _render_attendance_table(l_data["data"], show_department=False)
        else:
            st.success("Không có lượt đi trễ nào trong ngày hôm nay.")


def _scan_event_once(worker_id: int, val: dict) -> bool:
    """Chỉ xử lý mỗi sự kiện của component đúng một lần (component trả lại value mỗi rerun)."""
    if not isinstance(val, dict) or not val.get("event"):
        return False
    key = f"_scan_evt_{worker_id}_{val.get('scan_id') or 'x'}_{val['event']}"
    if st.session_state.get(key):
        return False
    st.session_state[key] = True
    return True


def _render_consent_gate(token: str, worker: dict) -> bool:
    """Cổng đồng ý thu thập dữ liệu sinh trắc học. Trả True nếu đã có consent."""
    ok, res, _ = get_face_consent(worker["id"], token)
    if ok and res and res.get("consent_granted"):
        st.caption(
            f"Đã có đồng ý thu thập dữ liệu khuôn mặt (ghi nhận bởi @{res.get('granted_by')} · "
            f"{fmt_datetime(res.get('granted_at'))})."
        )
        return True

    with st.container(border=True):
        st.markdown("**Đồng ý thu thập dữ liệu khuôn mặt**")
        st.caption(
            "HR giải thích mục đích (chấm công và kiểm tra PPE) và xác nhận công nhân đồng ý "
            "trước khi đăng ký khuôn mặt."
        )
        ack = st.checkbox(
            f"Công nhân {worker.get('full_name')} ({worker.get('worker_code')}) đã đồng ý.",
            key=f"consent_ack_{worker['id']}",
        )
        if st.button("Ghi nhận đồng ý", key=f"btn_consent_{worker['id']}", disabled=not ack, type="primary"):
            ok_c, _, msg_c = grant_face_consent(worker["id"], token, notes="Xác nhận tại HR Portal")
            if ok_c:
                st.rerun()
            else:
                st.error(msg_c)
    st.info("Cần ghi nhận đồng ý trước khi bắt đầu đăng ký khuôn mặt.")
    return False


def _render_face_id_panel(
    token: str,
    worker: dict,
    *,
    is_reregister: bool,
    context: str,
    on_confirmed=None,
    on_cancelled=None,
) -> None:
    """
    Bước 2 — Đăng ký Face ID.

    Chỉ hiển thị thông tin nghiệp vụ. Toàn bộ thông số kỹ thuật (landmark, embedding,
    model version, scan id…) nằm trong log nội bộ và trang kỹ thuật của ADMIN.
    """
    if not _render_consent_gate(token, worker):
        return

    if is_reregister:
        st.caption(
            "Đăng ký lại sẽ thay thế dữ liệu khuôn mặt cũ **chỉ khi** quá trình mới thành công."
        )

    val = render_face_scan_3d(
        token=token,
        worker_id=worker["id"],
        worker_code=worker.get("worker_code") or "",
        worker_name=worker.get("full_name") or "",
        is_reregister=is_reregister,
        key=f"face_id_{context}_{worker['id']}",
    )

    if _scan_event_once(worker["id"], val):
        if val["event"] == "scan_confirmed" and on_confirmed:
            on_confirmed(val)
            return
        if val["event"] == "scan_cancelled" and on_cancelled:
            on_cancelled()
            return


# ══════════════════════════════════════════════
# WIZARD ĐĂNG KÝ CÔNG NHÂN (3 bước)
# ══════════════════════════════════════════════

_WIZARD_STEPS = [
    ("1", "Thông tin công nhân"),
    ("2", "Đăng ký khuôn mặt"),
    ("3", "Hoàn tất"),
]


def _wizard_state() -> dict:
    if "reg_wizard" not in st.session_state:
        st.session_state["reg_wizard"] = {"step": 1, "worker": None, "result": None}
    return st.session_state["reg_wizard"]


def _wizard_reset() -> None:
    st.session_state.pop("reg_wizard", None)


def _render_step_indicator(step: int) -> None:
    """Thanh 3 bước: Thông tin → Face ID → Hoàn tất."""
    cells = []
    for idx, (num, label) in enumerate(_WIZARD_STEPS, start=1):
        if idx < step:
            state = "done"
            mark = "✓"
        elif idx == step:
            state = "active"
            mark = num
        else:
            state = "todo"
            mark = num
        cells.append(
            f"<div class='sw-step {state}'>"
            f"<div class='sw-step-num'>{mark}</div>"
            f"<div class='sw-step-lbl'>{label}</div>"
            f"</div>"
        )
        if idx < len(_WIZARD_STEPS):
            cls = "done" if idx < step else "todo"
            cells.append(f"<div class='sw-step-line {cls}'></div>")
    st.markdown(f"<div class='sw-steps'>{''.join(cells)}</div>", unsafe_allow_html=True)


def _render_wizard_step1(token: str, hr_scope: Optional[str]) -> None:
    st.markdown("#### Thông tin công nhân")
    st.caption("Điền thông tin hồ sơ. Sau khi lưu, hệ thống chuyển ngay sang đăng ký khuôn mặt.")

    with st.form("reg_worker_form"):
        f_c1, f_c2 = st.columns(2)
        with f_c1:
            w_code = st.text_input("Mã công nhân *", placeholder="VD: CN002")
            w_name = st.text_input("Họ và tên *", placeholder="Nguyễn Văn B")
            w_dob = st.date_input(
                "Ngày sinh *",
                value=None,
                min_value=date(1950, 1, 1),
                max_value=date(date.today().year - 18, date.today().month, date.today().day),
                format="DD/MM/YYYY",
                help="Công nhân phải đủ 18 tuổi",
            )
            w_gender = st.selectbox("Giới tính", ["", "Nam", "Nữ", "Khác"])
        with f_c2:
            w_phone = st.text_input("Số điện thoại", placeholder="0901234567")
            w_hire = st.date_input("Ngày vào làm", value=date.today(), format="DD/MM/YYYY")
            w_st = st.selectbox(
                "Trạng thái làm việc",
                ["ACTIVE", "INACTIVE", "SUSPENDED"],
                format_func=lambda x: WORKER_STATUS_LABELS.get(x, x),
            )
            st.text_input("Phòng ban", value=hr_scope or "Toàn bộ", disabled=True)

        submitted = st.form_submit_button(
            "LƯU VÀ TIẾP TỤC  →", type="primary", use_container_width=True
        )

    if not submitted:
        return

    errors: List[str] = []
    code_up = (w_code or "").strip().upper()
    if not code_up:
        errors.append("Mã công nhân là bắt buộc.")
    if not (w_name or "").strip():
        errors.append("Họ và tên là bắt buộc.")
    if not w_dob:
        errors.append("Ngày sinh là bắt buộc.")
    else:
        from datetime import date as _d
        _today = _d.today()
        _birthday_this_year = w_dob.replace(year=_today.year)
        _age = _today.year - w_dob.year - (1 if _birthday_this_year > _today else 0)
        if _age < 18:
            errors.append(f"Công nhân phải đủ 18 tuổi mới được đăng ký (hiện {_age} tuổi).")
    if w_phone and not validate_phone(w_phone):
        errors.append("Số điện thoại không đúng định dạng (VD: 0901234567).")

    if not errors:
        chk_ok, exists = check_worker_code_exists(code_up, token)
        if not chk_ok:
            errors.append("Không kiểm tra được mã công nhân. Vui lòng thử lại.")
        elif exists:
            errors.append(f"Mã công nhân “{code_up}” đã tồn tại. Vui lòng chọn mã khác.")

    if errors:
        for err in errors:
            st.error(err)
        return

    payload = {
        "worker_code": code_up,
        "full_name": w_name.strip(),
        "date_of_birth": str(w_dob) if w_dob else None,
        "gender": w_gender or None,
        "phone": w_phone.strip() if w_phone else None,
        "department": hr_scope or None,
        "work_area": None,
        "position": None,
        "hire_date": str(w_hire) if w_hire else None,
        "status": w_st,
        "face_image_base64": None,
    }
    ok_reg, res_reg, msg_reg = register_worker(payload, token)
    if ok_reg and res_reg and res_reg.get("data"):
        ws = _wizard_state()
        ws["worker"] = res_reg["data"]
        ws["step"] = 2
        st.rerun()
    else:
        st.error(msg_reg or "Không lưu được hồ sơ công nhân.")


def _render_wizard_step2(token: str) -> None:
    ws = _wizard_state()
    worker = ws.get("worker") or {}
    if not worker:
        ws["step"] = 1
        st.rerun()
        return

    # Tóm tắt hồ sơ vừa lưu
    st.markdown(
        f"<div class='sw-summary'>"
        f"<div><span class='k'>Mã công nhân</span><span class='v'>{worker.get('worker_code')}</span></div>"
        f"<div><span class='k'>Họ và tên</span><span class='v'>{worker.get('full_name')}</span></div>"
        f"<div><span class='k'>Số điện thoại</span><span class='v'>{worker.get('phone') or '—'}</span></div>"
        f"<div><span class='k'>Trạng thái</span><span class='v'>"
        f"{WORKER_STATUS_LABELS.get(worker.get('status'), worker.get('status'))}</span></div>"
        f"</div>",
        unsafe_allow_html=True,
    )

    def _on_confirmed(val: dict) -> None:
        ws["result"] = val
        ws["step"] = 3
        st.rerun()

    def _on_cancelled() -> None:
        ws["step"] = 0
        st.rerun()

    _render_face_id_panel(
        token,
        worker,
        is_reregister=False,
        context="wizard",
        on_confirmed=_on_confirmed,
        on_cancelled=_on_cancelled,
    )


def _render_wizard_step3(token: str) -> None:
    ws = _wizard_state()
    worker = ws.get("worker") or {}
    result = ws.get("result") or {}

    ok, det, _ = get_worker_detail(worker.get("id"), token)
    if ok and det:
        worker = det

    st.markdown(
        """
<div class='sw-success'>
  <div class='sw-success-ico'>✓</div>
  <div class='sw-success-t'>ĐĂNG KÝ CÔNG NHÂN THÀNH CÔNG</div>
  <div class='sw-success-s'>Hồ sơ và khuôn mặt đã được lưu vào hệ thống.</div>
</div>
""",
        unsafe_allow_html=True,
    )

    st.markdown(
        f"<div class='sw-summary'>"
        f"<div><span class='k'>Mã công nhân</span><span class='v'>{worker.get('worker_code')}</span></div>"
        f"<div><span class='k'>Họ và tên</span><span class='v'>{worker.get('full_name')}</span></div>"
        f"<div><span class='k'>Trạng thái hồ sơ</span><span class='v'>"
        f"{WORKER_STATUS_LABELS.get(worker.get('status'), worker.get('status'))}</span></div>"
        f"<div><span class='k'>Đăng ký khuôn mặt</span><span class='v ok'>Đã đăng ký</span></div>"
        f"<div><span class='k'>Thời gian đăng ký</span><span class='v'>"
        f"{fmt_datetime(worker.get('face_registered_at') or result.get('completed_at'))}</span></div>"
        f"</div>",
        unsafe_allow_html=True,
    )

    b1, b2 = st.columns(2)
    with b1:
        if st.button("HOÀN TẤT", type="primary", use_container_width=True, key="wiz_done"):
            _wizard_reset()
            st.session_state["_hr_view_pending"] = "list"
            st.session_state["_flash_success"] = (
                f"Đã đăng ký công nhân {worker.get('worker_code')} — {worker.get('full_name')}."
            )
            st.rerun()
    with b2:
        if st.button("ĐĂNG KÝ CÔNG NHÂN TIẾP THEO", use_container_width=True, key="wiz_next"):
            _wizard_reset()
            st.session_state["_hr_view_pending"] = "new"
            st.rerun()


def _render_wizard_cancelled() -> None:
    ws = _wizard_state()
    worker = ws.get("worker") or {}
    st.warning(
        f"Đã hủy đăng ký khuôn mặt cho **{worker.get('worker_code')} — {worker.get('full_name')}**. "
        "Hồ sơ công nhân vẫn được lưu và có thể đăng ký khuôn mặt lại từ danh sách."
    )
    b1, b2 = st.columns(2)
    with b1:
        if st.button("ĐĂNG KÝ KHUÔN MẶT LẠI", type="primary", use_container_width=True, key="wiz_retry"):
            ws["step"] = 2
            st.rerun()
    with b2:
        if st.button("QUAY LẠI DANH SÁCH", use_container_width=True, key="wiz_back"):
            _wizard_reset()
            st.session_state["_hr_view_pending"] = "list"
            st.rerun()


def _render_registration_wizard(token: str, hr_scope: Optional[str]) -> None:
    ws = _wizard_state()
    step = int(ws.get("step") or 1)
    _render_step_indicator(step if step in (1, 2, 3) else 1)

    if step == 1:
        _render_wizard_step1(token, hr_scope)
    elif step == 2:
        _render_wizard_step2(token)
    elif step == 3:
        _render_wizard_step3(token)
    else:
        _render_wizard_cancelled()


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
            _render_attendance_table(att_res["data"], show_department=False)
        else:
            st.info("Chưa có lịch sử chấm công trong 14 ngày qua.")

        if st.button("Đóng chi tiết", key=f"close_det_{worker_id}"):
            st.session_state.pop("hr_detail_worker_id", None)
            st.rerun()


def _render_worker_row_actions(token: str, w: dict) -> None:
    """Menu thao tác trên một dòng công nhân (nhãn nghiệp vụ rõ ràng)."""
    wid = w["id"]
    is_registered = (w.get("face_registration_status") == "REGISTERED") or bool(w.get("has_face_embedding"))
    with st.popover("Thao tác", use_container_width=True):
        # Truyền wid qua session_state (kênh đồng bộ) — query params chỉ là
        # best-effort vì st.switch_page chạy trước khi trình duyệt áp dụng params.
        if st.button("Xem hồ sơ", key=f"hr_det_{wid}", use_container_width=True):
            st.session_state["wd_target_wid"] = wid
            st.session_state["wd_target_mode"] = "detail"
            try:
                st.query_params["wid"] = str(wid)
                st.query_params["mode"] = "detail"
            except Exception:
                pass
            st.switch_page("pages/worker_detail.py")
        if st.button("Chỉnh sửa", key=f"hr_edt_{wid}", use_container_width=True):
            st.session_state["wd_target_wid"] = wid
            st.session_state["wd_target_mode"] = "edit"
            try:
                st.query_params["wid"] = str(wid)
                st.query_params["mode"] = "edit"
            except Exception:
                pass
            st.switch_page("pages/worker_detail.py")
        face_lbl = "Đăng ký lại khuôn mặt" if is_registered else "Đăng ký Face ID"
        if st.button(face_lbl, key=f"hr_scan_{wid}", use_container_width=True, type="primary"):
            st.session_state["hr_face_prep_worker_id"] = wid
            st.session_state.pop(f"_inline_scan_done_{wid}", None)
            st.rerun()
        next_st = "INACTIVE" if w.get("status") == "ACTIVE" else "ACTIVE"
        lbl = "Khóa hồ sơ" if w.get("status") == "ACTIVE" else "Mở hồ sơ"
        if st.button(lbl, key=f"hr_tgl_{wid}", use_container_width=True):
            ok_t, _, msg_t = update_worker(wid, {"status": next_st}, token)
            if ok_t:
                st.toast(f"Đã {'khóa' if next_st == 'INACTIVE' else 'mở'} hồ sơ {w.get('worker_code')}",
                         icon="✅")
                st.rerun()
            else:
                st.error(msg_t)


def render_workers_management(token: str, current_user: Optional[dict] = None, is_admin: bool = False) -> None:
    """
    Nghiệp vụ HR: danh sách công nhân + quy trình đăng ký 3 bước (thông tin → Face ID → hoàn tất).

    Giao diện chỉ hiển thị thông tin nghiệp vụ; thông số kỹ thuật (landmark, embedding,
    model version…) nằm ở trang kỹ thuật của ADMIN.
    """
    st.subheader("Quản lý Hồ sơ Công nhân")
    if is_admin:
        st.info("Nghiệp vụ quản lý hồ sơ công nhân và đăng ký khuôn mặt thuộc phân hệ HR.")
        return

    hr_scope = _effective_hr_scope(current_user)

    flash = st.session_state.pop("_flash_success", None)
    if flash:
        st.success(flash)

    options = {"list": "Danh sách công nhân", "new": "Đăng ký công nhân mới"}

    # Điều hướng "hẹn trước": các nút ở bước 3 (HOÀN TẤT / ĐĂNG KÝ TIẾP THEO) không thể
    # ghi trực tiếp st.session_state["hr_workers_view"] vì widget segmented_control đã
    # được khởi tạo trong cùng lượt chạy. Ghi vào cờ _hr_view_pending rồi áp dụng ở đây,
    # TRƯỚC khi widget được tạo.
    _pending_view = st.session_state.pop("_hr_view_pending", None)
    if _pending_view in options:
        st.session_state["hr_workers_view"] = _pending_view
    if "hr_workers_view" not in st.session_state:
        st.session_state["hr_workers_view"] = "list"
    view = st.segmented_control(
        "Chế độ xem",
        options=list(options.keys()),
        format_func=lambda k: options[k],
        key="hr_workers_view",
        label_visibility="collapsed",
    ) or "list"

    if view == "new":
        _render_registration_wizard(token, hr_scope)
        return

    # ── DANH SÁCH CÔNG NHÂN ──
    f1, f4, f5 = st.columns([2.0, 1.3, 1.5])
    with f1:
        kw = st.text_input("Tìm mã hoặc họ tên", placeholder="VD: CN001, Nguyễn...", key="hr_w_search")
    with f4:
        st_sel = st.selectbox("Trạng thái", ["ALL", "ACTIVE", "INACTIVE", "SUSPENDED"], key="hr_w_status")
    with f5:
        face_sel = st.selectbox(
            "Khuôn mặt",
            FACE_STATUS_FILTER_OPTIONS,
            format_func=lambda x: "Tất cả" if x == "ALL" else FACE_STATUS_LABELS.get(x, x),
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
        department=hr_scope,
        status=None if st_sel == "ALL" else st_sel,
        face_registration_status=None if face_sel == "ALL" else face_sel,
        search=kw.strip() if kw.strip() else None,
        skip=skip,
        limit=int(page_size),
    )
    if not w_ok or not w_data:
        st.error(f"Lỗi tải danh sách công nhân: {w_msg}")
        return

    workers = w_data.get("data", [])
    total = w_data.get("total", 0)
    st.info(f"Tổng kết quả phù hợp: **{total}** công nhân (Trang {page_num}).")

    # Panel đăng ký / đăng ký lại khuôn mặt cho công nhân đã có hồ sơ
    if st.session_state.get("hr_face_prep_worker_id"):
        _prep_wid = st.session_state["hr_face_prep_worker_id"]
        _ok_p, _det_p, _ = get_worker_detail(_prep_wid, token)
        if _ok_p and _det_p:
            _is_re = (_det_p.get("face_registration_status") == "REGISTERED") or bool(_det_p.get("has_face_embedding"))
            with st.container(border=True):
                hdr1, hdr2 = st.columns([4, 1])
                with hdr1:
                    st.markdown(
                        f"#### {'Đăng ký lại khuôn mặt' if _is_re else 'Đăng ký Face ID'} — "
                        f"`{_det_p.get('worker_code')}` {_det_p.get('full_name')}"
                    )
                with hdr2:
                    if st.button("Đóng", key=f"close_prep_{_prep_wid}", use_container_width=True):
                        st.session_state.pop("hr_face_prep_worker_id", None)
                        st.rerun()

                if st.session_state.get(f"_inline_scan_done_{_prep_wid}"):
                    st.success("Đã cập nhật khuôn mặt cho công nhân.")
                    st.session_state.pop(f"_inline_scan_done_{_prep_wid}", None)

                def _on_inline_confirmed(_val: dict, _wid: int = _prep_wid) -> None:
                    st.session_state[f"_inline_scan_done_{_wid}"] = True
                    st.session_state.pop("hr_face_prep_worker_id", None)
                    st.rerun()

                _render_face_id_panel(
                    token,
                    _det_p,
                    is_reregister=_is_re,
                    context="inline",
                    on_confirmed=_on_inline_confirmed,
                )
        else:
            st.error("Không tải được hồ sơ để đăng ký khuôn mặt.")

    # Bỏ render hr_detail_worker_id ở đây — đã chuyển sang inline per-row bên dưới

    if not workers:
        st.info("Không có công nhân nào khớp tiêu chí tìm kiếm.")
        return

    col_w = [0.6, 1.1, 2.2, 1.3, 1.6, 1.1]
    hd = st.columns(col_w)
    for col, title in zip(hd, ["Ảnh", "Mã CN", "Họ tên", "Trạng thái", "Khuôn mặt", "Thao tác"]):
        col.markdown(f"<span class='sw-table-head'>{title}</span>", unsafe_allow_html=True)
    st.markdown("<hr style='margin:4px 0 6px;border-color:#1e293b;'>", unsafe_allow_html=True)

    for w in workers:
        wid = w["id"]
        row = st.columns(col_w)
        with row[0]:
            face_img = w.get("face_image")
            if face_img and (PROJECT_ROOT / face_img).exists():
                st.image(str(PROJECT_ROOT / face_img), width=40)
            else:
                st.caption("—")
        row[1].markdown(f"`{w.get('worker_code')}`")
        row[2].markdown(f"**{w.get('full_name')}**")
        row[3].markdown(status_badge_html(w.get("status", "ACTIVE")), unsafe_allow_html=True)
        row[4].markdown(face_status_badge_html(w.get("face_registration_status")), unsafe_allow_html=True)
        with row[5]:
            _render_worker_row_actions(token, w)

        st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>", unsafe_allow_html=True)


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
        if is_admin:
            row[1].markdown(f"**{r.get('worker_name')}**  \n<small>{r.get('department') or ''}</small>", unsafe_allow_html=True)
        else:
            row[1].markdown(f"**{r.get('worker_name')}**")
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

    is_hr = bool(current_user and current_user.get("role") == "HR")
    hr_scope = _effective_hr_scope(current_user)

    if is_hr:
        f_dept = hr_scope or "ALL"
        f1, f2, f3, f5 = st.columns([1.2, 1.2, 1.5, 1.3])
        with f1:
            from_d = st.date_input("Từ ngày", value=date.today() - timedelta(days=6), format="DD/MM/YYYY", key="h_from")
        with f2:
            to_d = st.date_input("Đến ngày", value=date.today(), format="DD/MM/YYYY", key="h_to")
        with f3:
            f_code = st.text_input("Mã / Tên CN", placeholder="VD: CN001...", key="h_code")
        with f5:
            f_st = st.selectbox("Trạng thái", ["ALL", "PRESENT", "LATE", "CHECK_IN_FAILED"], key="h_st")
    else:
        dept_names, _ = _load_dept_and_area_names(token)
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
        _render_attendance_table(records, show_department=not is_hr)
        st.divider()
        buf = io.StringIO()
        writer = csv.writer(buf)
        if is_hr:
            writer.writerow(["Mã CN", "Họ tên", "Ngày làm", "Vào ca", "Ra ca", "Thời lượng (phút)", "Trạng thái", "PPE cuối"])
        else:
            writer.writerow(["Mã CN", "Họ tên", "Bộ phận", "Ngày làm", "Vào ca", "Ra ca", "Thời lượng (phút)", "Trạng thái", "PPE cuối"])
        for r in records:
            checks = r.get("checks", [])
            ppe = checks[-1].get("result", "—") if checks else "—"
            base_row = [
                r.get("worker_code"),
                r.get("worker_name"),
            ]
            if not is_hr:
                base_row.append(r.get("department") or "—")
            base_row.extend([
                r.get("work_date"), fmt_datetime(r.get("check_in")), fmt_datetime(r.get("check_out")),
                r.get("work_duration_minutes") if r.get("work_duration_minutes") is not None else "—",
                r.get("status"), ppe,
            ])
            writer.writerow(base_row)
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
