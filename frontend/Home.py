import sys
from pathlib import Path
from datetime import datetime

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

# ── Global CSS ──
st.markdown("""
<style>
    [data-testid="stSidebarNav"] { display: none !important; }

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
    .instruction-card {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 12px;
        padding: 20px;
        margin-bottom: 15px;
    }
    /* Tiêu đề trong card — xanh nhạt nổi trên nền navy */
    .instruction-card .ic-title {
        font-size: 14px;
        font-weight: 700;
        color: #38bdf8;
        margin-bottom: 8px;
        line-height: 1.4;
    }
    /* Nội dung trong card — trắng/xám sáng để đọc rõ trên nền navy tối */
    .instruction-card .ic-body {
        font-size: 13px;
        color: #cbd5e1;
        line-height: 1.65;
    }
    .instruction-card .ic-body b {
        color: #f8fafc;
        font-weight: 600;
    }
</style>
""", unsafe_allow_html=True)

# Header tĩnh — giờ hiển thị lúc tải trang
now_str = datetime.now().strftime("%d/%m/%Y • %H:%M")
st.markdown(f"""
<div class="kiosk-header">
    <div style="display: flex; justify-content: space-between; align-items: center;">
        <div>
            <div class="kiosk-title">🛡️ Safe Worker - Trạm Chấm Công &amp; Giám Sát PPE</div>
            <div class="kiosk-sub">Hệ thống điểm danh tự động nhận diện khuôn mặt và kiểm tra bảo hộ lao động bằng AI</div>
        </div>
        <div style="text-align: right; font-size: 18px; font-weight: 600; color: #f8fafc;">
            🕒 {now_str}
        </div>
    </div>
</div>
""", unsafe_allow_html=True)

# ── Trạng thái backend ──
backend_ok, health_msg = check_backend_health()
if not backend_ok:
    st.warning(f"⚠️ Máy chủ Backend chưa sẵn sàng: {health_msg}")

# ── Layout chính ──
col_left, col_right = st.columns([3, 2])

with col_left:
    st.subheader("📷 Trạm Quét Webcam Điểm Danh")
    st.caption("Bật camera · Chọn **Vào ca** hoặc **Ra ca** để ghi nhận chấm công")
    render_webcam_component()

with col_right:
    st.subheader("📋 Quy chuẩn Chấm công An toàn")

    st.markdown("""
    <div class="instruction-card">
        <div class="ic-title">1. Nhận diện khuôn mặt (ArcFace)</div>
        <div class="ic-body">
            Đứng thẳng trước camera khoảng 0.5m – 1.2m.
            Không đeo kính râm hoặc che khuất mặt.
        </div>
    </div>
    <div class="instruction-card">
        <div class="ic-title">2. Chống giả mạo (MiniFASNet)</div>
        <div class="ic-body">
            Hệ thống phát hiện và từ chối điểm danh
            bằng ảnh, video hoặc màn hình điện thoại.
        </div>
    </div>
    <div class="instruction-card">
        <div class="ic-title">3. Kiểm tra đồ bảo hộ PPE (YOLOv11)</div>
        <div class="ic-body">
            Bắt buộc <b style="color:#f8fafc;">Mũ bảo hộ</b>
            và <b style="color:#f8fafc;">Áo phản quang</b>
            trước khi vào khu vực thi công.
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.info("💡 Kết quả điểm danh hợp lệ được lưu tự động vào ca làm việc trong ngày.")

    # ── Ảnh chấm công gần nhất ──
    st.write("")
    hc1, hc2 = st.columns([2, 1])
    with hc1:
        st.markdown("#### 📁 Ảnh chấm công gần nhất")
    with hc2:
        if st.button("🔄 Làm mới", key="btn_refresh", use_container_width=True):
            st.rerun()

    att_dir = PROJECT_ROOT / "storage" / "attendance"
    if att_dir.exists():
        import os
        from PIL import Image as _PIL
        all_files = sorted(att_dir.glob("*.jpg"), key=os.path.getmtime, reverse=True)
        valid = []
        for _f in all_files:
            try:
                with _PIL.open(str(_f)) as _i:
                    _i.verify()
                valid.append(_f)
                if len(valid) == 3:
                    break
            except Exception:
                continue

        if valid:
            img_cols = st.columns(len(valid))
            for i, f in enumerate(valid):
                with img_cols[i]:
                    # Lấy timestamp từ tên file: check_in_20261001_083045_000.jpg
                    try:
                        parts = f.stem.split("_")
                        # parts: ['check','in','20261001','083045','000']
                        date_part = parts[2]   # 20261001
                        time_part = parts[3]   # 083045
                        d = f"{date_part[6:8]}/{date_part[4:6]}/{date_part[:4]}"
                        t = f"{time_part[:2]}:{time_part[2:4]}:{time_part[4:6]}"
                        tag = "🟢 Vào ca" if "check_in" in f.name else "🔴 Ra ca"
                        st.markdown(
                            f'<div style="text-align:center; margin-bottom:4px;">'
                            f'<span style="font-size:12px; font-weight:700;">{tag}</span><br>'
                            f'<span style="font-size:16px; font-weight:800; color:#38bdf8;'
                            f' font-family:monospace;">{t}</span><br>'
                            f'<span style="font-size:10px; color:#64748b;">{d}</span>'
                            f'</div>',
                            unsafe_allow_html=True
                        )
                    except Exception:
                        tag = "🟢 Vào ca" if "check_in" in f.name else "🔴 Ra ca"
                        st.caption(tag)
                    try:
                        st.image(str(f), use_container_width=True)
                    except Exception:
                        st.caption("⚠️ Không thể hiển thị ảnh.")
        else:
            st.caption("Chưa có ảnh chấm công nào.")

st.divider()
st.caption("Safe Worker System © 2026 · Trạm điểm danh Kiosk công nhân")
