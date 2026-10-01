import streamlit as st
import streamlit.components.v1 as components

def render_webcam_component(backend_url: str = "http://127.0.0.1:8000/api/attendance/capture"):
    """
    Render HTML5/WebRTC Webcam component with 3 action buttons:
    - Vào ca (Check-in)
    - Ra ca (Check-out)
    - Tắt (Turn off)
    """
    html_code = f"""
    <!DOCTYPE html>
    <html lang="vi">
    <head>
        <meta charset="UTF-8">
        <style>
            * {{
                box-sizing: border-box;
                margin: 0;
                padding: 0;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            }}
            body {{
                background-color: transparent;
                color: #f8fafc;
                display: flex;
                flex-direction: column;
                align-items: center;
                width: 100%;
                overflow: hidden;
            }}
            .camera-container {{
                position: relative;
                width: 100%;
                max-width: 580px;
                height: 380px;
                background-color: #090d16;
                border: 2px solid #334155;
                border-radius: 16px;
                overflow: hidden;
                box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.5);
                display: flex;
                justify-content: center;
                align-items: center;
            }}
            video {{
                width: 100%;
                height: 100%;
                object-fit: cover;
                transform: scaleX(-1); /* Lật gương cho tự nhiên */
            }}
            /* Màn hình khi camera tắt */
            .off-screen {{
                position: absolute;
                width: 100%;
                height: 100%;
                background: #090d16;
                display: flex;
                flex-direction: column;
                justify-content: center;
                align-items: center;
                color: #64748b;
                z-index: 5;
            }}
            .off-screen .icon {{
                font-size: 54px;
                margin-bottom: 12px;
                color: #475569;
            }}
            .off-screen .msg {{
                font-size: 16px;
                font-weight: 600;
                color: #94a3b8;
            }}
            /* HUD AI Scanning Target */
            .hud-overlay {{
                position: absolute;
                top: 0; left: 0; right: 0; bottom: 0;
                pointer-events: none;
                z-index: 10;
                display: none;
            }}
            .live-badge {{
                position: absolute;
                top: 14px;
                left: 14px;
                background: rgba(15, 23, 42, 0.85);
                border: 1px solid #22c55e;
                color: #22c55e;
                font-size: 11px;
                font-weight: 700;
                padding: 4px 10px;
                border-radius: 20px;
                display: flex;
                align-items: center;
                gap: 6px;
            }}
            .live-dot {{
                width: 8px;
                height: 8px;
                background-color: #22c55e;
                border-radius: 50%;
                animation: pulse 1.5s infinite;
            }}
            @keyframes pulse {{
                0% {{ opacity: 1; transform: scale(1); }}
                50% {{ opacity: 0.3; transform: scale(0.85); }}
                100% {{ opacity: 1; transform: scale(1); }}
            }}
            .target-box {{
                position: absolute;
                top: 50%; left: 50%;
                transform: translate(-50%, -50%);
                width: 200px; height: 250px;
                border: 2px dashed rgba(56, 189, 248, 0.65);
                border-radius: 16px;
                box-shadow: 0 0 20px rgba(56, 189, 248, 0.15);
            }}
            .scan-line {{
                position: absolute;
                width: 100%;
                height: 3px;
                background: linear-gradient(90deg, transparent, #38bdf8, transparent);
                box-shadow: 0 0 8px #38bdf8;
                animation: scan 2.2s infinite ease-in-out;
            }}
            @keyframes scan {{
                0% {{ top: 0%; opacity: 0.2; }}
                50% {{ opacity: 1; }}
                100% {{ top: 98%; opacity: 0.2; }}
            }}
            /* Hiệu ứng chớp sáng khi chụp */
            .flash-effect {{
                position: absolute;
                top: 0; left: 0; width: 100%; height: 100%;
                background: white;
                opacity: 0;
                pointer-events: none;
                z-index: 20;
                transition: opacity 0.15s ease-out;
            }}
            /* Thanh điều khiển 3 nút */
            .control-panel {{
                margin-top: 18px;
                display: flex;
                gap: 12px;
                width: 100%;
                max-width: 580px;
                justify-content: center;
            }}
            .btn {{
                flex: 1;
                padding: 13px 16px;
                font-size: 15px;
                font-weight: 700;
                border: none;
                border-radius: 10px;
                cursor: pointer;
                transition: all 0.2s ease;
                display: flex;
                align-items: center;
                justify-content: center;
                gap: 8px;
                box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.3);
            }}
            .btn:active {{
                transform: scale(0.98);
            }}
            .btn-start {{
                background: linear-gradient(135deg, #0284c7 0%, #0369a1 100%);
                color: #ffffff;
            }}
            .btn-start:hover {{
                background: linear-gradient(135deg, #0369a1 0%, #075985 100%);
            }}
            .btn-checkin {{
                background: linear-gradient(135deg, #10b981 0%, #059669 100%);
                color: #ffffff;
            }}
            .btn-checkin:hover {{
                background: linear-gradient(135deg, #059669 0%, #047857 100%);
            }}
            .btn-checkout {{
                background: linear-gradient(135deg, #f59e0b 0%, #d97706 100%);
                color: #ffffff;
            }}
            .btn-checkout:hover {{
                background: linear-gradient(135deg, #d97706 0%, #b45309 100%);
            }}
            .btn-stop {{
                background: linear-gradient(135deg, #ef4444 0%, #dc2626 100%);
                color: #ffffff;
            }}
            .btn-stop:hover {{
                background: linear-gradient(135deg, #dc2626 0%, #b91c1c 100%);
            }}
            .btn:disabled {{
                opacity: 0.5;
                cursor: not-allowed;
                transform: none;
            }}
            /* Thẻ thông báo kết quả chụp */
            .result-card {{
                margin-top: 16px;
                width: 100%;
                max-width: 580px;
                background-color: #1e293b;
                border: 1px solid #334155;
                border-radius: 12px;
                padding: 14px 18px;
                display: none;
                align-items: center;
                gap: 14px;
                box-shadow: 0 4px 10px rgba(0,0,0,0.2);
            }}
            .result-thumb {{
                width: 65px;
                height: 65px;
                border-radius: 8px;
                object-fit: cover;
                border: 2px solid #38bdf8;
                transform: scaleX(-1);
            }}
            .result-badge {{
                display: inline-block;
                padding: 3px 10px;
                border-radius: 6px;
                font-size: 12px;
                font-weight: 700;
                margin-bottom: 4px;
            }}
            .badge-checkin {{
                background-color: rgba(16, 185, 129, 0.2);
                color: #34d399;
                border: 1px solid #10b981;
            }}
            .badge-checkout {{
                background-color: rgba(245, 158, 11, 0.2);
                color: #fbbf24;
                border: 1px solid #f59e0b;
            }}
            .result-details {{
                flex: 1;
            }}
            .result-title {{
                font-size: 14px;
                font-weight: 700;
                color: #f8fafc;
            }}
            .result-time {{
                font-size: 12px;
                color: #94a3b8;
            }}
            .result-msg {{
                font-size: 12px;
                color: #38bdf8;
                margin-top: 2px;
            }}
        </style>
    </head>
    <body>
        <div class="camera-container">
            <!-- Màn hình tắt -->
            <div id="offScreen" class="off-screen">
                <div class="icon">📷</div>
                <div class="msg">Webcam đang ở trạng thái TẮT</div>
                <div style="font-size: 13px; color: #64748b; margin-top: 4px;">Nhấn nút "Bật Webcam" bên dưới để kích hoạt</div>
            </div>

            <!-- Video trực tiếp -->
            <video id="webcamVideo" autoplay playsinline muted></video>

            <!-- Lớp phủ HUD AI -->
            <div id="hudOverlay" class="hud-overlay">
                <div class="live-badge">
                    <div class="live-dot"></div>
                    <span>LIVE WEBCAM</span>
                </div>
                <div class="target-box">
                    <div class="scan-line"></div>
                </div>
            </div>

            <!-- Hiệu ứng flash khi chụp -->
            <div id="flashEffect" class="flash-effect"></div>
        </div>

        <!-- Bảng điều khiển nút bấm -->
        <div class="control-panel">
            <!-- Nút bật ban đầu (khi camera tắt) -->
            <button id="btnStart" class="btn btn-start" onclick="startCamera()">
                <span>▶️</span> Bật Webcam
            </button>

            <!-- 3 nút yêu cầu (khi camera đang hoạt động) -->
            <button id="btnCheckIn" class="btn btn-checkin" style="display: none;" onclick="captureAttendance('CHECK_IN')">
                <span>🟢</span> Vào ca
            </button>
            <button id="btnCheckOut" class="btn btn-checkout" style="display: none;" onclick="captureAttendance('CHECK_OUT')">
                <span>🔴</span> Ra ca
            </button>
            <button id="btnStop" class="btn btn-stop" style="display: none;" onclick="stopCamera()">
                <span>⏹️</span> Tắt
            </button>
        </div>

        <!-- Thẻ hiển thị kết quả chụp -->
        <div id="resultCard" class="result-card">
            <img id="resultThumb" class="result-thumb" src="" alt="Snapshot" />
            <div class="result-details">
                <div id="resultBadge" class="result-badge badge-checkin">VÀO CA</div>
                <div id="resultTitle" class="result-title">Đã chụp ảnh chấm công</div>
                <div id="resultTime" class="result-time">--:--:--</div>
                <div id="resultMsg" class="result-msg">Đang kết nối nhận diện...</div>
            </div>
        </div>

        <!-- Canvas ẩn để xử lý ảnh chụp -->
        <canvas id="captureCanvas" style="display: none;"></canvas>

        <script>
            let videoStream = null;
            const video = document.getElementById("webcamVideo");
            const offScreen = document.getElementById("offScreen");
            const hudOverlay = document.getElementById("hudOverlay");
            const flashEffect = document.getElementById("flashEffect");
            const canvas = document.getElementById("captureCanvas");

            const btnStart = document.getElementById("btnStart");
            const btnCheckIn = document.getElementById("btnCheckIn");
            const btnCheckOut = document.getElementById("btnCheckOut");
            const btnStop = document.getElementById("btnStop");

            const resultCard = document.getElementById("resultCard");
            const resultThumb = document.getElementById("resultThumb");
            const resultBadge = document.getElementById("resultBadge");
            const resultTitle = document.getElementById("resultTitle");
            const resultTime = document.getElementById("resultTime");
            const resultMsg = document.getElementById("resultMsg");

            const BACKEND_ENDPOINT = "{backend_url}";

            // 1. Mở Webcam
            async function startCamera() {{
                try {{
                    const stream = await navigator.mediaDevices.getUserMedia({{
                        video: {{
                            width: {{ ideal: 1280 }},
                            height: {{ ideal: 720 }},
                            facingMode: "user"
                        }},
                        audio: false
                    }});
                    videoStream = stream;
                    video.srcObject = stream;
                    
                    offScreen.style.display = "none";
                    hudOverlay.style.display = "block";

                    // Chuyển đổi hiển thị nút bấm
                    btnStart.style.display = "none";
                    btnCheckIn.style.display = "flex";
                    btnCheckOut.style.display = "flex";
                    btnStop.style.display = "flex";
                }} catch (err) {{
                    alert("Không thể truy cập Webcam: " + (err.message || "Vui lòng cấp quyền truy cập camera cho trình duyệt."));
                }}
            }}

            // 2. Tắt Webcam
            function stopCamera() {{
                if (videoStream) {{
                    videoStream.getTracks().forEach(track => track.stop());
                    videoStream = null;
                }}
                video.srcObject = null;
                offScreen.style.display = "flex";
                hudOverlay.style.display = "none";

                // Đổi hiển thị nút bấm
                btnStart.style.display = "flex";
                btnCheckIn.style.display = "none";
                btnCheckOut.style.display = "none";
                btnStop.style.display = "none";
            }}

            // 3. Chụp ảnh Chấm công (Vào ca / Ra ca)
            function captureAttendance(actionType) {{
                if (!videoStream) return;

                // Hiệu ứng chớp sáng camera
                flashEffect.style.opacity = "0.85";
                setTimeout(() => {{
                    flashEffect.style.opacity = "0";
                }}, 150);

                // Chụp khung hình hiện tại lên Canvas
                const width = video.videoWidth || 640;
                const height = video.videoHeight || 480;
                canvas.width = width;
                canvas.height = height;

                const ctx = canvas.getContext("2d");
                // Lật gương ngang để khớp góc nhìn tự nhiên
                ctx.translate(width, 0);
                ctx.scale(-1, 1);
                ctx.drawImage(video, 0, 0, width, height);

                const dataUrl = canvas.toDataURL("image/jpeg", 0.92);

                // Cập nhật thông tin lên thẻ kết quả
                const now = new Date();
                const timeString = now.toLocaleTimeString("vi-VN") + " - " + now.toLocaleDateString("vi-VN");

                resultThumb.src = dataUrl;
                resultTime.textContent = "Thời gian: " + timeString;

                if (actionType === "CHECK_IN") {{
                    resultBadge.textContent = "🟢 VÀO CA (CHECK-IN)";
                    resultBadge.className = "result-badge badge-checkin";
                    resultTitle.textContent = "Đã ghi nhận ảnh Vào ca";
                    resultMsg.textContent = "Gửi ảnh kiểm tra khuôn mặt & đồ bảo hộ PPE...";
                }} else {{
                    resultBadge.textContent = "🔴 RA CA (CHECK-OUT)";
                    resultBadge.className = "result-badge badge-checkout";
                    resultTitle.textContent = "Đã ghi nhận ảnh Ra ca";
                    resultMsg.textContent = "Ghi nhận giờ kết thúc ca làm việc...";
                }}

                resultCard.style.display = "flex";

                // Gửi dữ liệu ảnh lên Backend FastAPI để lưu trữ
                sendToBackend(actionType, dataUrl);
            }}

            async function sendToBackend(actionType, base64Image) {{
                try {{
                    const response = await fetch(BACKEND_ENDPOINT, {{
                        method: "POST",
                        headers: {{
                            "Content-Type": "application/json"
                        }},
                        body: JSON.stringify({{
                            action_type: actionType,
                            image_base64: base64Image
                        }})
                    }});

                    if (response.ok) {{
                        const resData = await response.json();
                        resultMsg.innerHTML = "✅ " + resData.message + "<br><span style='font-size: 11px; color: #94a3b8;'>Đã lưu: " + resData.image_filename + "</span>";
                    }} else {{
                        resultMsg.textContent = "⚠️ Đã chụp ảnh nhưng không thể lưu lên máy chủ (Mã: " + response.status + ")";
                    }}
                }} catch (e) {{
                    resultMsg.textContent = "⚠️ Không thể kết nối tới Backend. Ảnh đã chụp thành công trên máy khách.";
                }}
            }}
        </script>
    </body>
    </html>
    """

    components.html(html_code, height=520, scrolling=False)
