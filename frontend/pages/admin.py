"""
Trang Quản trị Admin - Safe Worker System.

Tính năng:
  - Đăng nhập / Đăng xuất (JWT, auto-restore qua Cookie)
  - Dashboard: metrics thật từ DB (công nhân, chấm công, PPE)
  - Đăng ký công nhân (st.camera_input native + form)
  - Danh sách công nhân: xem, sửa (kèm cập nhật ảnh), xóa, tìm kiếm, phân trang
  - Lịch sử chấm công: lọc theo ngày, bộ phận, mã công nhân
  - Tài khoản: xem thông tin + đổi mật khẩu
  - Hệ thống: trạng thái backend, AI models, storage
"""

import sys
from pathlib import Path

CURRENT_DIR  = Path(__file__).resolve().parent
FRONTEND_DIR = CURRENT_DIR.parent
PROJECT_ROOT = FRONTEND_DIR.parent
for _p in [str(PROJECT_ROOT), str(FRONTEND_DIR)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

import base64
import re
from datetime import datetime, date, timedelta

import streamlit as st
import streamlit.components.v1 as components

try:
    from frontend.api_client import (
        login_admin, check_backend_health, get_current_admin_info,
        change_admin_password,
        register_worker, get_workers_list, get_worker_detail,
        update_worker, delete_worker, check_worker_code_exists,
        get_today_attendance, get_attendance_history, get_attendance_stats,
    )
except ModuleNotFoundError:
    from api_client import (
        login_admin, check_backend_health, get_current_admin_info,
        change_admin_password,
        register_worker, get_workers_list, get_worker_detail,
        update_worker, delete_worker, check_worker_code_exists,
        get_today_attendance, get_attendance_history, get_attendance_stats,
    )

# ──────────────────────────────────────────────
# PAGE CONFIG & ASSETS
# ──────────────────────────────────────────────
_ASSETS_DIR   = PROJECT_ROOT / "frontend" / "assets"
_FAVICON_PATH = _ASSETS_DIR / "favicon.png"
_AVATAR_PATH  = _ASSETS_DIR / "avatar_small.png"

st.set_page_config(
    page_title="Quản trị - Safe Worker",
    page_icon=str(_FAVICON_PATH) if _FAVICON_PATH.exists() else "🛡️",
    layout="wide",
)


def _b64_file(path: Path) -> str:
    if path.exists():
        try:
            return base64.b64encode(path.read_bytes()).decode()
        except Exception:
            pass
    return ""


# ──────────────────────────────────────────────
# GLOBAL CSS
# ──────────────────────────────────────────────
st.markdown("""
<style>
    [data-testid="stSidebarNav"] { display: none !important; }

    .admin-header {
        background: linear-gradient(135deg,#0f172a 0%,#1e293b 60%,#0c4a6e 100%);
        padding:22px 28px; border-radius:14px; color:white; margin-bottom:18px;
    }
    .admin-header h1 { font-size:24px; font-weight:800; margin:0 0 2px; }
    .admin-header p  { font-size:13px; color:#93c5fd; margin:0; }

    .metric-card {
        background:#1e293b; border:1px solid #334155; border-radius:12px;
        padding:16px 20px; text-align:center;
    }
    .metric-card .val  { font-size:32px; font-weight:800; color:#38bdf8; }
    .metric-card .lbl  { font-size:12px; color:#94a3b8; margin-top:4px; }

    .success-banner {
        background:linear-gradient(135deg,#064e3b,#065f46);
        border:1px solid #10b981; border-radius:12px;
        padding:20px 24px; color:#d1fae5; margin:12px 0;
    }
    .success-banner h3 { margin:0 0 10px; font-size:17px; }
    .success-banner p  { margin:3px 0; font-size:13px; }

    .att-row {
        background:#1e293b; border:1px solid #334155;
        border-radius:9px; padding:12px 14px; margin-bottom:7px;
    }
    .badge-active   {background:#064e3b;color:#34d399;border:1px solid #10b981;
                     padding:2px 9px;border-radius:12px;font-size:11px;font-weight:700;}
    .badge-inactive {background:#1c1917;color:#a8a29e;border:1px solid #57534e;
                     padding:2px 9px;border-radius:12px;font-size:11px;font-weight:700;}
    .badge-suspended{background:#450a0a;color:#fca5a5;border:1px solid #ef4444;
                     padding:2px 9px;border-radius:12px;font-size:11px;font-weight:700;}
    .badge-pass {background:#064e3b;color:#34d399;border:1px solid #10b981;
                 padding:1px 8px;border-radius:10px;font-size:11px;font-weight:700;}
    .badge-fail {background:#450a0a;color:#fca5a5;border:1px solid #ef4444;
                 padding:1px 8px;border-radius:10px;font-size:11px;font-weight:700;}
    .badge-unk  {background:#1c1917;color:#a8a29e;border:1px solid #57534e;
                 padding:1px 8px;border-radius:10px;font-size:11px;font-weight:700;}

    .section-title { font-size:15px;font-weight:700;color:#38bdf8;margin-bottom:5px; }
    .hint-text     { font-size:12px;color:#64748b;margin-top:3px; }
</style>
""", unsafe_allow_html=True)

# ──────────────────────────────────────────────
# SESSION STATE
# ──────────────────────────────────────────────
_DEFAULTS = {
    "admin_user": None,
    "admin_token": None,
    "register_success": None,
    "_session_restored": False,
    "_logout_triggered": False,
}
for _k, _v in _DEFAULTS.items():
    if _k not in st.session_state:
        st.session_state[_k] = _v

# ──────────────────────────────────────────────
# AUTO-RESTORE SESSION (Cookie → query param → localStorage)
# ──────────────────────────────────────────────
_cookie_token = None
try:
    if hasattr(st, "context") and hasattr(st.context, "cookies"):
        _cookie_token = st.context.cookies.get("sw_admin_token")
except Exception:
    pass

_url_token     = st.query_params.get("_tk", "")
_candidate     = _cookie_token or _url_token
_token_invalid = False

if not st.session_state["admin_user"] and not st.session_state["_logout_triggered"]:
    if _candidate:
        _ok, _data, _msg = get_current_admin_info(_candidate)
        if _ok and _data:
            st.session_state["admin_token"] = _candidate
            st.session_state["admin_user"]  = _data
            if "_tk" in st.query_params:
                st.query_params.clear()
                st.rerun()
        elif "hết hạn" in _msg.lower() or "xác thực" in _msg.lower():
            _token_invalid = True

# Fallback: đọc localStorage nếu chưa restore được
if (
    not st.session_state["admin_user"]
    and not _candidate
    and not st.session_state["_session_restored"]
    and not st.session_state["_logout_triggered"]
):
    st.session_state["_session_restored"] = True
    components.html("""
    <script>
    (function(){
        try {
            let tk = localStorage.getItem('sw_admin_token');
            if(!tk && window.parent){try{tk=window.parent.localStorage.getItem('sw_admin_token');}catch(e){}}
            if(tk){
                document.cookie="sw_admin_token="+encodeURIComponent(tk)+";path=/;max-age=86400;SameSite=Lax";
                if(window.parent){
                    try{window.parent.document.cookie="sw_admin_token="+encodeURIComponent(tk)+";path=/;max-age=86400;SameSite=Lax";}catch(e){}
                }
                const url=new URL(window.parent.location.href);
                if(!url.searchParams.get('_tk')){url.searchParams.set('_tk',tk);window.parent.location.replace(url.toString());}
            }
        } catch(e){console.error("Auto-restore error:",e);}
    })();
    </script>
    """, height=0)

# Dọn token hết hạn / đăng xuất
if _token_invalid or st.session_state["_logout_triggered"]:
    st.session_state["_logout_triggered"] = False
    components.html("""
    <script>
    (function(){
        try{
            document.cookie="sw_admin_token=;path=/;expires=Thu,01 Jan 1970 00:00:00 UTC;SameSite=Lax";
            if(window.parent){
                try{window.parent.document.cookie="sw_admin_token=;path=/;expires=Thu,01 Jan 1970 00:00:00 UTC;SameSite=Lax";}catch(e){}
                try{window.parent.localStorage.removeItem('sw_admin_token');}catch(e){}
            }
            localStorage.removeItem('sw_admin_token');
            const url=new URL(window.parent.location.href);
            if(url.searchParams.has('_tk')){url.searchParams.delete('_tk');window.parent.location.replace(url.pathname);}
        }catch(e){}
    })();
    </script>
    """, height=0)


# ──────────────────────────────────────────────
# HELPERS
# ──────────────────────────────────────────────
def _token() -> str:
    return st.session_state.get("admin_token") or ""


def do_logout():
    for k in ["admin_user", "admin_token", "register_success"]:
        st.session_state[k] = None
    st.session_state["_session_restored"]  = True
    st.session_state["_logout_triggered"] = True
    st.rerun()


def fmt_date(val) -> str:
    if not val:
        return "—"
    try:
        s = str(val)[:10]
        return datetime.strptime(s, "%Y-%m-%d").strftime("%d/%m/%Y")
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
        "INACTIVE":  '<span class="badge-inactive">⚪ Đã nghỉ</span>',
        "SUSPENDED": '<span class="badge-suspended">🔴 Tạm ngưng</span>',
    }
    return _map.get(status_val, f"<span>{status_val}</span>")


