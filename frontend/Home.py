import sys
from pathlib import Path

# Đảm bảo đường dẫn gốc của project và thư mục frontend luôn có trong sys.path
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
    page_title="Safe Worker - Trạm Chấm Công & Giám Sát PPE",
    page_icon=str(_FAVICON_PATH) if _FAVICON_PATH.exists() else "🛡️",
    layout="wide"
)

# Custom CSS: Thiết kế giao diện trạm chấm công và ẩn trang admin khỏi thanh điều hướng sidebar
st.markdown("""
<style>
    /* Ẩn mục trang admin khỏi thanh sidebar để không lộ ra ngoài */
    [data-testid="stSidebarNav"] a[href*="admin"],
    [data-testid="stSidebarNav"] li:has(a[href*="admin"]),
    [data-testid="stSidebarNav"] {
        display: none !important;
    }
    
    .instruction-card {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 12px;
        padding: 20px;
        margin-bottom: 15px;
    }
</style>
""", unsafe_allow_html=True)

# The header owns a browser-side clock; no per-second Streamlit reruns.
render_kiosk_header()

# Trạng thái kết nối máy chủ
backend_ok, health_msg = check_backend_health()
if not backend_ok:
    st.warning(f"⚠️ Trạng thái máy chủ: {health_msg}")

col_left, col_right = st.columns([3, 2])

# Sidebar — link nhanh đến cổng quản trị
with st.sidebar:
    st.markdown("### 🛡️ Safe Worker")
    st.divider()
    st.page_link("pages/admin.py", label="🛡️ Trang Quản trị (Admin)", icon="🛡️")
    st.page_link("pages/hr.py",    label="🏢 Trang Nhân sự (HR)",      icon="🏢")
    st.divider()
    st.caption("Kiosk chấm công công nhân")

with col_left:
    st.subheader("📷 Trạm Quét Webcam Điểm Danh")
    st.caption("Bật camera để nhận diện công nhân. Chọn **Vào ca** hoặc **Ra ca** để ghi nhận lượt chấm công.")
    
    render_webcam_component()

with col_right:
    st.subheader("📋 Quy chuẩn Chấm công An toàn")
    
    st.markdown("""
    <div class="instruction-card">
        <div style="font-weight: 700; color: #38bdf8; margin-bottom: 8px;">1. Nhận diện khuôn mặt (ArcFace)</div>
        <div style="color: #cbd5e1; font-size: 14px;">
            Đứng thẳng trước camera khoảng cách từ 0.5m - 1.2m, không đeo kính râm hoặc che khuất toàn bộ mặt.
        </div>
    </div>
    
    <div class="instruction-card">
        <div style="font-weight: 700; color: #38bdf8; margin-bottom: 8px;">2. Chống giả mạo người thật (MiniFASNet)</div>
        <div style="color: #cbd5e1; font-size: 14px;">
            Hệ thống tự động phát hiện và ngăn chặn điểm danh bằng hình ảnh, video hoặc màn hình điện thoại.
        </div>
    </div>
    
    <div class="instruction-card">
        <div style="font-weight: 700; color: #38bdf8; margin-bottom: 8px;">3. Kiểm tra đồ bảo hộ PPE (YOLOv11)</div>
        <div style="color: #cbd5e1; font-size: 14px;">
            Bắt buộc phải đội <b>Mũ bảo hộ (Hardhat)</b> và mặc <b>Áo phản quang (Safety Vest)</b> trước khi bước vào khu vực thi công.
        </div>
    </div>

    <div class="instruction-card" style="border-color: #059669; background-color: #064e3b22;">
        <div style="font-weight: 700; color: #34d399; margin-bottom: 8px;">⏰ Ca làm việc & Giờ nghỉ trưa</div>
        <div style="color: #cbd5e1; font-size: 13px;">
            • Quy trình gồm <b>2 đợt chính thức</b>: <b>Vào ca (CHECK IN)</b> và <b>Ra ca (CHECK OUT)</b>.<br>
            • <b>Nghỉ trưa:</b> Thời gian nghỉ theo lịch biểu (12:00 - 13:00). <i>Không yêu cầu công nhân quét mặt điểm danh vào giờ nghỉ trưa.</i>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.info("💡 Lưu ý: Kết quả điểm danh hợp lệ sẽ được lưu tự động vào ca làm việc trong ngày.")

    st.write("")
    h_col1, h_col2 = st.columns([2, 1])
    with h_col1:
        st.markdown("#### 📁 Ảnh chấm công gần nhất")
    with h_col2:
        if st.button("🔄 Làm mới", key="btn_refresh_photos", use_container_width=True):
            st.rerun()

    att_dir = Path(PROJECT_ROOT) / "storage" / "attendance"
    if att_dir.exists():
        import os
        from PIL import Image as _PILImage
        all_files = sorted(att_dir.glob("*.jpg"), key=os.path.getmtime, reverse=True)
        # Chỉ lấy các file ảnh hợp lệ (bỏ qua file corrupt)
        valid_files = []
        for _f in all_files:
            try:
                with _PILImage.open(str(_f)) as _img:
                    _img.verify()
                valid_files.append(_f)
                if len(valid_files) == 3:
                    break
            except Exception:
                continue  # bỏ qua file không hợp lệ

        if valid_files:
            img_cols = st.columns(len(valid_files))
            for i, f in enumerate(valid_files):
                with img_cols[i]:
                    tag = "🟢 Vào ca" if "check_in" in f.name else "🔴 Ra ca"
                    st.caption(tag)
                    try:
                        st.image(str(f), use_container_width=True)
                    except Exception:
                        st.caption("⚠️ Không thể hiển thị ảnh.")
        else:
            st.caption("Chưa có ảnh chụp chấm công nào trong bộ lưu trữ.")

st.divider()
st.caption("Safe Worker System © 2026 • Trạm điểm danh Kiosk công nhân")
