"""
Trang Hồ sơ Công nhân (worker_detail) — Safe Worker.

Trang riêng cho "Xem hồ sơ" và "Chỉnh sửa" từ danh sách công nhân của HR.
Điều hướng qua query params: ?wid=<id>&mode=detail|edit

Chức năng:
- Xem thông tin đầy đủ + ảnh đại diện + trạng thái khuôn mặt.
- Chỉnh sửa hồ sơ (họ tên, SĐT, chức vụ, trạng thái).
- Cập nhật ảnh đại diện: chụp camera HOẶC tải ảnh lên.
- Lịch sử chấm công 14 ngày.
- Đăng ký / đăng ký lại khuôn mặt (quay về HR với panel Face ID).
"""

import sys
import base64
from datetime import datetime, date, timedelta
from pathlib import Path

CURRENT_DIR  = Path(__file__).resolve().parent
FRONTEND_DIR = CURRENT_DIR.parent
PROJECT_ROOT = FRONTEND_DIR.parent
for _p in [str(PROJECT_ROOT), str(FRONTEND_DIR)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

import streamlit as st

from frontend.auth_guard import init_session
from frontend.shared_admin import (
    inject_css, do_logout,
    status_badge_html, face_status_badge_html,
    fmt_date, fmt_datetime, validate_phone,
    _render_attendance_table, WORKER_STATUS_LABELS,
    _b64_file, _FAVICON_PATH, _AVATAR_PATH, PROJECT_ROOT as _PR,
)
from frontend.api_client import get_worker_detail, update_worker, get_attendance_history

st.set_page_config(
    page_title="Hồ sơ Công nhân — Safe Worker",
    page_icon=str(_FAVICON_PATH) if _FAVICON_PATH.exists() else "👤",
    layout="wide",
)

inject_css()

user, token = init_session()
if not user:
    st.switch_page("Home.py")

user_role = user.get("role", "")
if user_role not in ("HR", "ADMIN"):
    st.error("Trang này chỉ dành cho HR và ADMIN.")
    st.stop()

# ── Đọc worker id (session_state là kênh chính, query params là bổ sung) ──
# st.switch_page chạy TRƯỚC khi trình duyệt áp dụng query params mới
# → race condition → phải truyền qua session_state.
_ses_wid  = st.session_state.get("wd_target_wid", "")
_ses_mode = st.session_state.get("wd_target_mode", "detail")
_qp_wid   = st.query_params.get("wid", "")
_qp_mode  = st.query_params.get("mode", "")

wid_val = str(_qp_wid) if _qp_wid and str(_qp_wid).isdigit() else str(_ses_wid)
mode    = _qp_mode or _ses_mode or "detail"

if not wid_val or not wid_val.isdigit():
    st.warning("Chưa chọn công nhân. Quay lại danh sách để chọn.")
    if st.button("← Quay lại HR", type="primary"):
        st.session_state.pop("wd_target_wid", None)
        st.session_state.pop("wd_target_mode", None)
        st.switch_page("pages/hr.py")
    st.stop()
wid = int(wid_val)

# Đồng bộ query params để URL đúng (reload vẫn hoạt động)
st.query_params["wid"] = str(wid)
st.query_params["mode"] = mode

# ── Tải hồ sơ ─────────────────────────────────
ok, det, msg = get_worker_detail(wid, token)
if not ok or not det:
    st.error(f"Không tải được hồ sơ công nhân: {msg}")
    if st.button("← Quay lại HR", type="primary"):
        st.switch_page("pages/hr.py")
    st.stop()

now_str = datetime.now().strftime("%d/%m/%Y %H:%M")

# ── Header ────────────────────────────────────
avatar_b64 = _b64_file(_AVATAR_PATH)
logo_html = (
    f"<img src='data:image/png;base64,{avatar_b64}' "
    f"style='width:44px;height:44px;border-radius:50%;background:#fff;"
    f"padding:2px;object-fit:contain;'/>"
    if avatar_b64 else "👤"
)
header_class = "portal-header-hr" if user_role == "HR" else "portal-header"
st.markdown(f"""
<div class="{header_class}">
    <div style="display:flex;justify-content:space-between;align-items:center;">
        <div style="display:flex;align-items:center;gap:14px;">
            {logo_html}
            <div>
                <h1>Hồ sơ Công nhân — {det.get('full_name')}</h1>
                <p>Mã: <strong>{det.get('worker_code')}</strong> &nbsp;•&nbsp;
                   {now_str}</p>
            </div>
        </div>
    </div>
</div>
""", unsafe_allow_html=True)

# Thanh điều hướng
n1, n2, n3, n4 = st.columns([1.2, 1.2, 1.4, 2])
with n1:
    if st.button("← Danh sách", use_container_width=True):
        st.session_state.pop("wd_target_wid", None)
        st.session_state.pop("wd_target_mode", None)
        st.query_params.clear()
        st.switch_page("pages/hr.py")
with n2:
    if mode != "edit":
        if st.button("✏️ Chỉnh sửa", use_container_width=True):
            st.session_state["wd_target_mode"] = "edit"
            st.query_params["mode"] = "edit"
            st.rerun()
    else:
        if st.button("👁 Chế độ xem", use_container_width=True):
            st.session_state["wd_target_mode"] = "detail"
            st.query_params["mode"] = "detail"
            st.rerun()
with n3:
    is_reg = det.get("face_registration_status") == "REGISTERED"
    face_lbl = "🔄 Đăng ký lại khuôn mặt" if is_reg else "📷 Đăng ký Face ID"
    if st.button(face_lbl, use_container_width=True, type="primary"):
        st.session_state["hr_face_prep_worker_id"] = wid
        st.session_state.pop("wd_target_wid", None)
        st.session_state.pop("wd_target_mode", None)
        st.query_params.clear()
        st.switch_page("pages/hr.py")
with n4:
    st.write("")  # căn lề

st.divider()

# ══════════════════════════════════════════════
# CHẾ ĐỘ XEM (detail)
# ══════════════════════════════════════════════
if mode != "edit":
    c1, c2, c3 = st.columns([0.9, 1.5, 1.5])
    with c1:
        face_img = det.get("face_image")
        if face_img and (_PR / face_img).exists():
            st.image(str(_PR / face_img), width=200, caption="Ảnh đại diện hồ sơ")
        else:
            st.info("Chưa có ảnh đại diện.\nNhấn **✏️ Chỉnh sửa** để thêm ảnh.")
    with c2:
        st.write(f"**Mã công nhân:** `{det.get('worker_code')}`")
        st.write(f"**Họ và tên:** {det.get('full_name')}")
        st.write(f"**Ngày sinh:** {fmt_date(det.get('date_of_birth'))}")
        st.write(f"**Giới tính:** {det.get('gender') or '—'}")
        st.write(f"**Số điện thoại:** {det.get('phone') or '—'}")
        st.write(f"**Bộ phận:** {det.get('department') or '—'}")
    with c3:
        st.write(f"**Chức vụ:** {det.get('position') or '—'}")
        st.write(f"**Khu vực làm việc:** {det.get('work_area') or '—'}")
        st.write(f"**Ngày vào làm:** {fmt_date(det.get('hire_date'))}")
        st.markdown(f"**Trạng thái hoạt động:** {status_badge_html(det.get('status', 'ACTIVE'))}",
                    unsafe_allow_html=True)
        st.markdown(f"**Trạng thái khuôn mặt:** {face_status_badge_html(det.get('face_registration_status'))}",
                    unsafe_allow_html=True)
        st.write(f"**Đăng ký khuôn mặt lúc:** {fmt_datetime(det.get('face_registered_at'))}")

    if det.get("face_registration_notes"):
        st.caption(f"Ghi chú sinh trắc học: {det['face_registration_notes']}")

    st.divider()
    st.markdown("#### 🕐 Lịch sử Chấm công 14 ngày gần nhất")
    from_d = date.today() - timedelta(days=13)
    att_ok, att_res, _ = get_attendance_history(
        token, from_date=str(from_d), to_date=str(date.today()),
        worker_code=det.get("worker_code"), limit=20,
    )
    if att_ok and att_res and att_res.get("data"):
        _render_attendance_table(att_res["data"], show_department=False)
    else:
        st.info("Chưa có lịch sử chấm công trong 14 ngày qua.")

# ══════════════════════════════════════════════
# CHẾ ĐỘ SỬA (edit)
# ══════════════════════════════════════════════
else:
    # Khung ảnh đại diện — camera / upload (NGOÀI form vì không hỗ trợ trong form)
    photo_key = f"wd_photo_{wid}"
    pc1, pc2 = st.columns([1, 1.4])
    with pc1:
        st.markdown("#### Ảnh đại diện hồ sơ")
        current_img = det.get("face_image")
        if current_img and (_PR / current_img).exists():
            st.image(str(_PR / current_img), width=180, caption="Ảnh hiện tại")

        img_tab1, img_tab2 = st.tabs(["📷 Chụp bằng camera", "⬆️ Tải ảnh lên"])
        with img_tab1:
            cam_photo = st.camera_input(
                "Chụp ảnh đại diện",
                key=f"cam_wd_{wid}",
                label_visibility="collapsed",
            )
            if cam_photo is not None:
                st.session_state[photo_key] = (
                    "data:image/jpeg;base64,"
                    + base64.b64encode(cam_photo.getvalue()).decode()
                )
                st.success("✅ Đã chụp ảnh — bấm **Lưu thay đổi** để áp dụng.")
        with img_tab2:
            uploaded_photo = st.file_uploader(
                "Chọn file ảnh (JPG, PNG)",
                type=["jpg", "jpeg", "png"],
                key=f"upload_wd_{wid}",
                label_visibility="collapsed",
            )
            if uploaded_photo is not None:
                ext = uploaded_photo.type or "image/jpeg"
                st.session_state[photo_key] = (
                    f"data:{ext};base64,"
                    + base64.b64encode(uploaded_photo.getvalue()).decode()
                )
                st.success("✅ Đã chọn ảnh — bấm **Lưu thay đổi** để áp dụng.")

        if st.session_state.get(photo_key):
            st.markdown("**Ảnh mới sẽ được lưu:**")
            st.image(st.session_state[photo_key], width=150)
            if st.button("🗑 Bỏ ảnh mới", key=f"wd_drop_{wid}"):
                st.session_state.pop(photo_key, None)
                st.rerun()

    with pc2:
        st.markdown("#### Thông tin hồ sơ")
        with st.form(f"wd_edit_form_{wid}"):
            e1, e2 = st.columns(2)
            with e1:
                e_name  = st.text_input("Họ và tên *", value=det.get("full_name") or "")
                e_phone = st.text_input("Số điện thoại", value=det.get("phone") or "")
            with e2:
                e_pos   = st.text_input("Chức vụ", value=det.get("position") or "")
                e_area  = st.text_input("Khu vực làm việc", value=det.get("work_area") or "")
                st_opts = ["ACTIVE", "INACTIVE", "SUSPENDED"]
                cur_s   = det.get("status", "ACTIVE")
                e_st    = st.selectbox(
                    "Trạng thái hoạt động",
                    st_opts,
                    index=st_opts.index(cur_s) if cur_s in st_opts else 0,
                    format_func=lambda x: WORKER_STATUS_LABELS.get(x, x),
                )

            if st.form_submit_button("💾 Lưu thay đổi", type="primary", use_container_width=True):
                if not e_name.strip():
                    st.error("Họ và tên không được để trống.")
                elif e_phone and not validate_phone(e_phone):
                    st.error("Số điện thoại không hợp lệ (VD: 0901234567).")
                else:
                    upd: dict = {
                        "full_name": e_name.strip(),
                        "phone":     e_phone.strip() if e_phone else "",
                        "position":  e_pos.strip() if e_pos else "",
                        "work_area": e_area.strip() if e_area else "",
                        "status":    e_st,
                    }
                    new_photo = st.session_state.get(photo_key)
                    if new_photo:
                        upd["face_image_base64"] = new_photo
                    ok_u, _, msg_u = update_worker(wid, upd, token)
                    if ok_u:
                        st.session_state.pop(photo_key, None)
                        st.toast("Đã cập nhật hồ sơ công nhân", icon="✅")
                        st.query_params["mode"] = "detail"
                        st.rerun()
                    else:
                        st.error(msg_u)

# ── Sidebar ────────────────────────────────────
with st.sidebar:
    if _AVATAR_PATH.exists():
        try:
            st.image(str(_AVATAR_PATH), width=56)
        except Exception:
            pass
    st.markdown("### Safe Worker")
    st.markdown(f"**{user.get('full_name')}** (`@{user.get('username')}`)")
    st.caption(f"Vai trò: {user_role}")
    st.divider()
    if st.button("Đăng xuất", use_container_width=True, type="secondary"):
        do_logout()
    st.divider()
    st.page_link("Home.py", label="🏠 Kiosk Chấm công")
    st.page_link("pages/hr.py", label="🏢 Cổng Nhân sự HR")
