from frontend.ui_frame import render_ui_frame

def render_webcam_component(
    backend_url: str = "http://127.0.0.1:8000/api/attendance/capture",
    ppe_detect_url: str = "http://127.0.0.1:8000/api/ppe/detect",
):
    """
    Render HTML5/WebRTC Webcam component with:
    - Live feed from existing camera
    - Realtime YOLO11 PPE Detection HUD
    - 3 action buttons: Vào ca (Check-in), Ra ca (Check-out), Tắt (Turn off)
    - Live PPE Compliance display (ĐẠT / KHÔNG ĐẠT / Không có công nhân)
    - Latency (ms) & FPS live meter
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
                overflow: visible;
            }}

            .camera-container {{
                position: relative;
                width: 100%;
                max-width: 640px;
                aspect-ratio: 4 / 3;
                background-color: #090d16;
                border: 2px solid #0284c7;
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
            /* Canvas vẽ overlay detection trực tiếp */
            #detectionCanvas {{
                position: absolute;
                top: 0;
                left: 0;
                width: 100%;
                height: 100%;
                pointer-events: none;
                z-index: 8;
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
                z-index: 15;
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
                top: 12px;
                left: 12px;
                background: rgba(15, 23, 42, 0.88);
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
            .fps-badge {{
                position: absolute;
                top: 12px;
                right: 12px;
                background: rgba(15, 23, 42, 0.88);
                border: 1px solid #0284c7;
                color: #38bdf8;
                font-size: 11px;
                font-weight: 600;
                padding: 4px 10px;
                border-radius: 20px;
                display: flex;
                align-items: center;
                gap: 6px;
            }}
            .clock-badge {{
                position: absolute;
                top: 44px;
                right: 12px;
                background: rgba(15, 23, 42, 0.88);
                border: 1px solid rgba(56, 189, 248, 0.4);
                color: #f1f5f9;
                font-size: 11px;
                font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
                font-weight: 600;
                padding: 4px 10px;
                border-radius: 20px;
                display: flex;
                align-items: center;
                gap: 6px;
                letter-spacing: 0.3px;
                box-shadow: 0 2px 6px rgba(0,0,0,0.3);
            }}
            /* Banner PPE Status bar dưới đáy camera */
            .ppe-status-bar {{
                position: absolute;
                bottom: 0;
                left: 0;
                right: 0;
                background: linear-gradient(180deg, rgba(15,23,42,0) 0%, rgba(15,23,42,0.95) 40%, rgba(15,23,42,0.98) 100%);
                padding: 10px 14px;
                display: flex;
                justify-content: space-between;
                align-items: center;
                z-index: 12;
            }}
            .ppe-pill {{
                display: inline-flex;
                align-items: center;
                gap: 6px;
                padding: 5px 12px;
                border-radius: 8px;
                font-size: 12px;
                font-weight: 700;
                letter-spacing: 0.5px;
            }}
            .ppe-pill-pass {{
                background-color: rgba(16, 185, 129, 0.25);
                border: 1px solid #10b981;
                color: #34d399;
            }}
            .ppe-pill-fail {{
                background-color: rgba(239, 68, 68, 0.25);
                border: 1px solid #ef4444;
                color: #f87171;
            }}
            .ppe-pill-unknown {{
                background-color: rgba(245, 158, 11, 0.25);
                border: 1px solid #f59e0b;
                color: #fbbf24;
            }}
            .ppe-pill-none {{
                background-color: rgba(100, 116, 139, 0.25);
                border: 1px solid #64748b;
                color: #cbd5e1;
            }}
            .ppe-indicators {{
                display: flex;
                gap: 8px;
                font-size: 11px;
                font-weight: 600;
            }}
            .ppe-tag {{
                padding: 3px 8px;
                border-radius: 6px;
                display: flex;
                align-items: center;
                gap: 4px;
            }}
            .ppe-tag-ok {{
                background: rgba(16, 185, 129, 0.2);
                border: 1px solid #10b981;
                color: #6ee7b7;
            }}
            .ppe-tag-miss {{
                background: rgba(239, 68, 68, 0.2);
                border: 1px solid #ef4444;
                color: #fca5a5;
            }}
            .ppe-tag-unknown {{
                background: rgba(245, 158, 11, 0.2);
                border: 1px solid #f59e0b;
                color: #fcd34d;
            }}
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
                margin-top: 14px;
                display: flex;
                gap: 12px;
                width: 100%;
                max-width: 640px;
                justify-content: center;
            }}
            .btn {{
                flex: 1;
                padding: 12px 14px;
                font-size: 14px;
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
            /* Thẻ thông báo kết quả chụp */
            .result-card {{
                margin-top: 14px;
                width: 100%;
                max-width: 640px;
                background-color: #1e293b;
                border: 1px solid #334155;
                border-radius: 12px;
                padding: 12px 16px;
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
                font-size: 11px;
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
                font-size: 13px;
                font-weight: 700;
                color: #f8fafc;
            }}
            .result-time {{
                font-size: 11px;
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
                <div style="font-size: 13px; color: #64748b; margin-top: 4px;">Nhấn nút "Bật Webcam" bên dưới để kích hoạt.</div>
            </div>

            <!-- Video trực tiếp -->
            <video id="webcamVideo" autoplay playsinline muted></video>

            <!-- Canvas vẽ Bounding Box realtime -->
            <canvas id="detectionCanvas"></canvas>

            <!-- Lớp phủ HUD AI -->
            <div id="hudOverlay" class="hud-overlay">
                <div class="live-badge">
                    <div class="live-dot"></div>
                    <span>YOLO11 PPE LIVE</span>
                </div>
                <div id="fpsBadge" class="fps-badge">
                    <span>⚡ 0 ms | 0 FPS</span>
                </div>
                <div id="clockBadge" class="clock-badge">
                    <span>🕐 --:--:--</span>
                </div>
                
                <!-- Thanh hiển thị trạng thái PPE -->
                <div class="ppe-status-bar">
                    <div id="ppePill" class="ppe-pill ppe-pill-none">
                        <span>🔍 Đang quét...</span>
                    </div>
                    <div class="ppe-indicators">
                        <div id="tagHelmet" class="ppe-tag ppe-tag-miss">
                            <span id="iconHelmet">❌</span> Mũ công nhân
                        </div>
                        <div id="tagVest" class="ppe-tag ppe-tag-miss">
                            <span id="iconVest">❌</span> Áo bảo hộ
                        </div>
                    </div>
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
                <span>⏹️</span> Tắt Webcam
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

        <!-- Canvas ẩn để capture frame gửi backend -->
        <canvas id="captureCanvas" style="display: none;"></canvas>

        <script>
            let videoStream = null;
            let detectInterval = null;
            let isDetecting = false;

            const video = document.getElementById("webcamVideo");
            const offScreen = document.getElementById("offScreen");
            const hudOverlay = document.getElementById("hudOverlay");
            const flashEffect = document.getElementById("flashEffect");
            const canvas = document.getElementById("captureCanvas");
            const detectionCanvas = document.getElementById("detectionCanvas");
            const detCtx = detectionCanvas.getContext("2d");

            const btnStart = document.getElementById("btnStart");
            const btnCheckIn = document.getElementById("btnCheckIn");
            const btnCheckOut = document.getElementById("btnCheckOut");
            const btnStop = document.getElementById("btnStop");

            const fpsBadge = document.getElementById("fpsBadge");
            const clockBadge = document.getElementById("clockBadge");
            const ppePill = document.getElementById("ppePill");
            const tagHelmet = document.getElementById("tagHelmet");
            const tagVest = document.getElementById("tagVest");
            const iconHelmet = document.getElementById("iconHelmet");
            const iconVest = document.getElementById("iconVest");

            const resultCard = document.getElementById("resultCard");
            const resultThumb = document.getElementById("resultThumb");
            const resultBadge = document.getElementById("resultBadge");
            const resultTitle = document.getElementById("resultTitle");
            const resultTime = document.getElementById("resultTime");
            const resultMsg = document.getElementById("resultMsg");

            const BACKEND_ENDPOINT = "{backend_url}";
            const PPE_ENDPOINT = "{ppe_detect_url}";

            // Bảng màu cho các class
            const CLASS_COLORS = {{
                "person": "#f59e0b",
                "helmet": "#10b981",
                "safety_vest": "#38bdf8",
                "no_helmet": "#ef4444",
                "no_vest": "#f43f5e"
            }};

            // 1. Mở Webcam
            async function startCamera() {{
                try {{
                    const stream = await navigator.mediaDevices.getUserMedia({{
                        video: {{
                            width: {{ ideal: 640 }},
                            height: {{ ideal: 480 }},
                            facingMode: "user"
                        }},
                        audio: false
                    }});
                    videoStream = stream;
                    video.srcObject = stream;

                    video.onloadedmetadata = () => {{
                        const vW = video.videoWidth || 640;
                        const vH = video.videoHeight || 480;
                        detectionCanvas.width = vW;
                        detectionCanvas.height = vH;

                        // Căn chỉnh aspect-ratio container theo đúng camera (16:9 hoặc 4:3)
                        // Giúp khung Bounding Box của YOLO khớp 100% vị trí thực tế trên cơ thể
                        if (typeof document.querySelector === "function") {{
                            const container = document.querySelector(".camera-container");
                            if (container && vW > 0 && vH > 0) {{
                                container.style.aspectRatio = `${{vW}} / ${{vH}}`;
                            }}
                        }}
                    }};

                    offScreen.style.display = "none";
                    hudOverlay.style.display = "block";

                    // Chuyển đổi hiển thị nút bấm
                    btnStart.style.display = "none";
                    btnCheckIn.style.display = "flex";
                    btnCheckOut.style.display = "flex";
                    btnStop.style.display = "flex";

                    // Bắt đầu vòng lặp Realtime PPE Detection (~3-4 FPS để tối ưu CPU)
                    startRealtimePPEDetection();
                }} catch (err) {{
                    alert("Không thể truy cập Webcam: " + (err.message || "Vui lòng cấp quyền truy cập camera cho trình duyệt."));
                }}
            }}

            // 2. Tắt Webcam
            function stopCamera() {{
                if (detectInterval) {{
                    clearInterval(detectInterval);
                    detectInterval = null;
                }}
                if (videoStream) {{
                    videoStream.getTracks().forEach(track => track.stop());
                    videoStream = null;
                }}
                video.srcObject = null;
                offScreen.style.display = "flex";
                hudOverlay.style.display = "none";
                detCtx.clearRect(0, 0, detectionCanvas.width, detectionCanvas.height);

                // Đổi hiển thị nút bấm
                btnStart.style.display = "flex";
                btnCheckIn.style.display = "none";
                btnCheckOut.style.display = "none";
                btnStop.style.display = "none";
            }}

            // 3. Vòng lặp Realtime PPE Detection
            function startRealtimePPEDetection() {{
                if (detectInterval) clearInterval(detectInterval);
                detectInterval = setInterval(async () => {{
                    if (!videoStream || isDetecting || video.readyState < 2) return;
                    isDetecting = true;
                    try {{
                        await performPPEDetection();
                    }} catch (e) {{
                        console.warn("PPE detect error:", e);
                        ppePill.className = "ppe-pill ppe-pill-fail";
                        ppePill.innerHTML = "<span>⚠️ Chưa bật Backend (port 8000)</span>";
                        fpsBadge.textContent = "⚡ Mất kết nối API";
                        detCtx.clearRect(0, 0, detectionCanvas.width, detectionCanvas.height);
                    }} finally {{
                        isDetecting = false;
                    }}
                }}, 300); // 300ms (~3.3 FPS)
            }}

            async function performPPEDetection() {{
                const width = video.videoWidth || 640;
                const height = video.videoHeight || 480;
                canvas.width = width;
                canvas.height = height;

                const ctx = canvas.getContext("2d");
                // Vẽ frame gốc (không lật ngang ở đây vì backend cần tọa độ chuẩn)
                ctx.drawImage(video, 0, 0, width, height);
                const dataUrl = canvas.toDataURL("image/jpeg", 0.7);

                const startTime = performance.now();
                const res = await fetch(PPE_ENDPOINT, {{
                    method: "POST",
                    headers: {{ "Content-Type": "application/json" }},
                    body: JSON.stringify({{ image_base64: dataUrl, return_annotated: false }})
                }});

                if (!res.ok) {{
                    ppePill.className = "ppe-pill ppe-pill-fail";
                    ppePill.innerHTML = "<span>⚠️ Lỗi Backend (HTTP " + res.status + ")</span>";
                    fpsBadge.textContent = "⚡ API Error";
                    detCtx.clearRect(0, 0, detectionCanvas.width, detectionCanvas.height);
                    return;
                }}
                const data = await res.json();
                const totalTime = Math.round(performance.now() - startTime);

                // Cập nhật FPS badge
                fpsBadge.textContent = "⚡ " + (data.inference_time_ms || totalTime) + " ms | " + (data.fps || Math.round(1000/totalTime)) + " FPS";

                // Cập nhật trạng thái PPE
                updatePPEStatusUI(data);

                // Vẽ Bounding Boxes lên Canvas
                drawDetections(data.detections || [], width, height);
            }}

            function updatePPEStatusUI(data) {{
                const ovStatus = data.overall_status || data.status;
                if (ovStatus === "PASS") {{
                    ppePill.className = "ppe-pill ppe-pill-pass";
                    ppePill.innerHTML = "<span>🛡️ PPE: ĐẠT</span>";
                }} else if (ovStatus === "FAIL") {{
                    ppePill.className = "ppe-pill ppe-pill-fail";
                    ppePill.innerHTML = "<span>⚠️ PPE: KHÔNG ĐẠT</span>";
                }} else if (ovStatus === "UNKNOWN" && data.workers_count > 0) {{
                    ppePill.className = "ppe-pill ppe-pill-unknown";
                    ppePill.innerHTML = "<span>⚠️ " + (data.status_message || "Chưa xác định") + "</span>";
                }} else {{
                    ppePill.className = "ppe-pill ppe-pill-none";
                    ppePill.innerHTML = "<span>👤 " + (data.status_message || "Không phát hiện công nhân") + "</span>";
                }}

                // Trạng thái Mũ (Helmet)
                const hStatus = data.helmet_status;
                if (hStatus === "COMPLIANT" || (data.helmet && !hStatus)) {{
                    tagHelmet.className = "ppe-tag ppe-tag-ok";
                    iconHelmet.textContent = "✅";
                }} else if (hStatus === "NON_COMPLIANT" || (data.helmet === false && hStatus === "NON_COMPLIANT")) {{
                    tagHelmet.className = "ppe-tag ppe-tag-miss";
                    iconHelmet.textContent = "❌";
                }} else {{
                    tagHelmet.className = "ppe-tag ppe-tag-unknown";
                    iconHelmet.textContent = "❓";
                }}

                // Trạng thái Áo (Safety Vest)
                const vStatus = data.vest_status;
                if (vStatus === "COMPLIANT" || (data.safety_vest && !vStatus)) {{
                    tagVest.className = "ppe-tag ppe-tag-ok";
                    iconVest.textContent = "✅";
                }} else if (vStatus === "NON_COMPLIANT" || (data.safety_vest === false && vStatus === "NON_COMPLIANT")) {{
                    tagVest.className = "ppe-tag ppe-tag-miss";
                    iconVest.textContent = "❌";
                }} else {{
                    tagVest.className = "ppe-tag ppe-tag-unknown";
                    iconVest.textContent = "❓";
                }}
            }}

            function drawDetections(detections, vidW, vidH) {{
                detCtx.clearRect(0, 0, detectionCanvas.width, detectionCanvas.height);
                if (!detections || detections.length === 0) return;

                const scaleX = detectionCanvas.width / vidW;
                const scaleY = detectionCanvas.height / vidH;

                detections.forEach(det => {{
                    const [rawX1, y1, rawX2, y2] = det.bbox;
                    const cls = det.class;
                    const conf = Math.round(det.confidence * 100);

                    // Vì thẻ video có scaleX(-1) để soi gương, canvas cũng cần lật trục X tương ứng
                    const x1 = (vidW - rawX2) * scaleX;
                    const x2 = (vidW - rawX1) * scaleX;
                    const dy1 = y1 * scaleY;
                    const dy2 = y2 * scaleY;
                    const boxW = x2 - x1;
                    const boxH = dy2 - dy1;

                    const color = CLASS_COLORS[cls] || "#38bdf8";

                    // Vẽ viền hộp
                    detCtx.strokeStyle = color;
                    detCtx.lineWidth = cls === "person" ? 3 : 2;
                    detCtx.strokeRect(x1, dy1, boxW, boxH);

                    const CLASS_LABELS = {{
                        "helmet": "Mũ công nhân",
                        "safety_vest": "Áo bảo hộ",
                        "no_helmet": "Không mũ",
                        "no_vest": "Không áo",
                        "person": "Công nhân"
                    }};
                    const labelText = (CLASS_LABELS[cls] || cls) + " " + conf + "%";
                    detCtx.font = "bold 11px sans-serif";
                    const textMetrics = detCtx.measureText(labelText);
                    const tagW = textMetrics.width + 8;
                    const tagH = 18;

                    detCtx.fillStyle = color;
                    detCtx.fillRect(x1, Math.max(dy1 - tagH, 0), tagW, tagH);

                    detCtx.fillStyle = "#ffffff";
                    detCtx.fillText(labelText, x1 + 4, Math.max(dy1 - 4, 12));
                }});
            }}

            // 4. Chụp ảnh Chấm công (Vào ca / Ra ca)
            function captureAttendance(actionType) {{
                if (!videoStream) return;

                // Hiệu ứng flash khi chụp
                flashEffect.style.opacity = "0.85";
                setTimeout(() => {{
                    flashEffect.style.opacity = "0";
                }}, 150);

                const width = video.videoWidth || 640;
                const height = video.videoHeight || 480;
                canvas.width = width;
                canvas.height = height;

                const ctx = canvas.getContext("2d");
                ctx.translate(width, 0);
                ctx.scale(-1, 1);
                ctx.drawImage(video, 0, 0, width, height);

                const dataUrl = canvas.toDataURL("image/jpeg", 0.92);

                const now = new Date();
                const timeString = now.toLocaleTimeString("vi-VN") + " - " + now.toLocaleDateString("vi-VN");

                resultThumb.src = dataUrl;
                resultTime.textContent = "Thời gian: " + timeString;

                if (actionType === "CHECK_IN") {{
                    resultBadge.textContent = "🟢 VÀO CA (CHECK-IN)";
                    resultBadge.className = "result-badge badge-checkin";
                    resultTitle.textContent = "Đã chụp ảnh Vào ca";
                    resultMsg.textContent = "Gửi ảnh kiểm tra đồ bảo hộ PPE...";
                }} else {{
                    resultBadge.textContent = "🔴 RA CA (CHECK-OUT)";
                    resultBadge.className = "result-badge badge-checkout";
                    resultTitle.textContent = "Đã chụp ảnh Ra ca";
                    resultMsg.textContent = "Ghi nhận giờ kết thúc ca làm việc...";
                }}

                resultCard.style.display = "flex";
                sendToBackend(actionType, dataUrl);
            }}

            async function sendToBackend(actionType, base64Image) {{
                try {{
                    const response = await fetch(BACKEND_ENDPOINT, {{
                        method: "POST",
                        headers: {{ "Content-Type": "application/json" }},
                        body: JSON.stringify({{
                            action_type: actionType,
                            image_base64: base64Image
                        }})
                    }});

                    if (response.ok) {{
                        const resData = await response.json();
                        if (resData.success) {{
                            resultMsg.innerHTML = "✅ " + resData.message + "<br><span style='font-size: 11px; color: #94a3b8;'>Đã lưu: " + resData.image_filename + "</span>";
                        }} else {{
                            resultMsg.innerHTML = "<span style='color: #f87171; font-weight: 700;'>⛔ " + resData.message + "</span><br><span style='font-size: 11px; color: #94a3b8;'>Snapshot: " + resData.image_filename + "</span>";
                        }}
                    }} else {{
                        resultMsg.textContent = "⚠️ Đã chụp ảnh nhưng không thể lưu lên máy chủ (Mã: " + response.status + ")";
                    }}
                }} catch (e) {{
                    resultMsg.textContent = "⚠️ Không thể kết nối tới Backend. Ảnh đã chụp thành công trên máy khách.";
                }}
            }}

            // 5. Đồng hồ thời gian thực ở góc webcam
            function updateWebcamClock() {{
                const now = new Date();
                const timeStr = now.toLocaleTimeString("vi-VN", {{
                    hour12: false,
                    hour: "2-digit",
                    minute: "2-digit",
                    second: "2-digit"
                }});
                if (clockBadge) {{
                    clockBadge.innerHTML = "<span>🕐 " + timeStr + "</span>";
                }}
            }}
            updateWebcamClock();
        </script>
    </body>
    </html>
    """

    render_ui_frame(html_code, fallback_height=690)