def ppe_badge_html(result: str) -> str:
    _map = {
        "PASS":    '<span class="badge-pass">✅ ĐẠT</span>',
        "FAIL":    '<span class="badge-fail">❌ KHÔNG ĐẠT</span>',
        "UNKNOWN": '<span class="badge-unk">❓ Không rõ</span>',
    }
    return _map.get(result, f"<span>{result}</span>")


# ──────────────────────────────────────────────
# LOGIN PAGE
# ──────────────────────────────────────────────
def render_login_page():
    c1, c2, c3 = st.columns([1, 2, 1])
    with c2:
        st.markdown("<div style='margin-top:36px'></div>", unsafe_allow_html=True)
        avatar_b64 = _b64_file(_AVATAR_PATH)
        logo_html = (
            f"<img src='data:image/png;base64,{avatar_b64}' "
            f"style='width:80px;height:80px;border-radius:50%;background:#fff;padding:2px;"
            f"box-shadow:0 6px 20px rgba(0,0,0,.4);margin-bottom:12px;object-fit:contain;'/>"
            if avatar_b64 else "<div style='font-size:48px;'>🔐</div>"
        )
        st.markdown(f"""
        <div style='text-align:center;margin-bottom:22px;'>
            {logo_html}
            <h2 style='margin:4px 0;'>Đăng nhập Quản trị</h2>
            <p style='color:#94a3b8;font-size:14px;'>Hệ thống quản lý Safe Worker</p>
        </div>
        """, unsafe_allow_html=True)

        backend_ok, health_msg = check_backend_health()
        if not backend_ok:
            st.error(f"⚠️ {health_msg}")
            st.info("💡 Khởi chạy backend: `uvicorn backend.app.main:app --reload`")

        with st.form("login_form", clear_on_submit=False):
            username = st.text_input("Tên đăng nhập", placeholder="Nhập tên đăng nhập",
                                     autocomplete="username")
            password = st.text_input("Mật khẩu", type="password",
                                     placeholder="••••••••", autocomplete="current-password")
            submitted = st.form_submit_button("🚀 Đăng nhập", use_container_width=True, type="primary")
            if submitted:
                if not username.strip() or not password:
                    st.warning("Vui lòng nhập đủ tên đăng nhập và mật khẩu.")
                else:
                    with st.spinner("Đang xác thực..."):
                        ok, data, msg = login_admin(username.strip(), password)
                    if ok and data:
                        st.session_state["admin_token"] = data.get("access_token")
                        st.session_state["admin_user"]  = data.get("admin")
                        st.session_state["_session_restored"]  = True
                        st.session_state["_logout_triggered"] = False
                        st.success(f"✅ Chào mừng {data['admin']['full_name']}!")
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

        st.divider()
        st.page_link("Home.py", label="← Quay lại màn hình chấm công", icon="🏠")


