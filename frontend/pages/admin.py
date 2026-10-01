import sys
from pathlib import Path

# Đảm bảo đường dẫn gốc của project và thư mục frontend luôn có trong sys.path
CURRENT_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = CURRENT_DIR.parent
PROJECT_ROOT = FRONTEND_DIR.parent
for p in [str(PROJECT_ROOT), str(FRONTEND_DIR)]:
    if p not in sys.path:
        sys.path.insert(0, p)

import streamlit as st
from datetime import datetime

try:
    from frontend.api_client import login_admin, check_backend_health, get_current_admin_info
except ModuleNotFoundError:
    from api_client import login_admin, check_backend_health, get_current_admin_info

st.set_page_config(
    page_title="Quản trị hệ thống - Safe Worker",
    page_icon="🛡️",
    layout="wide"
)

# Custom Styling
st.markdown("""
<style>
    .admin-card {
        background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
        border: 1px solid #334155;
        border-radius: 12px;
        padding: 24px;
        color: #f8fafc;
        margin-bottom: 20px;
    }
    .stat-box {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 10px;
        padding: 16px;
        text-align: center;
    }
    .stat-number {
        font-size: 28px;
        font-weight: 700;
        color: #38bdf8;
    }
    .stat-label {
        font-size: 14px;
        color: #94a3b8;
    }
</style>
""", unsafe_allow_html=True)

# Khởi tạo session state
if "admin_user" not in st.session_state:
    st.session_state["admin_user"] = None
if "admin_token" not in st.session_state:
    st.session_state["admin_token"] = None


def do_logout():
    st.session_state["admin_user"] = None
    st.session_state["admin_token"] = None
    st.success("Đã đăng xuất khỏi hệ thống quản trị.")
    st.rerun()


# ==========================================
# 1. GIAO DIỆN ĐĂNG NHẬP (KHI CHƯA ĐĂNG NHẬP)
# ==========================================
if not st.session_state["admin_user"]:
    col1, col2, col3 = st.columns([1, 2, 1])

    with col2:
        st.markdown("<div style='text-align: center; margin-top: 30px; margin-bottom: 20px;'>", unsafe_allow_html=True)
        st.title("🔐 Đăng nhập Quản trị")
        st.caption("Truy cập hệ thống quản lý Safe Worker bằng tài khoản quản trị viên")
        st.markdown("</div>", unsafe_allow_html=True)

        # Kiểm tra kết nối backend
        backend_ok, health_msg = check_backend_health()
        if not backend_ok:
            st.error(f"⚠️ {health_msg}")
            st.info("💡 Hướng dẫn: Khởi chạy backend bằng lệnh: `uvicorn backend.app.main:app --reload`")

        with st.form("admin_login_form", clear_on_submit=False):
            username_input = st.text_input(
                "Tên đăng nhập",
                placeholder="Nhập username được cấp (ví dụ: admin)",
                autocomplete="username"
            )
            password_input = st.text_input(
                "Mật khẩu",
                type="password",
                placeholder="Nhập mật khẩu",
                autocomplete="current-password"
            )

            submit_btn = st.form_submit_button(
                "🚀 Đăng nhập vào trang quản trị",
                use_container_width=True,
                type="primary"
            )

            if submit_btn:
                if not username_input or not password_input:
                    st.warning("Vui lòng nhập đầy đủ tên đăng nhập và mật khẩu!")
                else:
                    with st.spinner("Đang xác thực thông tin..."):
                        success, data, message = login_admin(username_input.strip(), password_input)
                        if success and data:
                            st.session_state["admin_token"] = data.get("access_token")
                            st.session_state["admin_user"] = data.get("admin")
                            st.success(f"Chào mừng {data['admin']['full_name']}! Đang chuyển đến bảng điều khiển...")
                            st.rerun()
                        else:
                            st.error(f"❌ {message}")

        with st.expander("ℹ️ Thông tin tài khoản mặc định"):
            st.markdown("""
            - **Tên đăng nhập:** `admin`
            - **Mật khẩu:** `admin123`
            """)

        st.divider()
        st.page_link("Home.py", label="← Quay lại Màn hình Chấm công", icon="🏠")


