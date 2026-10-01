"""
Register Webcam Component - HTML5/WebRTC Webcam cho trang Đăng ký Công nhân.

Cách hoạt động:
- Hiển thị live video từ webcam trong iframe (HTML5/WebRTC).
- Khi người dùng bấm "Chụp ảnh", ảnh được vẽ lên canvas → chuyển sang base64.
- Ảnh base64 được lưu vào window.localStorage với key "register_captured_photo".
- Streamlit đọc lại ảnh từ localStorage qua st_javascript (nếu có) hoặc
  dùng st.camera_input() làm fallback chính thức.

NOTE: Component này được dùng để hiển thị live video preview đẹp.
Việc lấy ảnh thực tế để gửi API được xử lý qua st.camera_input() bên dưới.
"""

import streamlit.components.v1 as components


def render_register_webcam_preview(height: int = 420) -> None:
    """
    Hiển thị live video webcam với giao diện đẹp.
    Có các nút: Bật Camera, Tắt Camera.
    Đây là live preview — việc chụp ảnh thực tế dùng st.camera_input() bên dưới.
    """
    html_code = """
    <!DOCTYPE html>
    <html lang="vi">
    <head>
        <meta charset="UTF-8">
        <style>
            * { box-sizing: border-box; margin: 0; padding: 0;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif; }
            body {
                background: transparent;
                color: #f8fafc;
                display: flex;
                flex-direction: column;
                align-items: center;
                width: 100%;
                overflow: hidden;
            }
            .cam-wrap {
                position: relative;
                width: 100%;
                max-width: 500px;
                height: 330px;
                background: #090d16;
                border: 2px solid #334155;
                border-radius: 14px;
                overflow: hidden;
                display: flex;
                justify-content: center;
                align-items: center;
            }
            video {
                width: 100%; height: 100%;
                object-fit: cover;
                transform: scaleX(-1);
            }
            .off-screen {
                position: absolute; inset: 0;
                background: #090d16;
                display: flex; flex-direction: column;
                justify-content: center; align-items: center;
                color: #64748b; z-index: 5;
            }
            .off-screen .icon { font-size: 44px; margin-bottom: 10px; color: #475569; }
            .off-screen .msg { font-size: 14px; font-weight: 600; color: #94a3b8; }
            .off-screen .hint { font-size: 12px; color: #64748b; margin-top: 6px; }
            .hud { position: absolute; inset: 0; pointer-events: none; z-index: 10; display: none; }
            .live-badge {
                position: absolute; top: 10px; left: 10px;
                background: rgba(15,23,42,0.85); border: 1px solid #22c55e;
                color: #22c55e; font-size: 11px; font-weight: 700;
                padding: 3px 10px; border-radius: 20px;
                display: flex; align-items: center; gap: 6px;
            }
            .live-dot {
                width: 7px; height: 7px;
                background: #22c55e; border-radius: 50%;
                animation: pulse 1.5s infinite;
            }
            @keyframes pulse {
                0%,100% { opacity: 1; transform: scale(1); }
                50% { opacity: 0.3; transform: scale(0.85); }
            }
            .face-frame {
                position: absolute; top: 50%; left: 50%;
                transform: translate(-50%, -50%);
                width: 170px; height: 210px;
                border: 2px dashed rgba(56,189,248,0.6);
                border-radius: 50% 50% 50% 50% / 60% 60% 40% 40%;
                box-shadow: 0 0 18px rgba(56,189,248,0.12);
            }
            .face-guide {
                position: absolute; bottom: 12px; left: 50%;
                transform: translateX(-50%);
                background: rgba(15,23,42,0.8);
                border: 1px solid #334155;
                color: #94a3b8; font-size: 11px;
                padding: 4px 12px; border-radius: 10px;
                white-space: nowrap;
            }
            .ctrl {
                margin-top: 12px;
                display: flex; gap: 10px;
                width: 100%; max-width: 500px;
                justify-content: center;
            }
            .btn {
                flex: 1; padding: 11px 14px;
                font-size: 14px; font-weight: 700;
                border: none; border-radius: 9px;
                cursor: pointer; transition: all 0.2s;
                display: flex; align-items: center; justify-content: center; gap: 6px;
            }
            .btn:active { transform: scale(0.97); }
            .btn-start { background: linear-gradient(135deg,#0284c7,#0369a1); color: #fff; }
            .btn-start:hover { background: linear-gradient(135deg,#0369a1,#075985); }
            .btn-stop { background: linear-gradient(135deg,#64748b,#475569); color: #fff; }
            .btn-stop:hover { background: linear-gradient(135deg,#475569,#334155); }
            .btn:disabled { opacity: 0.5; cursor: not-allowed; transform: none; }
            .status {
                margin-top: 8px; width: 100%; max-width: 500px;
                text-align: center; font-size: 12px; color: #94a3b8; min-height: 18px;
            }
            .status.ok { color: #34d399; }
            .status.err { color: #f87171; }
        </style>
    </head>
    <body>
        <div class="cam-wrap">
            <div id="off" class="off-screen">
                <div class="icon">📷</div>
                <div class="msg">Webcam chưa bật</div>
                <div class="hint">Bấm nút "Bật Camera" bên dưới để xem trực tiếp</div>
            </div>
            <video id="vid" autoplay playsinline muted></video>
            <div id="hud" class="hud">
                <div class="live-badge">
                    <div class="live-dot"></div>
                    <span>LIVE</span>
                </div>
                <div class="face-frame"></div>
                <div class="face-guide">Đặt khuôn mặt vào khung oval</div>
            </div>
        </div>
        <div class="ctrl">
            <button id="btnOn" class="btn btn-start" onclick="startCam()">▶️ Bật Camera</button>
            <button id="btnOff" class="btn btn-stop" onclick="stopCam()" style="display:none;">⏹️ Tắt Camera</button>
        </div>
        <div id="st" class="status"></div>
        <script>
            let stream = null;
            const vid = document.getElementById("vid");
            const off = document.getElementById("off");
            const hud = document.getElementById("hud");
            const btnOn = document.getElementById("btnOn");
            const btnOff = document.getElementById("btnOff");
            const st = document.getElementById("st");

            async function startCam() {
                try {
                    stream = await navigator.mediaDevices.getUserMedia({
                        video: { width:{ideal:1280}, height:{ideal:720}, facingMode:"user" },
                        audio: false
                    });
                    vid.srcObject = stream;
                    off.style.display = "none";
                    hud.style.display = "block";
                    btnOn.style.display = "none";
                    btnOff.style.display = "flex";
                    st.textContent = "✅ Camera đang hoạt động. Sau đó dùng nút chụp ảnh bên dưới.";
                    st.className = "status ok";
                } catch(e) {
                    st.textContent = "❌ Không thể truy cập webcam: " + (e.message || "Vui lòng cấp quyền camera.");
                    st.className = "status err";
                }
            }

            function stopCam() {
                if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; }
                vid.srcObject = null;
                off.style.display = "flex";
                hud.style.display = "none";
                btnOn.style.display = "flex";
                btnOff.style.display = "none";
                st.textContent = "Camera đã tắt.";
                st.className = "status";
            }
        </script>
    </body>
    </html>
    """
    components.html(html_code, height=height, scrolling=False)