# ──────────────────────────────────────────────
# TAB 0: DASHBOARD
# ──────────────────────────────────────────────
def render_tab_dashboard():
    st.subheader("📊 Dashboard")

    token = _token()
    stats_ok, stats, _ = get_attendance_stats(token)
    workers_ok, wdata, _ = get_workers_list(token, limit=1)

    total_workers   = wdata.get("total", 0) if workers_ok and wdata else 0
    check_in_today  = stats.get("total_check_in",  0) if stats_ok and stats else "—"
    check_out_today = stats.get("total_check_out", 0) if stats_ok and stats else "—"
    ppe_pass_today  = stats.get("total_ppe_pass",  0) if stats_ok and stats else "—"
    ppe_fail_today  = stats.get("total_ppe_fail",  0) if stats_ok and stats else "—"
    att_rate        = f"{stats.get('attendance_rate', 0):.1f}%" if stats_ok and stats else "—"
    today_str       = stats.get("today", date.today().strftime("%d/%m/%Y")) if stats_ok and stats else "—"

    # Metrics row
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    for col, val, lbl in [
        (m1, total_workers,   "👷 Tổng công nhân"),
        (m2, check_in_today,  "📥 Vào ca hôm nay"),
        (m3, check_out_today, "📤 Ra ca hôm nay"),
        (m4, ppe_pass_today,  "✅ PPE Đạt"),
        (m5, ppe_fail_today,  "❌ PPE Vi phạm"),
        (m6, att_rate,        "📈 Tỷ lệ điểm danh"),
    ]:
        col.markdown(f"""
        <div class="metric-card">
            <div class="val">{val}</div>
            <div class="lbl">{lbl}</div>
        </div>
        """, unsafe_allow_html=True)

    st.caption(f"Cập nhật: {today_str} · Nhấn F5 để làm mới")
    st.divider()

    # Bảng chấm công hôm nay (preview 10 dòng)
    st.markdown("#### 📋 Chấm công hôm nay (10 bản ghi mới nhất)")
    att_ok, att_data, att_msg = get_today_attendance(token, limit=10)
    if att_ok and att_data:
        records = att_data.get("data", [])
        if records:
            _render_attendance_table(records)
        else:
            st.info("Chưa có dữ liệu chấm công hôm nay.")
    else:
        st.warning(f"Không lấy được dữ liệu: {att_msg}")

    st.divider()

    # Trạng thái AI modules
    st.markdown("#### 🤖 Trạng thái AI & Storage")
    ai1, ai2, ai3, st1, st2 = st.columns(5)
    ai_items = [
        (ai1, "YOLOv11",    "models/yolo/",       "PPE Detection"),
        (ai2, "MiniFASNet", "models/minifasnet/",  "Liveness"),
        (ai3, "ArcFace",    "models/arcface/",     "Face Recognition"),
    ]
    for col, name, path, desc in ai_items:
        d = PROJECT_ROOT / path
        ok = d.exists() and (any(d.glob("*.pt")) or any(d.glob("*.onnx")) or any(d.glob("*.pth")))
        icon = "✅" if ok else "⏳"
        col.markdown(f"{icon} **{name}**\n\n{desc}\n\n`{'Sẵn sàng' if ok else 'Chưa có weights'}`")

    workers_dir = PROJECT_ROOT / "storage" / "workers"
    att_dir     = PROJECT_ROOT / "storage" / "attendance"
    w_imgs = len(list(workers_dir.glob("*.jpg"))) if workers_dir.exists() else 0
    a_imgs = len(list(att_dir.glob("*.jpg")))     if att_dir.exists()     else 0
    st1.metric("📁 Ảnh công nhân",  w_imgs)
    st2.metric("📁 Ảnh chấm công",  a_imgs)


# ──────────────────────────────────────────────
# HELPER: render bảng attendance
# ──────────────────────────────────────────────
def _render_attendance_table(records: list):
    COL_W   = [1.2, 2.2, 1.5, 1.4, 1.4, 1.1, 1.1]
    HEADERS = ["Mã CN", "Họ tên", "Bộ phận", "Vào ca", "Ra ca", "Trạng thái", "PPE"]

    hd = st.columns(COL_W)
    for c, h in zip(hd, HEADERS):
        c.markdown(f"<span style='font-size:11px;font-weight:700;color:#64748b;text-transform:uppercase'>{h}</span>",
                   unsafe_allow_html=True)
    st.markdown("<hr style='margin:3px 0 6px;border-color:#1e293b;'>", unsafe_allow_html=True)

    for r in records:
        row = st.columns(COL_W)
        row[0].markdown(f"`{r.get('worker_code','')}`")
        row[1].markdown(f"**{r.get('worker_name','')}**")
        row[2].markdown(r.get("department") or "—")
        row[3].markdown(fmt_datetime(r.get("check_in")))
        row[4].markdown(fmt_datetime(r.get("check_out")))

        status_map = {"PRESENT": "🟢 Có mặt", "ABSENT": "🔴 Vắng", "LATE": "🟡 Trễ"}
        row[5].markdown(status_map.get(r.get("status", ""), r.get("status", "—")))

        # PPE badge từ check gần nhất
        checks = r.get("checks", [])
        if checks:
            last_check = checks[-1]
            row[6].markdown(ppe_badge_html(last_check.get("result", "UNKNOWN")), unsafe_allow_html=True)
        else:
            row[6].markdown("—")

        st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>", unsafe_allow_html=True)


