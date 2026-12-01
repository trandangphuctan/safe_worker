import sys
from pathlib import Path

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
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Giao diện Kiosk công trường tối giản: ẩn hoàn toàn sidebar và menu quản trị ADMIN/HR
st.markdown(
    """
<style>
    [data-testid="stSidebarNav"],
    [data-testid="stSidebar"],
    [data-testid="collapsedControl"] {
        display: none !important;
    }

    .kiosk-rule-card {
        background-color: #0f172a;
        border: 1px solid #1e293b;
        border-left: 3px solid #0284c7;
        border-radius: 10px;
        padding: 14px 16px;
        margin-bottom: 12px;
    }
    .kiosk-rule-title {
        font-weight: 700;
        color: #e2e8f0;
        font-size: 14px;
        margin-bottom: 4px;
    }
    .kiosk-rule-desc {
        color: #94a3b8;
        font-size: 13px;
        line-height: 1.5;
    }
</style>
""",
    unsafe_allow_html=True,
)

# Header Kiosk (chạy đồng hồ JS client-side, không rerun Streamlit mỗi giây)
render_kiosk_header()

backend_ok, health_msg = check_backend_health()
if not backend_ok:
    st.warning(f"⚠️ Trạng thái máy chủ: {health_msg}")

col_left, col_right = st.columns([3.2, 1.8], gap="large")

with col_left:
    st.subheader("Trạm Quét Webcam Chấm công & Kiểm tra PPE")
    st.caption("Bật camera, nhập mã công nhân, đứng ngay ngắn trước ống kính và chọn Vào ca hoặc Ra ca.")
    render_webcam_component()

with col_right:
    st.subheader("Quy chuẩn An toàn tại Trạm")
    st.markdown(
        """
    <div class="kiosk-rule-card">
        <div class="kiosk-rule-title">1. Kiểm tra Trang bị Bảo hộ (YOLOv11 PPE)</div>
        <div class="kiosk-rule-desc">
            Khi <b>Vào ca (CHECK IN)</b>, công nhân bắt buộc phải đội <b>Mũ bảo hộ</b> và mặc <b>Áo phản quang</b>.
            Hệ thống chỉ cho phép vào ca khi trạng thái đạt <b>PASS</b>.
        </div>
    </div>

    <div class="kiosk-rule-card" style="border-left-color: #10b981;">
        <div class="kiosk-rule-title">2. Quy trình 2 Đợt Chính thức</div>
        <div class="kiosk-rule-desc">
            Hệ thống chỉ ghi nhận <b>Vào ca (CHECK IN)</b> và <b>Ra ca (CHECK OUT)</b> (phải có CHECK IN hợp lệ trước).
            <b>Giờ nghỉ trưa (12:00 – 13:00):</b> không yêu cầu quét mặt.
        </div>
    </div>

    <div class="kiosk-rule-card" style="border-left-color: #f59e0b;">
        <div class="kiosk-rule-title">3. Xác thực Khuôn mặt (Phase 2 Ready)</div>
        <div class="kiosk-rule-desc">
            Hiện tại công nhân nhập <b>Mã công nhân</b> tại trạm để định danh.
            Nhận diện khuôn mặt tự động 1:N (ArcFace) và chống giả mạo (MiniFASNet) sẽ được kích hoạt ở Phase 2.
        </div>
    </div>

    <div class="kiosk-rule-card" style="border-left-color: #64748b;">
        <div class="kiosk-rule-title">4. Hướng dẫn Đứng trước Camera</div>
        <div class="kiosk-rule-desc">
            • Đứng cách camera 0.6m – 1.2m, đủ ánh sáng, nhìn thẳng.<br>
            • Không cắt đỉnh đầu sát mép khung hình.<br>
            • Chờ 5 giây giữa hai lần quét nếu cần thử lại.
        </div>
    </div>
    """,
        unsafe_allow_html=True,
    )

st.divider()
st.caption("Safe Worker System © 2026 • Trạm Chấm công Kiosk Công trường")
