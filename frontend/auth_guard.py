"""
Auth Guard — logic restore session từ localStorage/cookie dùng chung
cho cả trang admin.py và hr.py.

Cách dùng ở đầu mỗi trang Streamlit:

    from frontend.auth_guard import init_session

    # Trả về (user: dict | None, token: str)
    user, token = init_session()
"""

import streamlit as st
import streamlit.components.v1 as components

from frontend.api_client import get_current_admin_info


# ── Keys cố định trong session_state ──────────
_KEY_USER     = "admin_user"
_KEY_TOKEN    = "admin_token"
_KEY_RESTORED = "_session_restored"
_KEY_LOGOUT   = "_logout_triggered"


def _init_defaults() -> None:
    defaults = {
        _KEY_USER:     None,
        _KEY_TOKEN:    None,
        _KEY_RESTORED: False,
        _KEY_LOGOUT:   False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _inject_restore_js() -> None:
    """
    Inject JS một lần duy nhất (khi _session_restored = False).
    Đọc token từ localStorage → ghi vào ?_tk= → Streamlit đọc được.
    """
    if st.session_state[_KEY_RESTORED]:
        return
    st.session_state[_KEY_RESTORED] = True
    components.html("""
    <script>
    (function(){
        try {
            let tk = localStorage.getItem('sw_admin_token');
            if (!tk && window.parent) {
                try { tk = window.parent.localStorage.getItem('sw_admin_token'); } catch(e) {}
            }
            if (tk) {
                let cookieSet = false;
                try {
                    document.cookie = "sw_admin_token=" + encodeURIComponent(tk)
                        + ";path=/;max-age=86400;SameSite=Lax";
                } catch(e) {}
                try {
                    if (window.parent) {
                        window.parent.document.cookie = "sw_admin_token="
                            + encodeURIComponent(tk)
                            + ";path=/;max-age=86400;SameSite=Lax";
                        cookieSet = (window.parent.document.cookie || "").includes("sw_admin_token=");
                    }
                } catch(e) {}
                if (!cookieSet) {
                    const url = new URL(window.parent.location.href);
                    if (!url.searchParams.get('_tk')) {
                        url.searchParams.set('_tk', tk);
                        window.parent.location.replace(url.toString());
                    }
                } else {
                    window.parent.location.reload();
                }
            }
        } catch(e) {}
    })();
    </script>
    """, height=0)


def _clear_token_js() -> None:
    """Xóa token khỏi localStorage, cookie và URL."""
    components.html("""
    <script>
    (function(){
        try {
            localStorage.removeItem('sw_admin_token');
            document.cookie =
                "sw_admin_token=;path=/;expires=Thu, 01 Jan 1970 00:00:00 UTC;SameSite=Lax";
            if (window.parent) {
                try { window.parent.localStorage.removeItem('sw_admin_token'); } catch(e) {}
                try {
                    window.parent.document.cookie =
                        "sw_admin_token=;path=/;expires=Thu, 01 Jan 1970 00:00:00 UTC;SameSite=Lax";
                } catch(e) {}
                const url = new URL(window.parent.location.href);
                url.searchParams.delete('_tk');
                window.parent.location.replace(url.pathname);
            }
        } catch(e) {}
    })();
    </script>
    """, height=0)


def init_session() -> tuple:
    """
    Khởi tạo và restore session.
    - Đọc token từ cookie / query param / localStorage (qua JS).
    - Verify token với backend.
    - Lưu kết quả vào session_state.

    Returns:
        (user_dict | None, token_str)
        user_dict là None → chưa đăng nhập.
    """
    _init_defaults()

    # Nếu vừa logout → xóa browser storage rồi dừng
    if st.session_state[_KEY_LOGOUT]:
        st.session_state[_KEY_LOGOUT] = False
        _clear_token_js()
        return None, ""

    # Đã có session trong memory → trả về luôn
    if st.session_state[_KEY_USER]:
        return st.session_state[_KEY_USER], st.session_state[_KEY_TOKEN] or ""

    # Thử lấy token từ cookie hoặc query param
    candidate = ""
    try:
        if hasattr(st, "context") and hasattr(st.context, "cookies"):
            candidate = st.context.cookies.get("sw_admin_token", "")
    except Exception:
        pass
    if not candidate:
        candidate = st.query_params.get("_tk", "")

    if candidate:
        # Verify token với backend
        ok, data, msg = get_current_admin_info(candidate)
        if ok and data:
            st.session_state[_KEY_USER]  = data
            st.session_state[_KEY_TOKEN] = candidate
            # Xóa _tk khỏi URL sau khi đã đọc
            if "_tk" in st.query_params:
                st.query_params.clear()
                st.rerun()
        else:
            # Token lỗi / hết hạn → xóa sạch
            _clear_token_js()
        return st.session_state[_KEY_USER], st.session_state[_KEY_TOKEN] or ""

    # Chưa có token nào → inject JS để thử đọc từ localStorage
    _inject_restore_js()
    return None, ""