# ──────────────────────────────────────────────
# TAB 1: ĐĂNG KÝ CÔNG NHÂN
# ──────────────────────────────────────────────
def render_tab_register():
    st.subheader("➕ Đăng ký công nhân mới")
    st.caption("Chụp ảnh khuôn mặt → Nhập thông tin → Bấm Đăng ký")

    # Thông báo thành công
    if st.session_state.get("register_success"):
        rs = st.session_state["register_success"]
        st.markdown(f"""
        <div class="success-banner">
            <h3>✅ Đăng ký công nhân thành công!</h3>
            <p><strong>Mã công nhân:</strong> {rs.get('worker_code','')}</p>
            <p><strong>Họ và tên:</strong> {rs.get('full_name','')}</p>
            <p><strong>Bộ phận:</strong> {rs.get('department') or '—'}</p>
            <p><strong>Ảnh khuôn mặt:</strong> {'✓ Đã lưu' if rs.get('face_image') else '⚠ Chưa có'}</p>
        </div>
        """, unsafe_allow_html=True)
        ca, cb_btn = st.columns(2)
        with ca:
            if st.button("📝 Đăng ký tiếp", use_container_width=True, type="primary"):
                st.session_state["register_success"] = None
                st.rerun()
        with cb_btn:
            if st.button("👥 Xem danh sách", use_container_width=True):
                st.session_state["register_success"] = None
                st.rerun()
        return

    col_cam, col_form = st.columns([1, 1], gap="large")

    # ── Cột trái: Camera ──
    with col_cam:
        st.markdown('<div class="section-title">📷 Chụp ảnh khuôn mặt</div>', unsafe_allow_html=True)
        st.caption("Dùng camera tích hợp của trình duyệt để chụp ảnh công nhân.")

        cam_photo = st.camera_input(
            label="Chụp ảnh khuôn mặt",
            key="reg_camera",
            label_visibility="collapsed",
        )

        if cam_photo is not None:
            photo_b64 = base64.b64encode(cam_photo.getvalue()).decode("utf-8")
            st.session_state["_reg_photo_b64"] = photo_b64
            st.success("✅ Đã chụp ảnh thành công!")
        elif st.session_state.get("_reg_photo_b64"):
            st.info("ℹ️ Đã có ảnh. Chụp lại bằng camera bên trên nếu cần.")

    # ── Cột phải: Form ──
    with col_form:
        st.markdown('<div class="section-title">📋 Thông tin hồ sơ</div>', unsafe_allow_html=True)

        with st.form("form_register_worker", clear_on_submit=False):
            worker_code = st.text_input("Mã công nhân *", placeholder="VD: CN001", max_chars=50)
            full_name   = st.text_input("Họ và tên *", placeholder="Nguyễn Văn A", max_chars=100)

            r1c1, r1c2 = st.columns(2)
            with r1c1:
                dob = st.date_input("Ngày sinh", value=None,
                                    min_value=date(1950,1,1), max_value=date.today(),
                                    format="DD/MM/YYYY")
            with r1c2:
                gender = st.selectbox("Giới tính", ["", "Nam", "Nữ", "Khác"])

            phone = st.text_input("Số điện thoại", placeholder="0901234567", max_chars=20)

            r2c1, r2c2 = st.columns(2)
            with r2c1:
                department = st.text_input("Bộ phận *", placeholder="VD: Xây dựng, Cơ khí...", max_chars=100)
            with r2c2:
                position   = st.text_input("Chức vụ", placeholder="VD: Công nhân, Tổ trưởng...", max_chars=100)

            hire_date = st.date_input("Ngày vào làm", value=date.today(), format="DD/MM/YYYY")
            worker_status = st.selectbox(
                "Trạng thái", ["ACTIVE", "INACTIVE", "SUSPENDED"],
                format_func=lambda x: {"ACTIVE":"🟢 Đang làm việc","INACTIVE":"⚪ Đã nghỉ","SUSPENDED":"🔴 Tạm ngưng"}.get(x, x)
            )

            st.divider()
            submitted = st.form_submit_button("🚀 ĐĂNG KÝ CÔNG NHÂN", use_container_width=True, type="primary")

            if submitted:
                errors = []
                wc   = worker_code.strip().upper() if worker_code else ""
                fn   = full_name.strip()           if full_name   else ""
                dept = department.strip()          if department  else ""
                ph   = phone.strip()               if phone       else ""

                if not wc:   errors.append("❌ Mã công nhân không được để trống.")
                if not fn:   errors.append("❌ Vui lòng nhập họ tên.")
                if not dept: errors.append("❌ Bộ phận không được để trống.")
                if ph and not validate_phone(ph):
                    errors.append("❌ Số điện thoại không hợp lệ (VD: 0901234567).")
                if not st.session_state.get("_reg_photo_b64"):
                    errors.append("❌ Vui lòng chụp ảnh khuôn mặt công nhân.")

                if errors:
                    for e in errors:
                        st.error(e)
                else:
                    chk_ok, chk_exists = check_worker_code_exists(wc, _token())
                    if chk_ok and chk_exists:
                        st.error("❌ Mã công nhân đã tồn tại trong hệ thống.")
                    else:
                        photo_b64 = st.session_state["_reg_photo_b64"]
                        payload = {
                            "worker_code": wc,
                            "full_name":   fn,
                            "date_of_birth": str(dob)       if dob       else None,
                            "gender":        gender          if gender     else None,
                            "phone":         ph              if ph         else None,
                            "department":    dept,
                            "position":      position.strip() if position  else None,
                            "hire_date":     str(hire_date)  if hire_date  else None,
                            "status":        worker_status,
                            "face_image_base64": f"data:image/jpeg;base64,{photo_b64}",
                        }
                        with st.spinner("⏳ Đang đăng ký..."):
                            ok, result, msg = register_worker(payload, _token())

                        if ok and result:
                            st.session_state["register_success"] = result.get("data", {})
                            st.session_state["_reg_photo_b64"]   = None
                            st.rerun()
                        else:
                            st.error(f"❌ {msg}")


