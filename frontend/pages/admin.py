"""
Trang Quản trị Admin - Safe Worker System.

Chức năng:
- Đăng nhập quản trị viên (JWT)
- Đăng ký công nhân (webcam HTML5 + form)
- Danh sách công nhân (xem, sửa, xóa)
- Tổng quan hệ thống
- Thông tin tài khoản
- Tình trạng hệ thống
"""

import sys
from pathlib import Path

# Đảm bảo đường dẫn gốc luôn có trong sys.path
CURRENT_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = CURRENT_DIR.parent
PROJECT_ROOT = FRONTEND_DIR.parent
for _p in [str(PROJECT_ROOT), str(FRONTEND_DIR)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

import base64
import re
import streamlit as st
import streamlit.components.v1 as components
from datetime import datetime, date

try:
    from frontend.api_client import (
        login_admin, check_backend_health, get_current_admin_info,
        register_worker, get_workers_list, get_worker_detail,
        update_worker, delete_worker, check_worker_code_exists,
    )
except ModuleNotFoundError:
    from api_client import (
        login_admin, check_backend_health, get_current_admin_info,
        register_worker, get_workers_list, get_worker_detail,
        update_worker, delete_worker, check_worker_code_exists,
    )

# ──────────────────────────────────────────────
# ASSETS & PAGE CONFIG
# ──────────────────────────────────────────────
_ASSETS_DIR = PROJECT_ROOT / "frontend" / "assets"
_FAVICON_PATH = _ASSETS_DIR / "favicon.png"
_AVATAR_PATH = _ASSETS_DIR / "avatar_small.png"


def _get_avatar_b64() -> str:
    if _AVATAR_PATH.exists():
        try:
            with open(_AVATAR_PATH, "rb") as f:
                return base64.b64encode(f.read()).decode("utf-8")
        except Exception:
            pass
    return ""


st.set_page_config(
    page_title="Quản trị - Safe Worker",
    page_icon=str(_FAVICON_PATH) if _FAVICON_PATH.exists() else "🛡️",
    layout="wide",
)

# ──────────────────────────────────────────────
# GLOBAL CSS
# ──────────────────────────────────────────────
st.markdown("""
<style>
    /* Ẩn sidebar nav để admin page không lộ ra ngoài */
    [data-testid="stSidebarNav"] { display: none !important; }

    .admin-header {
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 60%, #0c4a6e 100%);
        padding: 24px 32px; border-radius: 14px;
        color: white; margin-bottom: 20px;
    }
    .admin-header h1 { font-size: 26px; font-weight: 800; margin: 0 0 4px 0; }
    .admin-header p  { font-size: 14px; color: #93c5fd; margin: 0; }

    .success-banner {
        background: linear-gradient(135deg, #064e3b, #065f46);
        border: 1px solid #10b981; border-radius: 12px;
        padding: 22px 28px; color: #d1fae5; margin: 12px 0;
    }
    .success-banner h3 { margin: 0 0 12px 0; font-size: 18px; }
    .success-banner p  { margin: 4px 0; font-size: 14px; }

    .worker-row {
        background: #1e293b; border: 1px solid #334155;
        border-radius: 10px; padding: 14px 16px; margin-bottom: 10px;
    }
    .worker-row:hover { border-color: #475569; }

    .badge-active   { background:#064e3b; color:#34d399; border:1px solid #10b981;
                      padding:2px 10px; border-radius:12px; font-size:12px; font-weight:700; }
    .badge-inactive { background:#1c1917; color:#a8a29e; border:1px solid #57534e;
                      padding:2px 10px; border-radius:12px; font-size:12px; font-weight:700; }
    .badge-suspended{ background:#450a0a; color:#fca5a5; border:1px solid #ef4444;
                      padding:2px 10px; border-radius:12px; font-size:12px; font-weight:700; }

    .section-title { font-size: 16px; font-weight: 700; color: #38bdf8; margin-bottom: 6px; }
    .hint-text     { font-size: 12px; color: #64748b; margin-top: 4px; }
</style>
""", unsafe_allow_html=True)


# ──────────────────────────────────────────────
# SESSION STATE INIT
# ──────────────────────────────────────────────
_defaults = {
    "admin_user": None,
    "admin_token": None,
    "captured_photo_b64": None,
    "register_success": None,
    "edit_worker_id": None,
    "_session_restored": False,   # đánh dấu đã thử restore, tránh lặp vô hạn
    "_logout_triggered": False,
}
for _k, _v in _defaults.items():
    if _k not in st.session_state:
        st.session_state[_k] = _v


# ──────────────────────────────────────────────
# AUTO-RESTORE SESSION TỪ COOKIE & LOCALSTORAGE
# Khi người dùng reload (F5), session_state bị reset.
# Hệ thống tự động đọc token từ Cookie (hoặc Query param / localStorage)
# và khôi phục lại phiên làm việc mà không bắt đăng nhập lại.
# ──────────────────────────────────────────────
_cookie_token = None
try:
    if hasattr(st, "context") and hasattr(st.context, "cookies"):
        _cookie_token = st.context.cookies.get("sw_admin_token")
except Exception:
    _cookie_token = None

_qp = st.query_params
_url_token = _qp.get("_tk", "")
_candidate_token = _cookie_token or _url_token
_token_invalid = False

if not st.session_state.get("admin_user") and not st.session_state.get("_logout_triggered"):
    if _candidate_token:
        _ok, _admin_data, _msg = get_current_admin_info(_candidate_token)
        if _ok and _admin_data:
            st.session_state["admin_token"] = _candidate_token
            st.session_state["admin_user"] = _admin_data
            if "_tk" in st.query_params:
                st.query_params.clear()
                st.rerun()
        elif "hết hạn" in _msg.lower() or "xác thực" in _msg.lower():
            _token_invalid = True

# Fallback: Nếu chưa restore được và chưa đăng nhập, dùng JS đọc localStorage
if (
    not st.session_state.get("admin_user")
    and not _candidate_token
    and not st.session_state.get("_session_restored")
    and not st.session_state.get("_logout_triggered")
):
    st.session_state["_session_restored"] = True
    components.html("""
    <script>
    (function() {
        try {
            let tk = localStorage.getItem('sw_admin_token');
            if (!tk && window.parent) {
                try { tk = window.parent.localStorage.getItem('sw_admin_token'); } catch(e){}
            }
            if (tk) {
                document.cookie = "sw_admin_token=" + encodeURIComponent(tk) + "; path=/; max-age=86400; SameSite=Lax";
                if (window.parent) {
                    try { window.parent.document.cookie = "sw_admin_token=" + encodeURIComponent(tk) + "; path=/; max-age=86400; SameSite=Lax"; } catch(e){}
                }
                const url = new URL(window.parent.location.href);
                if (!url.searchParams.get('_tk')) {
                    url.searchParams.set('_tk', tk);
                    window.parent.location.replace(url.toString());
                }
            }
        } catch(e) {
            console.error("Auto-restore error:", e);
        }
    })();
    </script>
    """, height=0)

# Dọn dẹp token nếu hết hạn hoặc người dùng vừa bấm đăng xuất
if _token_invalid or st.session_state.get("_logout_triggered"):
    st.session_state["_logout_triggered"] = False
    components.html("""
    <script>
    (function() {
        try {
            document.cookie = "sw_admin_token=; path=/; expires=Thu, 01 Jan 1970 00:00:00 UTC; SameSite=Lax";
            if (window.parent) {
                try { window.parent.document.cookie = "sw_admin_token=; path=/; expires=Thu, 01 Jan 1970 00:00:00 UTC; SameSite=Lax"; } catch(e){}
                try { window.parent.localStorage.removeItem('sw_admin_token'); } catch(e){}
            }
            localStorage.removeItem('sw_admin_token');
            const url = new URL(window.parent.location.href);
            if (url.searchParams.has('_tk')) {
                url.searchParams.delete('_tk');
                window.parent.location.replace(url.pathname);
            }
        } catch(e) {}
    })();
    </script>
    """, height=0)


# ──────────────────────────────────────────────
# HELPER FUNCTIONS
# ──────────────────────────────────────────────
def do_logout():
    for k in ["admin_user", "admin_token", "captured_photo_b64",
              "register_success", "edit_worker_id"]:
        st.session_state[k] = None
    st.session_state["_session_restored"] = True
    st.session_state["_logout_triggered"] = True
    st.rerun()


def status_badge(status_val: str) -> str:
    m = {
        "ACTIVE":    ('<span class="badge-active">🟢 Đang làm việc</span>', "ACTIVE"),
        "INACTIVE":  ('<span class="badge-inactive">⚪ Đã nghỉ</span>', "INACTIVE"),
        "SUSPENDED": ('<span class="badge-suspended">🔴 Tạm ngưng</span>', "SUSPENDED"),
    }
    return m.get(status_val, (f'<span>{status_val}</span>', status_val))[0]


def fmt_date(val) -> str:
    if not val:
        return "N/A"
    try:
        if isinstance(val, str):
            val = val[:10]
            dt = datetime.strptime(val, "%Y-%m-%d")
            return dt.strftime("%d/%m/%Y")
        return val.strftime("%d/%m/%Y")
    except Exception:
        return str(val)


def validate_phone(phone: str) -> bool:
    clean = phone.strip().replace(" ", "").replace("-", "")
    return bool(re.match(r'^(0|\+84)\d{9,10}$', clean))


# ──────────────────────────────────────────────────────────────────
# WEBCAM COMPONENT - HTML5/WebRTC cho ĐĂNG KÝ CÔNG NHÂN
# Hoạt động: Bật camera → live video → Chụp ảnh → Preview → Chụp lại
# Ảnh base64 được đưa vào hidden <textarea> trong parent page qua
# postMessage. Để đọc trong Python, dùng st.camera_input() làm fallback.
# ──────────────────────────────────────────────────────────────────
def render_register_webcam() -> None:
    """
    Hiển thị webcam HTML5/WebRTC hoàn chỉnh cho trang đăng ký công nhân.
    Gồm: Bật Camera → Chụp ảnh → Preview → Chụp lại.
    """
    html = """
    <!DOCTYPE html><html lang="vi"><head><meta charset="UTF-8">
    <style>
        * { box-sizing:border-box; margin:0; padding:0;
            font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif; }
        body { background:transparent; color:#f8fafc;
               display:flex; flex-direction:column; align-items:center; width:100%; overflow:hidden; }
        .wrap {
            position:relative; width:100%; max-width:460px; height:300px;
            background:#090d16; border:2px solid #334155; border-radius:14px;
            overflow:hidden; display:flex; justify-content:center; align-items:center;
        }
        video, #prev {
            width:100%; height:100%; object-fit:cover; transform:scaleX(-1);
        }
        #prev { display:none; }
        .off {
            position:absolute; inset:0; background:#090d16;
            display:flex; flex-direction:column;
            justify-content:center; align-items:center; z-index:5;
        }
        .off .ic  { font-size:38px; margin-bottom:8px; color:#475569; }
        .off .msg { font-size:13px; font-weight:600; color:#94a3b8; }
        .off .sub { font-size:11px; color:#64748b; margin-top:4px; }
        .hud { position:absolute; inset:0; pointer-events:none; z-index:10; display:none; }
        .live-badge {
            position:absolute; top:10px; left:10px;
            background:rgba(15,23,42,.85); border:1px solid #22c55e;
            color:#22c55e; font-size:11px; font-weight:700;
            padding:3px 10px; border-radius:20px;
            display:flex; align-items:center; gap:5px;
        }
        .dot { width:7px; height:7px; background:#22c55e; border-radius:50%; animation:pu 1.5s infinite; }
        @keyframes pu { 0%,100%{opacity:1;transform:scale(1);} 50%{opacity:.3;transform:scale(.85);} }
        .frame {
            position:absolute; top:50%; left:50%;
            transform:translate(-50%,-52%);
            width:155px; height:195px;
            border:2px dashed rgba(56,189,248,.6);
            border-radius:50% 50% 50% 50%/60% 60% 40% 40%;
        }
        .scanline {
            position:absolute; width:100%; height:2px;
            background:linear-gradient(90deg,transparent,#38bdf8,transparent);
            box-shadow:0 0 6px #38bdf8; animation:sc 2s infinite ease-in-out;
        }
        @keyframes sc { 0%{top:0%;opacity:.2;} 50%{opacity:1;} 100%{top:98%;opacity:.2;} }
        .cap-badge {
            position:absolute; top:10px; left:10px;
            background:rgba(15,23,42,.85); border:1px solid #38bdf8;
            color:#38bdf8; font-size:11px; font-weight:700;
            padding:3px 10px; border-radius:20px; display:none; z-index:15;
        }
        .flash { position:absolute; inset:0; background:white; opacity:0;
                 pointer-events:none; z-index:20; transition:opacity .12s ease-out; }
        .guide {
            position:absolute; bottom:10px; left:50%; transform:translateX(-50%);
            background:rgba(15,23,42,.8); border:1px solid #334155;
            color:#94a3b8; font-size:11px; padding:3px 10px; border-radius:8px; white-space:nowrap;
            z-index:11;
        }
        .ctrl { margin-top:11px; display:flex; gap:8px; width:100%; max-width:460px; }
        .btn {
            flex:1; padding:10px 8px; font-size:13px; font-weight:700;
            border:none; border-radius:9px; cursor:pointer; transition:all .18s;
            display:flex; align-items:center; justify-content:center; gap:5px;
        }
        .btn:active { transform:scale(.97); }
        .btn:disabled { opacity:.45; cursor:not-allowed; transform:none; }
        .b-on  { background:linear-gradient(135deg,#0284c7,#0369a1); color:#fff; }
        .b-cap { background:linear-gradient(135deg,#10b981,#059669); color:#fff; }
        .b-ret { background:linear-gradient(135deg,#f59e0b,#d97706); color:#fff; }
        .b-off { background:linear-gradient(135deg,#64748b,#475569); color:#fff; }
        .stat { margin-top:7px; width:100%; max-width:460px;
                text-align:center; font-size:12px; color:#94a3b8; min-height:17px; }
        .stat.ok  { color:#34d399; } .stat.err { color:#f87171; }
    </style></head><body>
    <div class="wrap">
        <div id="off" class="off">
            <div class="ic">📷</div>
            <div class="msg">Bấm "Bật Camera" để bắt đầu</div>
            <div class="sub">Chụp ảnh khuôn mặt đăng ký công nhân</div>
        </div>
        <video id="vid" autoplay playsinline muted></video>
        <img id="prev" alt="preview"/>
        <div id="hud" class="hud">
            <div class="live-badge"><div class="dot"></div><span>LIVE CAMERA</span></div>
            <div class="frame"><div class="scanline"></div></div>
            <div class="guide">Đặt khuôn mặt vào khung</div>
        </div>
        <div id="cb" class="cap-badge">📸 ẢNH ĐÃ CHỤP</div>
        <div id="fl" class="flash"></div>
    </div>
    <div class="ctrl">
        <button id="bOn"  class="btn b-on"  onclick="startCam()">▶️ Bật Camera</button>
        <button id="bCap" class="btn b-cap" style="display:none" onclick="doCapture()">📸 Chụp ảnh</button>
        <button id="bRet" class="btn b-ret" style="display:none" onclick="doRetake()">🔄 Chụp lại</button>
        <button id="bOff" class="btn b-off" style="display:none" onclick="stopCam()">⏹️ Tắt</button>
    </div>
    <div id="st" class="stat">Bật camera để chụp ảnh khuôn mặt công nhân.</div>
    <canvas id="cv" style="display:none;"></canvas>
    <script>
        let stream=null, photo=null;
        const vid=document.getElementById("vid"),
              off=document.getElementById("off"),
              hud=document.getElementById("hud"),
              prev=document.getElementById("prev"),
              cb=document.getElementById("cb"),
              fl=document.getElementById("fl"),
              cv=document.getElementById("cv"),
              st=document.getElementById("st"),
              bOn=document.getElementById("bOn"),
              bCap=document.getElementById("bCap"),
              bRet=document.getElementById("bRet"),
              bOff=document.getElementById("bOff");

        // Khi load, kiểm tra ảnh cũ trong sessionStorage
        try {
            const saved=sessionStorage.getItem("sw_reg_photo");
            if(saved){ photo=saved; showPrev(saved);
                st.textContent="✅ Ảnh đã chụp trước đó. Chụp lại nếu cần."; st.className="stat ok"; }
        } catch(e){}

        async function startCam(){
            try {
                stream=await navigator.mediaDevices.getUserMedia({
                    video:{width:{ideal:1280},height:{ideal:720},facingMode:"user"}, audio:false });
                vid.srcObject=stream; vid.style.display="block"; prev.style.display="none";
                off.style.display="none"; hud.style.display="block"; cb.style.display="none";
                bOn.style.display="none"; bCap.style.display="flex";
                bRet.style.display="none"; bOff.style.display="flex";
                st.textContent="✅ Camera đang hoạt động. Đặt khuôn mặt vào khung rồi bấm Chụp.";
                st.className="stat ok";
            } catch(e){
                st.textContent="❌ Không thể truy cập webcam: "+(e.message||"Vui lòng cấp quyền camera.");
                st.className="stat err";
            }
        }

        function stopCam(){
            if(stream){stream.getTracks().forEach(t=>t.stop()); stream=null;}
            vid.srcObject=null; vid.style.display="block"; prev.style.display="none";
            off.style.display="flex"; hud.style.display="none"; cb.style.display="none";
            bOn.style.display="flex"; bCap.style.display="none";
            bRet.style.display="none"; bOff.style.display="none";
            photo=null;
            try{sessionStorage.removeItem("sw_reg_photo");}catch(e){}
            // Thông báo Streamlit xóa ảnh
            window.parent.postMessage({type:"streamlit:setComponentValue",value:null},"*");
            st.textContent="Camera đã tắt."; st.className="stat";
        }

        function doCapture(){
            if(!stream) return;
            fl.style.opacity="0.9";
            setTimeout(()=>{fl.style.opacity="0";},130);
            const w=vid.videoWidth||640, h=vid.videoHeight||480;
            cv.width=w; cv.height=h;
            const ctx=cv.getContext("2d");
            ctx.translate(w,0); ctx.scale(-1,1); ctx.drawImage(vid,0,0,w,h);
            photo=cv.toDataURL("image/jpeg",0.92);
            try{sessionStorage.setItem("sw_reg_photo",photo);}catch(e){}
            showPrev(photo);
            // Gửi base64 lên Streamlit parent
            window.parent.postMessage({type:"streamlit:setComponentValue",value:photo},"*");
            st.textContent="✅ Đã chụp ảnh thành công! Điền thông tin bên phải rồi bấm Đăng ký.";
            st.className="stat ok";
        }

        function doRetake(){
            prev.style.display="none"; vid.style.display="block";
            hud.style.display="block"; cb.style.display="none";
            bCap.style.display="flex"; bRet.style.display="none";
            photo=null;
            try{sessionStorage.removeItem("sw_reg_photo");}catch(e){}
            window.parent.postMessage({type:"streamlit:setComponentValue",value:null},"*");
            st.textContent="Camera đang hoạt động. Đặt khuôn mặt vào khung rồi bấm Chụp.";
            st.className="stat ok";
        }

        function showPrev(dataUrl){
            prev.src=dataUrl; prev.style.display="block"; vid.style.display="none";
            hud.style.display="none"; cb.style.display="block";
            bCap.style.display="none"; bRet.style.display="flex";
            if(bOff.style.display==="none") bOff.style.display="flex";
        }
    </script></body></html>
    """
    components.html(html, height=415, scrolling=False)


# ──────────────────────────────────────────────
# LOGIN PAGE
# ──────────────────────────────────────────────
def render_login_page():
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("<div style='margin-top:40px'></div>", unsafe_allow_html=True)
        avatar_b64 = _get_avatar_b64()
        logo_html = (
            f"<img src='data:image/png;base64,{avatar_b64}' alt='Safe Worker Logo' "
            f"style='width:84px; height:84px; border-radius:50%; background:#ffffff; padding:2px; "
            f"box-shadow:0 6px 20px rgba(0,0,0,0.4); margin-bottom:12px; object-fit:contain;' />"
            if avatar_b64 else "<div style='font-size:48px;'>🔐</div>"
        )
        st.markdown(f"""
        <div style='text-align:center; margin-bottom:24px;'>
            {logo_html}
            <h2 style='margin:4px 0 4px 0;'>Đăng nhập Quản trị</h2>
            <p style='color:#94a3b8; font-size:14px;'>Hệ thống quản lý Safe Worker</p>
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
            submitted = st.form_submit_button("🚀 Đăng nhập", use_container_width=True,
                                              type="primary")
            if submitted:
                if not username.strip() or not password:
                    st.warning("Vui lòng nhập đủ tên đăng nhập và mật khẩu.")
                else:
                    with st.spinner("Đang xác thực..."):
                        ok, data, msg = login_admin(username.strip(), password)
                        if ok and data:
                            st.session_state["admin_token"] = data.get("access_token")
                            st.session_state["admin_user"] = data.get("admin")
                            st.session_state["_session_restored"] = True
                            st.session_state["_logout_triggered"] = False
                            st.success(f"✅ Chào mừng {data['admin']['full_name']}!")
                            st.rerun()
                        else:
                            st.error(f"❌ {msg}")

        st.divider()
        st.page_link("Home.py", label="← Quay lại màn hình chấm công", icon="🏠")


# ──────────────────────────────────────────────
# TAB: ĐĂNG KÝ CÔNG NHÂN
# ──────────────────────────────────────────────
def render_tab_register():
    st.subheader("➕ Đăng ký công nhân mới")
    st.caption("Chụp ảnh khuôn mặt bằng webcam → Nhập thông tin → Bấm Đăng ký")

    # ── Hiển thị thông báo thành công ──
    if st.session_state.get("register_success"):
        rs = st.session_state["register_success"]
        st.markdown(f"""
        <div class="success-banner">
            <h3>✅ Đăng ký công nhân thành công!</h3>
            <p><strong>Mã công nhân:</strong> {rs.get('worker_code', '')}</p>
            <p><strong>Họ và tên:</strong> {rs.get('full_name', '')}</p>
            <p><strong>Bộ phận:</strong> {rs.get('department') or 'N/A'}</p>
            <p><strong>Ảnh khuôn mặt:</strong> {'✓ Đã lưu vào storage/workers/' if rs.get('face_image') else '⚠ Chưa có'}</p>
            <p><strong>Face Embedding:</strong> Chờ tích hợp ArcFace (Phase 2)</p>
        </div>
        """, unsafe_allow_html=True)

        ca, cb_btn = st.columns(2)
        with ca:
            if st.button("📝 Đăng ký công nhân tiếp theo", use_container_width=True, type="primary"):
                st.session_state["register_success"] = None
                st.session_state["captured_photo_b64"] = None
                st.rerun()
        with cb_btn:
            if st.button("👥 Xem danh sách công nhân", use_container_width=True):
                st.session_state["register_success"] = None
                st.rerun()
        return

    # ── Layout 2 cột: Webcam | Form ──
    col_cam, col_form = st.columns([1, 1], gap="large")

    # ════════════════════════════════════
    # CỘT TRÁI: WEBCAM
    # ════════════════════════════════════
    with col_cam:
        st.markdown('<div class="section-title">📷 Chụp ảnh khuôn mặt</div>', unsafe_allow_html=True)

        # Hiển thị trạng thái ảnh hiện tại
        has_photo = bool(st.session_state.get("captured_photo_b64"))
        if has_photo:
            st.success("✅ Đã có ảnh khuôn mặt")
            # Hiển thị ảnh preview
            try:
                img_bytes = base64.b64decode(st.session_state["captured_photo_b64"])
                st.image(img_bytes, caption="Ảnh đã chụp", use_container_width=True)
            except Exception:
                pass
            if st.button("🔄 Chụp lại ảnh", use_container_width=True):
                st.session_state["captured_photo_b64"] = None
                st.rerun()
        else:
            # Hiển thị webcam HTML5 live preview + hướng dẫn
            render_register_webcam()

            st.markdown('<div class="hint-text">⬆️ Webcam HTML5/WebRTC — Bật camera và bấm "Chụp ảnh"</div>',
                        unsafe_allow_html=True)

            cam_photo = None  # st.camera_input đã tắt — dùng webcam HTML5 bên trên

            if cam_photo is not None:
                photo_bytes = cam_photo.getvalue()
                st.session_state["captured_photo_b64"] = base64.b64encode(photo_bytes).decode("utf-8")
                st.rerun()



    # ════════════════════════════════════
    # CỘT PHẢI: FORM THÔNG TIN
    # ════════════════════════════════════
    with col_form:
        st.markdown('<div class="section-title">📋 Thông tin hồ sơ công nhân</div>', unsafe_allow_html=True)

        with st.form("form_register_worker", clear_on_submit=False):
            worker_code = st.text_input(
                "Mã công nhân *",
                placeholder="VD: CN001, CN002...",
                max_chars=50,
                help="Mã duy nhất trong hệ thống, tự động viết hoa"
            )

            full_name = st.text_input(
                "Họ và tên *",
                placeholder="Nguyễn Văn A",
                max_chars=100
            )

            r1c1, r1c2 = st.columns(2)
            with r1c1:
                dob = st.date_input(
                    "Ngày sinh",
                    value=None,
                    min_value=date(1950, 1, 1),
                    max_value=date.today(),
                    format="DD/MM/YYYY"
                )
            with r1c2:
                gender = st.selectbox(
                    "Giới tính",
                    options=["", "Nam", "Nữ", "Khác"],
                    index=0
                )

            phone = st.text_input(
                "Số điện thoại",
                placeholder="0901234567",
                max_chars=20
            )

            r2c1, r2c2 = st.columns(2)
            with r2c1:
                department = st.text_input(
                    "Bộ phận *",
                    placeholder="VD: Xây dựng, Cơ khí...",
                    max_chars=100
                )
            with r2c2:
                position = st.text_input(
                    "Chức vụ",
                    placeholder="VD: Công nhân, Tổ trưởng...",
                    max_chars=100
                )

            hire_date = st.date_input(
                "Ngày vào làm",
                value=date.today(),
                format="DD/MM/YYYY"
            )

            worker_status = st.selectbox(
                "Trạng thái",
                options=["ACTIVE", "INACTIVE", "SUSPENDED"],
                index=0,
                format_func=lambda x: {
                    "ACTIVE": "🟢 Đang làm việc",
                    "INACTIVE": "⚪ Đã nghỉ việc",
                    "SUSPENDED": "🔴 Tạm ngưng"
                }.get(x, x)
            )

            st.divider()
            submitted = st.form_submit_button(
                "🚀 ĐĂNG KÝ CÔNG NHÂN",
                use_container_width=True,
                type="primary"
            )

            if submitted:
                # ── VALIDATION ──
                errors = []

                wc = worker_code.strip().upper() if worker_code else ""
                fn = full_name.strip() if full_name else ""
                dept = department.strip() if department else ""
                ph = phone.strip() if phone else ""

                if not wc:
                    errors.append("❌ Mã công nhân không được để trống.")
                if not fn:
                    errors.append("❌ Vui lòng nhập họ tên.")
                if not dept:
                    errors.append("❌ Bộ phận không được để trống.")
                if ph and not validate_phone(ph):
                    errors.append("❌ Số điện thoại không hợp lệ (VD: 0901234567).")
                if not st.session_state.get("captured_photo_b64"):
                    errors.append("❌ Vui lòng chụp ảnh công nhân.")

                if errors:
                    for e in errors:
                        st.error(e)
                else:
                    # Kiểm tra mã trùng
                    chk_ok, chk_exists = check_worker_code_exists(wc)
                    if chk_ok and chk_exists:
                        st.error("❌ Mã công nhân đã tồn tại trong hệ thống.")
                    else:
                        photo_b64 = st.session_state["captured_photo_b64"]
                        payload = {
                            "worker_code": wc,
                            "full_name": fn,
                            "date_of_birth": str(dob) if dob else None,
                            "gender": gender if gender else None,
                            "phone": ph if ph else None,
                            "department": dept,
                            "position": position.strip() if position else None,
                            "hire_date": str(hire_date) if hire_date else None,
                            "status": worker_status,
                            "face_image_base64": f"data:image/jpeg;base64,{photo_b64}"
                        }
                        with st.spinner("⏳ Đang đăng ký công nhân..."):
                            ok, result, msg = register_worker(payload)

                        if ok and result:
                            st.session_state["register_success"] = result.get("data", {})
                            st.session_state["captured_photo_b64"] = None
                            st.rerun()
                        else:
                            st.error(f"❌ {msg}")


# ──────────────────────────────────────────────
# TAB: DANH SÁCH CÔNG NHÂN
# ──────────────────────────────────────────────
def render_tab_workers():
    st.subheader("👥 Danh sách công nhân")

    # ── Controls bar ──
    ctrl1, ctrl2, ctrl3 = st.columns([3, 1, 1])
    with ctrl3:
        if st.button("🔄 Làm mới", key="refresh_workers", use_container_width=True):
            st.rerun()
    with ctrl2:
        search_kw = st.text_input("🔍 Tìm kiếm", placeholder="Mã / Tên / Bộ phận...",
                                   label_visibility="collapsed", key="search_workers")

    # ── Fetch data ──
    list_ok, list_data, list_msg = get_workers_list(limit=200)
    if not list_ok:
        st.error(f"⚠️ {list_msg}")
        return

    workers = list_data.get("data", []) if list_data else []
    total   = list_data.get("total", 0) if list_data else 0

    if search_kw:
        kw = search_kw.lower()
        workers = [w for w in workers if
                   kw in w.get("worker_code", "").lower() or
                   kw in w.get("full_name", "").lower() or
                   kw in (w.get("department") or "").lower()]

    st.info(
        f"📊 Tổng: **{total}** công nhân" +
        (f" · Hiển thị: **{len(workers)}** kết quả" if search_kw else "")
    )

    if not workers:
        st.markdown("""
        <div style="text-align:center; padding:48px; color:#64748b;">
            <div style="font-size:52px; margin-bottom:12px;">📭</div>
            <div style="font-size:16px;">Chưa có công nhân nào được đăng ký.</div>
            <div style="font-size:13px; margin-top:6px;">
                Chuyển sang tab <strong>Đăng ký công nhân</strong> để bắt đầu.
            </div>
        </div>
        """, unsafe_allow_html=True)
        return

    # ── Column widths: Ảnh | Mã | Họ tên | Bộ phận | Chức vụ | Ngày sinh | SĐT | Trạng thái | Ngày ĐK | Thao tác
    COL_W = [0.7, 1.2, 2, 1.5, 1.5, 1.2, 1.2, 1.3, 1.1, 0.8]
    HEADERS = ["Ảnh", "Mã CN", "Họ và tên", "Bộ phận", "Chức vụ",
               "Ngày sinh", "SĐT", "Trạng thái", "Ngày ĐK", ""]

    # ── Header row ──
    hd_cols = st.columns(COL_W)
    for col, lbl in zip(hd_cols, HEADERS):
        col.markdown(
            f"<span style='font-size:12px; font-weight:700; color:#64748b; "
            f"text-transform:uppercase; letter-spacing:.5px;'>{lbl}</span>",
            unsafe_allow_html=True
        )
    st.markdown("<hr style='margin:4px 0 8px 0; border-color:#1e293b;'>", unsafe_allow_html=True)

    # ── Data rows ──
    for w in workers:
        wid = w["id"]
        row = st.columns(COL_W)

        # Ảnh
        with row[0]:
            face_img = w.get("face_image")
            if face_img:
                img_path = PROJECT_ROOT / face_img
                if img_path.exists():
                    st.image(str(img_path), width=52)
                else:
                    st.markdown('<div style="font-size:32px;text-align:center;">👤</div>',
                                unsafe_allow_html=True)
            else:
                st.markdown('<div style="font-size:32px;text-align:center;">👤</div>',
                            unsafe_allow_html=True)

        # Mã CN
        with row[1]:
            st.markdown(f"`{w.get('worker_code','')}`")

        # Họ và tên
        with row[2]:
            st.markdown(f"**{w.get('full_name','')}**")

        # Bộ phận
        with row[3]:
            st.markdown(w.get("department") or "—")

        # Chức vụ
        with row[4]:
            pos = w.get("position") or "—"
            st.markdown(
                f"<span style='color:#94a3b8; font-size:13px;'>{pos}</span>",
                unsafe_allow_html=True
            )

        # Ngày sinh
        with row[5]:
            st.markdown(
                f"<span style='font-size:13px;'>{fmt_date(w.get('date_of_birth'))}</span>",
                unsafe_allow_html=True
            )

        # SĐT
        with row[6]:
            phone = w.get("phone") or "—"
            st.markdown(
                f"<span style='font-size:13px;'>{phone}</span>",
                unsafe_allow_html=True
            )

        # Trạng thái
        with row[7]:
            _status_map = {
                "ACTIVE":    "🟢 Đang làm việc",
                "INACTIVE":  "⚪ Đã nghỉ",
                "SUSPENDED": "🔴 Tạm ngưng",
            }
            st.markdown(_status_map.get(w.get("status", ""), w.get("status", "—")))

        # Ngày ĐK
        with row[8]:
            created = w.get("created_at", "")
            if created:
                try:
                    dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
                    st.markdown(
                        f"<span style='font-size:12px; color:#64748b;'>{dt.strftime('%d/%m/%Y')}</span>",
                        unsafe_allow_html=True
                    )
                except Exception:
                    st.markdown(
                        f"<span style='font-size:12px; color:#64748b;'>{created[:10]}</span>",
                        unsafe_allow_html=True
                    )
            else:
                st.markdown("—")

        # Thao tác
        with row[9]:
            if st.button("🔍", key=f"view_{wid}", help="Xem / Sửa chi tiết"):
                st.session_state[f"expand_{wid}"] = not st.session_state.get(f"expand_{wid}", False)
                st.rerun()
            if st.button("🗑️", key=f"del_{wid}", help="Xóa công nhân"):
                st.session_state[f"del_confirm_{wid}"] = True
                st.rerun()

        # ── Xác nhận xóa ──
        if st.session_state.get(f"del_confirm_{wid}"):
            st.warning(
                f"⚠️ Bạn có chắc muốn xóa **{w['worker_code']} - {w['full_name']}**? Không thể hoàn tác!"
            )
            dc1, dc2, _ = st.columns([1, 1, 3])
            with dc1:
                if st.button("✅ Xác nhận xóa", key=f"del_yes_{wid}", type="primary"):
                    del_ok, _, del_msg = delete_worker(wid)
                    if del_ok:
                        st.success(f"✅ Đã xóa {w['worker_code']}")
                        st.session_state.pop(f"del_confirm_{wid}", None)
                        st.rerun()
                    else:
                        st.error(f"❌ {del_msg}")
            with dc2:
                if st.button("❌ Hủy", key=f"del_no_{wid}"):
                    st.session_state.pop(f"del_confirm_{wid}", None)
                    st.rerun()

        # ── Chi tiết / Sửa ──
        if st.session_state.get(f"expand_{wid}"):
            with st.expander(
                f"📋 Chi tiết & Chỉnh sửa: {w['worker_code']} — {w['full_name']}",
                expanded=True
            ):
                det_ok, det, _ = get_worker_detail(wid)
                if not det_ok or not det:
                    st.error("Không thể tải thông tin công nhân.")
                else:
                    with st.form(f"edit_form_{wid}"):
                        ec1, ec2 = st.columns(2)
                        with ec1:
                            e_code = st.text_input("Mã công nhân", value=det.get("worker_code", ""),
                                                   disabled=True, key=f"e_code_{wid}")
                            e_name = st.text_input("Họ và tên *", value=det.get("full_name", ""),
                                                   key=f"e_name_{wid}")
                            try:
                                dob_val = date.fromisoformat(det["date_of_birth"]) if det.get("date_of_birth") else None
                            except Exception:
                                dob_val = None
                            e_dob = st.date_input("Ngày sinh", value=dob_val,
                                                  format="DD/MM/YYYY", key=f"e_dob_{wid}")
                            e_gender = st.selectbox("Giới tính",
                                                    options=["", "Nam", "Nữ", "Khác"],
                                                    index=["", "Nam", "Nữ", "Khác"].index(
                                                        det.get("gender") or ""),
                                                    key=f"e_gender_{wid}")
                        with ec2:
                            e_phone = st.text_input("Số điện thoại", value=det.get("phone") or "",
                                                    key=f"e_phone_{wid}")
                            e_dept = st.text_input("Bộ phận *", value=det.get("department") or "",
                                                   key=f"e_dept_{wid}")
                            e_pos = st.text_input("Chức vụ", value=det.get("position") or "",
                                                  key=f"e_pos_{wid}")
                            try:
                                hd_val = date.fromisoformat(det["hire_date"]) if det.get("hire_date") else date.today()
                            except Exception:
                                hd_val = date.today()
                            e_hire = st.date_input("Ngày vào làm", value=hd_val,
                                                   format="DD/MM/YYYY", key=f"e_hire_{wid}")
                            e_status = st.selectbox("Trạng thái",
                                                    options=["ACTIVE", "INACTIVE", "SUSPENDED"],
                                                    index=["ACTIVE", "INACTIVE", "SUSPENDED"].index(
                                                        det.get("status", "ACTIVE")),
                                                    format_func=lambda x: {
                                                        "ACTIVE": "🟢 Đang làm việc",
                                                        "INACTIVE": "⚪ Đã nghỉ",
                                                        "SUSPENDED": "🔴 Tạm ngưng"
                                                    }.get(x, x),
                                                    key=f"e_status_{wid}")

                        face_path = det.get("face_image")
                        if face_path:
                            full_img_path = PROJECT_ROOT / face_path
                            if full_img_path.exists():
                                st.image(str(full_img_path), caption="Ảnh khuôn mặt hiện tại", width=140)

                        ef1, ef2 = st.columns(2)
                        with ef1:
                            save_btn = st.form_submit_button("💾 Lưu thay đổi", type="primary",
                                                             use_container_width=True)
                        with ef2:
                            close_btn = st.form_submit_button("✖️ Đóng", use_container_width=True)

                        if save_btn:
                            upd_err = []
                            if not e_name.strip():
                                upd_err.append("Họ tên không được để trống.")
                            if not e_dept.strip():
                                upd_err.append("Bộ phận không được để trống.")
                            if e_phone and not validate_phone(e_phone):
                                upd_err.append("Số điện thoại không hợp lệ.")
                            if upd_err:
                                for ue in upd_err:
                                    st.error(f"❌ {ue}")
                            else:
                                upd_payload = {
                                    "full_name":    e_name.strip(),
                                    "date_of_birth": str(e_dob) if e_dob else None,
                                    "gender":       e_gender if e_gender else None,
                                    "phone":        e_phone.strip() if e_phone else None,
                                    "department":   e_dept.strip(),
                                    "position":     e_pos.strip() if e_pos else None,
                                    "hire_date":    str(e_hire) if e_hire else None,
                                    "status":       e_status,
                                }
                                upd_ok, _, upd_msg = update_worker(wid, upd_payload)
                                if upd_ok:
                                    st.success("✅ Đã cập nhật thông tin công nhân!")
                                    st.session_state.pop(f"expand_{wid}", None)
                                    st.rerun()
                                else:
                                    st.error(f"❌ {upd_msg}")

                        if close_btn:
                            st.session_state.pop(f"expand_{wid}", None)
                            st.rerun()

        st.markdown("<hr style='margin:2px 0; border-color:#1e293b;'>", unsafe_allow_html=True)



# ──────────────────────────────────────────────
# TAB: TỔNG QUAN

# ──────────────────────────────────────────────
def render_tab_overview(worker_count: int):
    st.subheader("📊 Tổng quan hệ thống")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### 👷 Quản lý công nhân")
        st.write("Đăng ký hồ sơ công nhân, tải ảnh khuôn mặt, quản lý trạng thái làm việc.")
        st.metric("Công nhân đã đăng ký", str(worker_count))
    with c2:
        st.markdown("#### 🤖 Tích hợp AI (Phase 2)")
        st.write("Nhận diện khuôn mặt, kiểm tra liveness, phát hiện PPE tự động.")
        st.warning("⚠️ Các model AI chưa tích hợp. Đang ở Phase 1 (lưu ảnh cơ bản).")

    st.divider()
    st.markdown("#### 🗺️ Roadmap tích hợp AI")
    road_c1, road_c2, road_c3 = st.columns(3)
    with road_c1:
        st.markdown("""
        **🔍 YOLOv11 (Face Detection)**
        - Phát hiện khuôn mặt trong ảnh
        - Kiểm tra góc chụp và ánh sáng
        - Phát hiện PPE (mũ, áo phản quang)
        - *Chờ: `models/yolo/best.pt`*
        """)
    with road_c2:
        st.markdown("""
        **🛡️ MiniFASNet (Liveness)**
        - Chống giả mạo bằng ảnh/video
        - Phân biệt người thật vs màn hình
        - Điểm số 0.0 – 1.0
        - *Chờ: `models/minifasnet/`*
        """)
    with road_c3:
        st.markdown("""
        **🔐 ArcFace (Face Recognition)**
        - Trích xuất embedding 512-dim
        - So sánh cosine similarity
        - Nhận diện công nhân tự động
        - *Chờ: `models/arcface/`*
        """)


# ──────────────────────────────────────────────
# TAB: TÀI KHOẢN
# ──────────────────────────────────────────────
def render_tab_account(admin: dict):
    st.subheader("👤 Thông tin tài khoản quản trị")
    c1, c2 = st.columns(2)
    with c1:
        st.text_input("ID", value=str(admin.get("id", "")), disabled=True)
        st.text_input("Tên đăng nhập", value=admin.get("username", ""), disabled=True)
    with c2:
        st.text_input("Họ và tên", value=admin.get("full_name", ""), disabled=True)
        st.text_input("Tạo lúc", value=str(admin.get("created_at", "")), disabled=True)
    st.caption("Mật khẩu được mã hóa PBKDF2-HMAC-SHA256. Liên hệ sysadmin để đổi mật khẩu.")


# ──────────────────────────────────────────────
# TAB: HỆ THỐNG
# ──────────────────────────────────────────────
def render_tab_system():
    st.subheader("⚙️ Tình trạng hệ thống")
    backend_ok, health_msg = check_backend_health()

    s1, s2 = st.columns(2)
    with s1:
        st.markdown("**🖥️ Backend & Database**")
        if backend_ok:
            st.success(f"✅ FastAPI Backend: http://127.0.0.1:8000")
        else:
            st.error(f"❌ {health_msg}")
        st.info("🗄️ MySQL: `safe_worker` @ 127.0.0.1:3306")
        st.info("🔐 JWT Auth: HMAC-SHA256 / 24h expiry")

    with s2:
        st.markdown("**🤖 Modules AI**")
        ai_items = [
            ("YOLOv11", "models/yolo/", "Face Detection + PPE"),
            ("MiniFASNet", "models/minifasnet/", "Liveness Detection"),
            ("ArcFace", "models/arcface/", "Face Embedding"),
        ]
        for name, path, desc in ai_items:
            model_dir = PROJECT_ROOT / path
            has_model = any(model_dir.glob("*.pt")) or any(model_dir.glob("*.onnx")) or any(model_dir.glob("*.pth"))
            icon = "✅" if has_model else "⏳"
            status_txt = "Sẵn sàng" if has_model else "Chưa có weights"
            st.markdown(f"{icon} **{name}** — {desc} `({status_txt})`")

    st.divider()
    st.markdown("**📁 Storage**")
    sc1, sc2 = st.columns(2)
    with sc1:
        workers_dir = PROJECT_ROOT / "storage" / "workers"
        worker_imgs = list(workers_dir.glob("*.jpg")) if workers_dir.exists() else []
        st.metric("Ảnh công nhân", len(worker_imgs), help="storage/workers/")
    with sc2:
        att_dir = PROJECT_ROOT / "storage" / "attendance"
        att_imgs = list(att_dir.glob("*.jpg")) if att_dir.exists() else []
        st.metric("Ảnh chấm công", len(att_imgs), help="storage/attendance/")


# ══════════════════════════════════════════════
# MAIN RENDER
# ══════════════════════════════════════════════
if not st.session_state["admin_user"]:
    render_login_page()

else:
    admin = st.session_state["admin_user"]

    # Đồng bộ lưu token vào Cookie & localStorage để F5 / reload trang không bị bắt đăng nhập lại
    _curr_token = st.session_state.get("admin_token", "")
    if _curr_token:
        components.html(f"""
        <script>
        (function() {{
            try {{
                const tk = "{_curr_token}";
                document.cookie = "sw_admin_token=" + encodeURIComponent(tk) + "; path=/; max-age=86400; SameSite=Lax";
                if (window.parent) {{
                    try {{ window.parent.document.cookie = "sw_admin_token=" + encodeURIComponent(tk) + "; path=/; max-age=86400; SameSite=Lax"; }} catch(e){{}}
                    try {{ window.parent.localStorage.setItem('sw_admin_token', tk); }} catch(e){{}}
                }}
                localStorage.setItem('sw_admin_token', tk);
            }} catch(e) {{
                console.error("Token sync error:", e);
            }}
        }})();
        </script>
        """, height=0)

    # Header
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
    avatar_b64 = _get_avatar_b64()
    logo_header_html = (
        f"<img src='data:image/png;base64,{avatar_b64}' alt='Logo' "
        f"style='width:52px; height:52px; border-radius:50%; background:#ffffff; padding:2px; "
        f"box-shadow:0 4px 14px rgba(0,0,0,0.3); flex-shrink:0; object-fit:contain;' />"
        if avatar_b64 else ""
    )
    st.markdown(f"""
    <div class="admin-header">
        <div style="display:flex; justify-content:space-between; align-items:center;">
            <div style="display:flex; align-items:center; gap:16px;">
                {logo_header_html}
                <div>
                    <h1>Quản trị Safe Worker</h1>
                    <p>Xin chào, <strong>{admin.get('full_name','')}</strong>
                       (@{admin.get('username','')}) &nbsp;·&nbsp; {now_str}</p>
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Nút đăng xuất trên sidebar
    with st.sidebar:
        if _AVATAR_PATH.exists():
            st.image(str(_AVATAR_PATH), width=68)
        st.markdown("### Safe Worker Admin")
        st.markdown(f"👤 **{admin.get('full_name', '')}**")
        st.markdown(f"<small>@{admin.get('username', '')}</small>", unsafe_allow_html=True)
        st.divider()
        if st.button("🚪 Đăng xuất", use_container_width=True, type="secondary"):
            do_logout()
        st.divider()
        st.page_link("Home.py", label="🏠 Màn hình Chấm công", icon="🏠")
        st.markdown("""
        <div style="font-size:11px; color:#64748b; margin-top:12px;">
            <strong>Phase 1</strong> — Đăng ký công nhân<br>
            <em>Phase 2</em> — AI (YOLOv11/ArcFace)<br>
            <em>Phase 3</em> — Chấm công tự động
        </div>
        """, unsafe_allow_html=True)

    # Metrics nhanh
    worker_count = 0
    try:
        ok, wdata, _ = get_workers_list(limit=1)
        if ok and wdata:
            worker_count = wdata.get("total", 0)
    except Exception:
        pass

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("👥 Tổng công nhân", worker_count)
    m2.metric("📋 Chấm công hôm nay", "—", help="Phase 3")
    m3.metric("🦺 Tuân thủ PPE", "—", help="Phase 2")
    m4.metric("🟢 Backend", "Online")

    st.write("")

    # Tabs
    tabs = st.tabs([
        "➕ Đăng ký công nhân",
        "👥 Danh sách công nhân",
        "📊 Tổng quan",
        "👤 Tài khoản",
        "⚙️ Hệ thống",
    ])

    with tabs[0]:
        render_tab_register()

    with tabs[1]:
        render_tab_workers()

    with tabs[2]:
        render_tab_overview(worker_count)

    with tabs[3]:
        render_tab_account(admin)

    with tabs[4]:
        render_tab_system()