# ==========================================
# 2. GIAO DIỆN BẢNG ĐIỀU KHIỂN QUẢN TRỊ
# ==========================================
else:
    current_admin = st.session_state["admin_user"]

    head_col1, head_col2 = st.columns([3, 1])
    with head_col1:
        st.title("🛡️ Bảng điều khiển Quản trị viên")
        st.markdown(f"Xin chào, **{current_admin.get('full_name', 'Quản trị viên')}** (`@{current_admin.get('username')}`) • *Phiên làm việc an toàn*")

    with head_col2:
        st.write("")
        st.write("")
        if st.button("🚪 Đăng xuất", type="secondary", use_container_width=True):
            do_logout()

    st.divider()

    # Thống kê nhanh hệ thống (Quick Stats)
    stat_col1, stat_col2, stat_col3, stat_col4 = st.columns(4)
    with stat_col1:
        st.metric(label="👥 Tổng công nhân", value="0", delta="Sẵn sàng đăng ký")
    with stat_col2:
        st.metric(label="📋 Chấm công hôm nay", value="0", delta="0% hôm nay")
    with stat_col3:
        st.metric(label="🦺 Tuân thủ PPE", value="100%", delta="Chưa có vi phạm")
    with stat_col4:
        st.metric(label="🟢 Trạng thái API", value="Online", delta="Port 8000")

    st.write("")

    # Tabs chức năng quản trị
    tab_overview, tab_account, tab_system = st.tabs([
        "📊 Tổng quan quản trị",
        "👤 Thông tin tài khoản",
        "⚙️ Tình trạng hệ thống"
    ])

    with tab_overview:
        st.subheader("Hoạt động quản trị gần đây")
        st.info("Hệ thống đã kết nối thành công với cơ sở dữ liệu MySQL và sẵn sàng cho các chức năng quản lý công nhân & chấm công.")

        col_a, col_b = st.columns(2)
        with col_a:
            st.markdown("#### 👷 Quản lý công nhân")
            st.write("Đăng ký mới hồ sơ công nhân, tải lên hình ảnh mẫu khuôn mặt và quản lý trạng thái làm việc.")
            st.button("➕ Thêm công nhân mới", key="btn_add_worker", disabled=True, help="Tính năng đang được phát triển ở bước tiếp theo")

        with col_b:
            st.markdown("#### 📑 Nhật ký chấm công & PPE")
            st.write("Theo dõi lịch sử vào/ra ca, kiểm tra đồ bảo hộ (mũ bảo hộ, áo phản quang) theo thời gian thực.")
            st.button("🔍 Tra cứu lịch sử chấm công", key="btn_view_att", disabled=True, help="Tính năng đang được phát triển ở bước tiếp theo")

    with tab_account:
        st.subheader("Hồ sơ Quản trị viên hiện tại")
        c1, c2 = st.columns(2)
        with c1:
            st.text_input("Mã định danh (ID)", value=str(current_admin.get("id")), disabled=True)
            st.text_input("Tên đăng nhập", value=current_admin.get("username"), disabled=True)
        with c2:
            st.text_input("Họ và tên", value=current_admin.get("full_name"), disabled=True)
            st.text_input("Thời gian tạo tài khoản", value=str(current_admin.get("created_at")), disabled=True)

        st.caption("Mật khẩu được mã hóa an toàn chuẩn PBKDF2-HMAC-SHA256 trong cơ sở dữ liệu MySQL.")

    with tab_system:
        st.subheader("Trạng thái các thành phần hệ thống")
        s_col1, s_col2 = st.columns(2)

        with s_col1:
            st.markdown("""
            **Cơ sở dữ liệu & Backend:**
            - **FastAPI Backend:** `http://127.0.0.1:8000` (Đang hoạt động)
            - **Cơ sở dữ liệu:** MySQL (`safe_worker` trên cổng 3306)
            - **Xác thực:** Bearer Token JWT (Thời hạn 24 giờ)
            """)

        with s_col2:
            st.markdown("""
            **Các module AI tích hợp:**
            - **ArcFace / InsightFace:** Nhận diện khuôn mặt công nhân
            - **MiniFASNet:** Phát hiện giả mạo khuôn mặt (Anti-spoofing)
            - **YOLOv11:** Nhận diện trang thiết bị bảo hộ (Helmet, Vest)
            """)