def render_full_capture_webcam(height: int = 510) -> None:
    """
    Webcam component đầy đủ: Bật → Chụp → Preview → Chụp lại.
    Lưu ảnh base64 vào sessionStorage["sw_photo"] để trang đọc lại.
    Đây là phiên bản dùng streamlit-javascript để truyền dữ liệu.
    """
    html_code = """
    <!DOCTYPE html>
    <html lang="vi">
    <head>
        <meta charset="UTF-8">
        <style>
            * { box-sizing: border-box; margin: 0; padding: 0;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif; }
            body {
                background: transparent; color: #f8fafc;
                display: flex; flex-direction: column;
                align-items: center; width: 100%; overflow: hidden;
            }
            .cam-wrap {
                position: relative; width: 100%; max-width: 480px; height: 310px;
                background: #090d16; border: 2px solid #334155; border-radius: 14px;
                overflow: hidden; display: flex; justify-content: center; align-items: center;
            }
            video, #preview {
                width: 100%; height: 100%; object-fit: cover; transform: scaleX(-1);
            }
            #preview { display: none; }
            .off-screen {
                position: absolute; inset: 0; background: #090d16;
                display: flex; flex-direction: column;
                justify-content: center; align-items: center; z-index: 5;
            }
            .off-screen .icon { font-size: 40px; margin-bottom: 8px; color: #475569; }
            .off-screen .msg { font-size: 14px; font-weight: 600; color: #94a3b8; }
            .hud { position: absolute; inset: 0; pointer-events: none; z-index: 10; display: none; }
            .live-badge {
                position: absolute; top: 10px; left: 10px;
                background: rgba(15,23,42,0.85); border: 1px solid #22c55e;
                color: #22c55e; font-size: 11px; font-weight: 700;
                padding: 3px 10px; border-radius: 20px;
                display: flex; align-items: center; gap: 6px;
            }
            .live-dot { width: 7px; height: 7px; background: #22c55e; border-radius: 50%; animation: pulse 1.5s infinite; }
            @keyframes pulse { 0%,100%{opacity:1;transform:scale(1);} 50%{opacity:0.3;transform:scale(0.85);} }
            .face-frame {
                position: absolute; top: 50%; left: 50%;
                transform: translate(-50%,-55%);
                width: 150px; height: 190px;
                border: 2px dashed rgba(56,189,248,0.6);
                border-radius: 50% 50% 50% 50% / 60% 60% 40% 40%;
            }
            .scan { position: absolute; width: 100%; height: 2px;
                background: linear-gradient(90deg,transparent,#38bdf8,transparent);
                box-shadow: 0 0 6px #38bdf8;
                animation: scan 2s infinite ease-in-out; }
            @keyframes scan { 0%{top:0%;opacity:0.2;} 50%{opacity:1;} 100%{top:98%;opacity:0.2;} }
            .captured-badge {
                position: absolute; top: 10px; left: 10px;
                background: rgba(15,23,42,0.85); border: 1px solid #38bdf8;
                color: #38bdf8; font-size: 11px; font-weight: 700;
                padding: 3px 10px; border-radius: 20px; display: none; z-index: 15;
            }
            .flash { position: absolute; inset: 0; background: white; opacity: 0;
                pointer-events: none; z-index: 20; transition: opacity 0.12s ease-out; }
            .ctrl { margin-top: 12px; display: flex; gap: 8px; width: 100%; max-width: 480px; }
            .btn {
                flex: 1; padding: 11px 10px; font-size: 13px; font-weight: 700;
                border: none; border-radius: 9px; cursor: pointer; transition: all 0.2s;
                display: flex; align-items: center; justify-content: center; gap: 5px;
            }
            .btn:active { transform: scale(0.97); }
            .btn:disabled { opacity: 0.45; cursor: not-allowed; transform: none; }
            .btn-on { background: linear-gradient(135deg,#0284c7,#0369a1); color: #fff; }
            .btn-capture { background: linear-gradient(135deg,#10b981,#059669); color: #fff; }
            .btn-retake { background: linear-gradient(135deg,#f59e0b,#d97706); color: #fff; }
            .btn-off { background: linear-gradient(135deg,#64748b,#475569); color: #fff; }
            .status { margin-top: 8px; width: 100%; max-width: 480px;
                text-align: center; font-size: 12px; color: #94a3b8; min-height: 18px; }
            .status.ok { color: #34d399; } .status.err { color: #f87171; }
        </style>
    </head>
    <body>
        <div class="cam-wrap">
            <div id="off" class="off-screen">
                <div class="icon">📷</div>
                <div class="msg">Bấm "Bật Camera" để bắt đầu chụp ảnh</div>
            </div>
            <video id="vid" autoplay playsinline muted></video>
            <img id="preview" alt="Ảnh vừa chụp"/>
            <div id="hud" class="hud">
                <div class="live-badge"><div class="live-dot"></div><span>LIVE CAMERA</span></div>
                <div class="face-frame"><div class="scan"></div></div>
            </div>
            <div id="capBadge" class="captured-badge">📸 ẢNH ĐÃ CHỤP</div>
            <div id="flash" class="flash"></div>
        </div>
        <div class="ctrl">
            <button id="btnOn" class="btn btn-on" onclick="startCam()">▶️ Bật Camera</button>
            <button id="btnCap" class="btn btn-capture" style="display:none;" onclick="doCapture()">📸 Chụp ảnh</button>
            <button id="btnRet" class="btn btn-retake" style="display:none;" onclick="doRetake()">🔄 Chụp lại</button>
            <button id="btnOff" class="btn btn-off" style="display:none;" onclick="stopCam()">⏹️ Tắt</button>
        </div>
        <div id="st" class="status">Chưa có ảnh. Bật camera để chụp ảnh đăng ký công nhân.</div>
        <canvas id="cv" style="display:none;"></canvas>
        <script>
            let stream = null;
            let photoData = null;
            const vid = document.getElementById("vid");
            const off = document.getElementById("off");
            const hud = document.getElementById("hud");
            const preview = document.getElementById("preview");
            const capBadge = document.getElementById("capBadge");
            const flash = document.getElementById("flash");
            const cv = document.getElementById("cv");
            const st = document.getElementById("st");
            const btnOn = document.getElementById("btnOn");
            const btnCap = document.getElementById("btnCap");
            const btnRet = document.getElementById("btnRet");
            const btnOff = document.getElementById("btnOff");

            // Đọc ảnh đã lưu khi load (nếu chụp xong rồi trang reload)
            window.addEventListener("load", () => {
                try {
                    const saved = sessionStorage.getItem("sw_photo");
                    if (saved) {
                        showPreview(saved);
                        st.textContent = "✅ Ảnh đã chụp trước đó vẫn còn. Chụp lại nếu muốn đổi.";
                        st.className = "status ok";
                    }
                } catch(e) {}
            });

            async function startCam() {
                try {
                    stream = await navigator.mediaDevices.getUserMedia({
                        video: { width:{ideal:1280}, height:{ideal:720}, facingMode:"user" },
                        audio: false
                    });
                    vid.srcObject = stream;
                    vid.style.display = "block";
                    preview.style.display = "none";
                    off.style.display = "none";
                    hud.style.display = "block";
                    capBadge.style.display = "none";
                    btnOn.style.display = "none";
                    btnCap.style.display = "flex";
                    btnRet.style.display = "none";
                    btnOff.style.display = "flex";
                    st.textContent = "✅ Camera đang hoạt động. Đặt khuôn mặt vào khung rồi bấm Chụp ảnh.";
                    st.className = "status ok";
                } catch(e) {
                    st.textContent = "❌ Không thể truy cập webcam: " + (e.message || "Vui lòng cho phép quyền camera.");
                    st.className = "status err";
                }
            }

            function stopCam() {
                if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; }
                vid.srcObject = null; vid.style.display = "block";
                preview.style.display = "none";
                off.style.display = "flex"; hud.style.display = "none";
                capBadge.style.display = "none";
                btnOn.style.display = "flex";
                btnCap.style.display = "none";
                btnRet.style.display = "none";
                btnOff.style.display = "none";
                photoData = null;
                try { sessionStorage.removeItem("sw_photo"); } catch(e) {}
                st.textContent = "Camera đã tắt. Ảnh đã xóa.";
                st.className = "status";
            }

            function doCapture() {
                if (!stream) return;
                // Flash effect
                flash.style.opacity = "0.9";
                setTimeout(() => { flash.style.opacity = "0"; }, 130);
                // Vẽ lên canvas (flip ngang để khớp video mirror)
                const w = vid.videoWidth || 640;
                const h = vid.videoHeight || 480;
                cv.width = w; cv.height = h;
                const ctx = cv.getContext("2d");
                ctx.translate(w, 0); ctx.scale(-1, 1);
                ctx.drawImage(vid, 0, 0, w, h);
                photoData = cv.toDataURL("image/jpeg", 0.92);
                // Lưu vào sessionStorage để Streamlit có thể đọc
                try { sessionStorage.setItem("sw_photo", photoData); } catch(e) {}
                showPreview(photoData);
                // Gửi lên parent Streamlit component
                window.parent.postMessage({ type: "streamlit:setComponentValue", value: photoData }, "*");
                st.textContent = "✅ Đã chụp ảnh thành công! Điền thông tin và bấm Đăng ký.";
                st.className = "status ok";
            }

            function doRetake() {
                preview.style.display = "none"; vid.style.display = "block";
                hud.style.display = "block"; capBadge.style.display = "none";
                btnCap.style.display = "flex"; btnRet.style.display = "none";
                photoData = null;
                try { sessionStorage.removeItem("sw_photo"); } catch(e) {}
                window.parent.postMessage({ type: "streamlit:setComponentValue", value: null }, "*");
                st.textContent = "Camera đang hoạt động. Đặt khuôn mặt vào khung rồi bấm Chụp ảnh.";
                st.className = "status ok";
            }

            function showPreview(dataUrl) {
                preview.src = dataUrl; preview.style.display = "block";
                vid.style.display = "none"; hud.style.display = "none";
                capBadge.style.display = "block";
                btnCap.style.display = "none"; btnRet.style.display = "flex";
                if (!btnOff.style.display || btnOff.style.display === "none") {
                    btnOff.style.display = "flex";
                }
            }
        </script>
    </body>
    </html>
    """
    components.html(html_code, height=height, scrolling=False)
