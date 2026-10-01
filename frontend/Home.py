import sys
from pathlib import Path
from datetime import datetime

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
except ModuleNotFoundError:
    from api_client import check_backend_health
    from webcam_component import render_webcam_component

st.set_page_config(
    page_title="Safe Worker - Trạm Chấm Công & Giám Sát PPE",
    page_icon="🛡️",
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
    
    .kiosk-header {
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 50%, #0369a1 100%);
        padding: 30px 40px;
        border-radius: 16px;
        color: white;
        margin-bottom: 25px;
    }
    .kiosk-title {
        font-size: 32px;
        font-weight: 800;
        margin-bottom: 8px;
    }
    .kiosk-sub {
        font-size: 16px;
        color: #93c5fd;
    }
    .camera-box {
        background-color: #0f172a;
        border: 2px dashed #334155;
        border-radius: 16px;
        padding: 40px;
        text-align: center;
        color: #94a3b8;
        min-height: 420px;
        display: flex;
        flex-direction: column;
        justify-content: center;
        align-items: center;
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

# Kiosk Header
now_str = datetime.now().strftime("%d/%m/%Y • %H:%M")
st.markdown(f"""
<div class="kiosk-header">
    <div style="display: flex; justify-content: space-between; align-items: center;">
        <div>
            <div class="kiosk-title">🛡️ Safe Worker - Trạm Chấm Công & Giám Sát PPE</div>
            <div class="kiosk-sub">Hệ thống điểm danh tự động nhận diện khuôn mặt và kiểm tra bảo hộ lao động bằng AI</div>
        </div>
        <div style="text-align: right; font-size: 18px; font-weight: 600; color: #f8fafc;">
            🕒 {now_str}
        </div>
    </div>
</div>
""", unsafe_allow_html=True)

# Trạng thái kết nối máy chủ
backend_ok, health_msg = check_backend_health()
if not backend_ok:
    st.warning(f"⚠️ Trạng thái máy chủ: {health_msg}")

col_left, col_right = st.columns([3, 2])

with col_left:
    st.subheader("📷 Trạm Quét Webcam Điểm Danh")
    st.caption("Bật camera để nhận diện công nhân. Chọn **Vào ca** hoặc **Ra ca** để ghi nhận lượt chấm công.")
    
    # Hiển thị trực tiếp thành phần Webcam có 3 nút: Vào ca, Ra ca, Tắt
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