# ──────────────────────────────────────────────
# TAB 2: DANH SÁCH CÔNG NHÂN
# ──────────────────────────────────────────────
def render_tab_workers():
    st.subheader("👥 Danh sách công nhân")

    # Controls
    ctrl1, ctrl2, ctrl3 = st.columns([3, 1, 1])
    with ctrl2:
        search_kw = st.text_input("🔍", placeholder="Mã / Tên / Bộ phận...",
                                   label_visibility="collapsed", key="search_workers")
    with ctrl3:
        if st.button("🔄 Làm mới", use_container_width=True):
            st.rerun()

    # Phân trang
    PAGE_SIZE = 20
    if "workers_page" not in st.session_state:
        st.session_state["workers_page"] = 0
    page = st.session_state["workers_page"]

    list_ok, list_data, list_msg = get_workers_list(_token(), skip=page * PAGE_SIZE, limit=PAGE_SIZE)
    if not list_ok:
        st.error(f"⚠️ {list_msg}")
        return

    workers = list_data.get("data", [])
    total   = list_data.get("total", 0)

    # Client-side filter nếu đang search
    if search_kw:
        kw = search_kw.lower()
        workers = [w for w in workers if
                   kw in w.get("worker_code","").lower() or
                   kw in w.get("full_name","").lower() or
                   kw in (w.get("department") or "").lower()]

    total_pages = max(1, -(-total // PAGE_SIZE))  # ceil division

    st.info(
        f"📊 Tổng: **{total}** công nhân"
        + (f" · Kết quả lọc: **{len(workers)}**" if search_kw else "")
        + f" · Trang {page + 1}/{total_pages}"
    )

    # Phân trang controls
    pg1, pg2, pg3 = st.columns([1, 2, 1])
    with pg1:
        if st.button("◀ Trước", disabled=page == 0, use_container_width=True):
            st.session_state["workers_page"] = page - 1
            st.rerun()
    with pg3:
        if st.button("Tiếp ▶", disabled=page >= total_pages - 1, use_container_width=True):
            st.session_state["workers_page"] = page + 1
            st.rerun()

    if not workers:
        st.markdown("""
        <div style='text-align:center;padding:48px;color:#64748b;'>
            <div style='font-size:52px;margin-bottom:12px;'>📭</div>
            <div style='font-size:16px;'>Chưa có công nhân nào.</div>
        </div>
        """, unsafe_allow_html=True)
        return

    # Header bảng
    COL_W   = [0.6, 1.1, 2, 1.4, 1.3, 1.1, 1.1, 1.3, 0.9]
    HEADERS = ["Ảnh", "Mã CN", "Họ và tên", "Bộ phận", "Chức vụ", "Ngày sinh", "SĐT", "Trạng thái", ""]

    hd = st.columns(COL_W)
    for c, h in zip(hd, HEADERS):
        c.markdown(f"<span style='font-size:11px;font-weight:700;color:#64748b;text-transform:uppercase'>{h}</span>",
                   unsafe_allow_html=True)
    st.markdown("<hr style='margin:3px 0 6px;border-color:#1e293b;'>", unsafe_allow_html=True)

    for w in workers:
        wid = w["id"]
        row = st.columns(COL_W)

        # Ảnh
        with row[0]:
            face_img = w.get("face_image")
            img_path = PROJECT_ROOT / face_img if face_img else None
            if img_path and img_path.exists():
                st.image(str(img_path), width=48)
            else:
                st.markdown('<div style="font-size:28px;text-align:center;">👤</div>', unsafe_allow_html=True)

        row[1].markdown(f"`{w.get('worker_code','')}`")
        row[2].markdown(f"**{w.get('full_name','')}**")
        row[3].markdown(w.get("department") or "—")
        row[4].markdown(f"<span style='color:#94a3b8;font-size:13px;'>{w.get('position') or '—'}</span>",
                        unsafe_allow_html=True)
        row[5].markdown(f"<span style='font-size:13px;'>{fmt_date(w.get('date_of_birth'))}</span>",
                        unsafe_allow_html=True)
        row[6].markdown(f"<span style='font-size:13px;'>{w.get('phone') or '—'}</span>",
                        unsafe_allow_html=True)
        row[7].markdown(status_badge_html(w.get("status", "")), unsafe_allow_html=True)

        with row[8]:
            bc1, bc2 = st.columns(2)
            with bc1:
                if st.button("✏️", key=f"edit_{wid}", help="Sửa thông tin"):
                    st.session_state[f"expand_{wid}"] = not st.session_state.get(f"expand_{wid}", False)
                    st.rerun()
            with bc2:
                if st.button("🗑️", key=f"del_{wid}", help="Xóa công nhân"):
                    st.session_state[f"del_confirm_{wid}"] = True
                    st.rerun()

        # Xác nhận xóa
        if st.session_state.get(f"del_confirm_{wid}"):
            st.warning(f"⚠️ Xóa **{w['worker_code']} - {w['full_name']}**? Không thể hoàn tác!")
            dc1, dc2, _ = st.columns([1, 1, 3])
            with dc1:
                if st.button("✅ Xác nhận xóa", key=f"del_yes_{wid}", type="primary"):
                    del_ok, _, del_msg = delete_worker(wid, _token())
                    if del_ok:
                        st.success("✅ Đã xóa.")
                        st.session_state.pop(f"del_confirm_{wid}", None)
                        st.rerun()
                    else:
                        st.error(f"❌ {del_msg}")
            with dc2:
                if st.button("❌ Hủy", key=f"del_no_{wid}"):
                    st.session_state.pop(f"del_confirm_{wid}", None)
                    st.rerun()

        # Form sửa (expanded inline)
        if st.session_state.get(f"expand_{wid}"):
            with st.expander(f"✏️ Chỉnh sửa: {w['worker_code']} — {w['full_name']}", expanded=True):
                det_ok, det, _ = get_worker_detail(wid, _token())
                if not det_ok or not det:
                    st.error("Không thể tải thông tin.")
                else:
                    with st.form(f"edit_form_{wid}"):
                        ec1, ec2 = st.columns(2)
                        with ec1:
                            st.text_input("Mã công nhân", value=det.get("worker_code",""), disabled=True)
                            e_name = st.text_input("Họ và tên *", value=det.get("full_name",""))
                            try:
                                dob_v = date.fromisoformat(det["date_of_birth"]) if det.get("date_of_birth") else None
                            except Exception:
                                dob_v = None
                            e_dob    = st.date_input("Ngày sinh", value=dob_v, format="DD/MM/YYYY")
                            e_gender = st.selectbox("Giới tính", ["","Nam","Nữ","Khác"],
                                                    index=["","Nam","Nữ","Khác"].index(det.get("gender") or ""))
                        with ec2:
                            e_phone  = st.text_input("Số điện thoại", value=det.get("phone") or "")
                            e_dept   = st.text_input("Bộ phận *",    value=det.get("department") or "")
                            e_pos    = st.text_input("Chức vụ",       value=det.get("position") or "")
                            try:
                                hd_v = date.fromisoformat(det["hire_date"]) if det.get("hire_date") else date.today()
                            except Exception:
                                hd_v = date.today()
                            e_hire   = st.date_input("Ngày vào làm", value=hd_v, format="DD/MM/YYYY")
                            e_status = st.selectbox("Trạng thái", ["ACTIVE","INACTIVE","SUSPENDED"],
                                                    index=["ACTIVE","INACTIVE","SUSPENDED"].index(det.get("status","ACTIVE")),
                                                    format_func=lambda x: {"ACTIVE":"🟢 Đang làm việc","INACTIVE":"⚪ Đã nghỉ","SUSPENDED":"🔴 Tạm ngưng"}.get(x,x))

                        # Ảnh hiện tại + tùy chọn cập nhật
                        st.markdown("**📷 Ảnh khuôn mặt**")
                        face_path = det.get("face_image")
                        if face_path:
                            full_img_p = PROJECT_ROOT / face_path
                            if full_img_p.exists():
                                st.image(str(full_img_p), caption="Ảnh hiện tại", width=120)

                        new_cam_photo = st.camera_input(
                            "Chụp ảnh mới (tùy chọn)",
                            key=f"edit_cam_{wid}",
                            help="Chụp ảnh mới để cập nhật. Để trống nếu không muốn thay đổi.",
                        )

                        ef1, ef2 = st.columns(2)
                        with ef1:
                            save_btn  = st.form_submit_button("💾 Lưu thay đổi", type="primary", use_container_width=True)
                        with ef2:
                            close_btn = st.form_submit_button("✖️ Đóng", use_container_width=True)

                        if save_btn:
                            upd_err = []
                            if not e_name.strip(): upd_err.append("Họ tên không được để trống.")
                            if not e_dept.strip(): upd_err.append("Bộ phận không được để trống.")
                            if e_phone and not validate_phone(e_phone): upd_err.append("Số điện thoại không hợp lệ.")
                            if upd_err:
                                for ue in upd_err:
                                    st.error(f"❌ {ue}")
                            else:
                                upd = {
                                    "full_name":     e_name.strip(),
                                    "date_of_birth": str(e_dob)   if e_dob   else None,
                                    "gender":        e_gender      if e_gender else None,
                                    "phone":         e_phone.strip() if e_phone else None,
                                    "department":    e_dept.strip(),
                                    "position":      e_pos.strip()  if e_pos   else None,
                                    "hire_date":     str(e_hire)   if e_hire   else None,
                                    "status":        e_status,
                                }
                                # Nếu có ảnh mới
                                if new_cam_photo is not None:
                                    upd["face_image_base64"] = "data:image/jpeg;base64," + base64.b64encode(new_cam_photo.getvalue()).decode()

                                upd_ok, _, upd_msg = update_worker(wid, upd, _token())
                                if upd_ok:
                                    st.success("✅ Đã cập nhật thành công!")
                                    st.session_state.pop(f"expand_{wid}", None)
                                    st.rerun()
                                else:
                                    st.error(f"❌ {upd_msg}")

                        if close_btn:
                            st.session_state.pop(f"expand_{wid}", None)
                            st.rerun()

        st.markdown("<hr style='margin:2px 0;border-color:#0f172a;'>", unsafe_allow_html=True)


# ──────────────────────────────────────────────
# TAB 3: LỊCH SỬ CHẤM CÔNG
# ──────────────────────────────────────────────
def render_tab_attendance():
    st.subheader("🕐 Lịch sử chấm công")

    # Bộ lọc
    fc1, fc2, fc3, fc4, fc5 = st.columns([1.2, 1.2, 1.5, 1.5, 0.8])
    with fc1:
        from_d = st.date_input("Từ ngày", value=date.today() - timedelta(days=6),
                                format="DD/MM/YYYY", key="att_from")
    with fc2:
        to_d   = st.date_input("Đến ngày", value=date.today(),
                                format="DD/MM/YYYY", key="att_to")
    with fc3:
        filter_code = st.text_input("Mã công nhân", placeholder="Lọc theo mã CN...",
                                     key="att_code")
    with fc4:
        filter_dept = st.text_input("Bộ phận", placeholder="Lọc theo bộ phận...",
                                     key="att_dept")
    with fc5:
        st.markdown("<div style='margin-top:26px'></div>", unsafe_allow_html=True)
        if st.button("🔍 Tìm", use_container_width=True, type="primary"):
            st.session_state["att_searched"] = True
            st.rerun()

    att_ok, att_data, att_msg = get_attendance_history(
        token=_token(),
        from_date=str(from_d),
        to_date=str(to_d),
        worker_code=filter_code.strip().upper() if filter_code.strip() else None,
        department=filter_dept.strip() if filter_dept.strip() else None,
        limit=200,
    )

    if not att_ok:
        st.error(f"⚠️ {att_msg}")
        return

    records = att_data.get("data", [])
    total   = att_data.get("total", 0)
    period  = att_data.get("date_filter", "")

    st.info(f"📊 Tìm thấy **{total}** bản ghi · Khoảng: {period}")

    if not records:
        st.markdown("""
        <div style='text-align:center;padding:36px;color:#64748b;'>
            <div style='font-size:40px;margin-bottom:10px;'>📭</div>
            <div>Không có dữ liệu chấm công trong khoảng thời gian này.</div>
        </div>
        """, unsafe_allow_html=True)
        return

    _render_attendance_table(records)

    # Export CSV
    st.divider()
    if st.button("📥 Xuất CSV", use_container_width=False):
        import csv, io
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Mã CN", "Họ tên", "Bộ phận", "Ngày", "Vào ca", "Ra ca", "Trạng thái", "PPE"])
        for r in records:
            checks = r.get("checks", [])
            ppe = checks[-1].get("result", "—") if checks else "—"
            writer.writerow([
                r.get("worker_code"),
                r.get("worker_name"),
                r.get("department") or "—",
                r.get("work_date"),
                fmt_datetime(r.get("check_in")),
                fmt_datetime(r.get("check_out")),
                r.get("status"),
                ppe,
            ])
        st.download_button(
            label="⬇️ Tải file CSV",
            data=buf.getvalue().encode("utf-8-sig"),
            file_name=f"attendance_{from_d}_{to_d}.csv",
            mime="text/csv",
        )


# ──────────────────────────────────────────────
# TAB 4: TÀI KHOẢN
# ──────────────────────────────────────────────
def render_tab_account(admin: dict):
    st.subheader("👤 Thông tin tài khoản")

    c1, c2 = st.columns(2)
    with c1:
        st.text_input("ID",             value=str(admin.get("id","")),           disabled=True)
        st.text_input("Tên đăng nhập",  value=admin.get("username",""),          disabled=True)
    with c2:
        st.text_input("Họ và tên",      value=admin.get("full_name",""),         disabled=True)
        st.text_input("Tạo lúc",        value=fmt_datetime(admin.get("created_at","")), disabled=True)

    st.divider()
    st.markdown("#### 🔐 Đổi mật khẩu")

    with st.form("change_password_form"):
        old_pw  = st.text_input("Mật khẩu hiện tại",  type="password", placeholder="••••••••")
        new_pw  = st.text_input("Mật khẩu mới",        type="password", placeholder="Tối thiểu 6 ký tự")
        conf_pw = st.text_input("Xác nhận mật khẩu mới", type="password", placeholder="••••••••")
        pw_btn  = st.form_submit_button("💾 Đổi mật khẩu", type="primary")

        if pw_btn:
            pw_errors = []
            if not old_pw:   pw_errors.append("Vui lòng nhập mật khẩu hiện tại.")
            if len(new_pw) < 6: pw_errors.append("Mật khẩu mới phải có ít nhất 6 ký tự.")
            if new_pw != conf_pw: pw_errors.append("Mật khẩu mới và xác nhận không khớp.")
            if pw_errors:
                for e in pw_errors:
                    st.error(f"❌ {e}")
            else:
                with st.spinner("Đang xử lý..."):
                    ok, msg = change_admin_password(_token(), old_pw, new_pw, conf_pw)
                if ok:
                    st.success(f"✅ {msg}")
                    st.info("Vui lòng đăng nhập lại bằng mật khẩu mới.")
                    do_logout()
                else:
                    st.error(f"❌ {msg}")


# ──────────────────────────────────────────────
# TAB 5: HỆ THỐNG
# ──────────────────────────────────────────────
def render_tab_system():
    st.subheader("⚙️ Tình trạng hệ thống")
    backend_ok, health_msg = check_backend_health()

    s1, s2 = st.columns(2)
    with s1:
        st.markdown("**🖥️ Backend & Database**")
        if backend_ok:
            st.success("✅ FastAPI Backend: http://127.0.0.1:8000")
        else:
            st.error(f"❌ {health_msg}")
        st.info("🗄️ MySQL: `safe_worker` @ 127.0.0.1:3306")
        st.info("🔐 JWT Auth: HMAC-SHA256 / 24h expiry")
        st.caption("API Docs: http://127.0.0.1:8000/docs")

    with s2:
        st.markdown("**🤖 Modules AI**")
        for name, path, desc in [
            ("YOLOv11",    "models/yolo/",      "Face Detection + PPE"),
            ("MiniFASNet", "models/minifasnet/", "Liveness Detection"),
            ("ArcFace",    "models/arcface/",    "Face Embedding"),
        ]:
            d = PROJECT_ROOT / path
            has = d.exists() and (any(d.glob("*.pt")) or any(d.glob("*.onnx")) or any(d.glob("*.pth")))
            icon = "✅" if has else "⏳"
            st.markdown(f"{icon} **{name}** — {desc} · `{'Sẵn sàng' if has else 'Chưa có weights'}`")

    st.divider()
    st.markdown("**📁 Storage**")
    sc1, sc2, sc3 = st.columns(3)
    workers_dir = PROJECT_ROOT / "storage" / "workers"
    att_dir     = PROJECT_ROOT / "storage" / "attendance"
    w_imgs = list(workers_dir.glob("*.jpg")) if workers_dir.exists() else []
    a_imgs = list(att_dir.glob("*.jpg"))     if att_dir.exists()     else []
    sc1.metric("Ảnh công nhân",  len(w_imgs), help="storage/workers/")
    sc2.metric("Ảnh chấm công",  len(a_imgs), help="storage/attendance/")
    sc3.metric("Phase hiện tại", "1 / 3")

    st.divider()
    st.markdown("**🗺️ Roadmap**")
    rd1, rd2, rd3 = st.columns(3)
    with rd1:
        st.markdown("""
        **✅ Phase 1 (Hiện tại)**
        - Đăng ký công nhân + ảnh
        - Kiểm tra PPE (YOLOv11)
        - Chấm công ghi DB (tự nhập mã)
        - Quản lý admin đầy đủ
        """)
    with rd2:
        st.markdown("""
        **⏳ Phase 2 (Tiếp theo)**
        - ArcFace face recognition
        - MiniFASNet liveness check
        - Chấm công tự động
        - Dashboard nâng cao
        """)
    with rd3:
        st.markdown("""
        **📋 Phase 3 (Tương lai)**
        - Báo cáo & thống kê nâng cao
        - Thông báo vi phạm PPE
        - Quản lý nhiều admin
        - Export Excel/PDF
        """)


# ══════════════════════════════════════════════
# MAIN RENDER
# ══════════════════════════════════════════════
if not st.session_state["admin_user"]:
    render_login_page()
else:
    admin = st.session_state["admin_user"]
    token = _token()

    # Đồng bộ token vào Cookie & localStorage
    if token:
        components.html(f"""
        <script>
        (function(){{
            try{{
                const tk="{token}";
                document.cookie="sw_admin_token="+encodeURIComponent(tk)+";path=/;max-age=86400;SameSite=Lax";
                if(window.parent){{
                    try{{window.parent.document.cookie="sw_admin_token="+encodeURIComponent(tk)+";path=/;max-age=86400;SameSite=Lax";}}catch(e){{}}
                    try{{window.parent.localStorage.setItem('sw_admin_token',tk);}}catch(e){{}}
                }}
                localStorage.setItem('sw_admin_token',tk);
            }}catch(e){{console.error("Token sync error:",e);}}
        }})();
        </script>
        """, height=0)

    # Header
    now_str    = datetime.now().strftime("%d/%m/%Y %H:%M")
    avatar_b64 = _b64_file(_AVATAR_PATH)
    logo_html  = (
        f"<img src='data:image/png;base64,{avatar_b64}' "
        f"style='width:48px;height:48px;border-radius:50%;background:#fff;padding:2px;"
        f"box-shadow:0 4px 14px rgba(0,0,0,.3);flex-shrink:0;object-fit:contain;'/>"
        if avatar_b64 else ""
    )
    st.markdown(f"""
    <div class="admin-header">
        <div style="display:flex;justify-content:space-between;align-items:center;">
            <div style="display:flex;align-items:center;gap:14px;">
                {logo_html}
                <div>
                    <h1>Quản trị Safe Worker</h1>
                    <p>Xin chào, <strong>{admin.get('full_name','')}</strong>
                       (@{admin.get('username','')}) &nbsp;·&nbsp; {now_str}</p>
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Sidebar
    with st.sidebar:
        if _AVATAR_PATH.exists():
            st.image(str(_AVATAR_PATH), width=64)
        st.markdown("### Safe Worker Admin")
        st.markdown(f"👤 **{admin.get('full_name','')}**")
        st.markdown(f"<small>@{admin.get('username','')}</small>", unsafe_allow_html=True)
        st.divider()
        if st.button("🚪 Đăng xuất", use_container_width=True, type="secondary"):
            do_logout()
        st.divider()
        st.page_link("Home.py", label="🏠 Màn hình Chấm công", icon="🏠")
        st.markdown("""
        <div style="font-size:11px;color:#64748b;margin-top:10px;">
            <strong>Phase 1</strong> — Quản lý công nhân + chấm công<br>
            <em>Phase 2</em> — AI nhận diện khuôn mặt<br>
            <em>Phase 3</em> — Báo cáo nâng cao
        </div>
        """, unsafe_allow_html=True)

    # Tabs
    tabs = st.tabs([
        "📊 Dashboard",
        "➕ Đăng ký công nhân",
        "👥 Danh sách công nhân",
        "🕐 Lịch sử chấm công",
        "👤 Tài khoản",
        "⚙️ Hệ thống",
    ])

    with tabs[0]: render_tab_dashboard()
    with tabs[1]: render_tab_register()
    with tabs[2]: render_tab_workers()
    with tabs[3]: render_tab_attendance()
    with tabs[4]: render_tab_account(admin)
    with tabs[5]: render_tab_system()
