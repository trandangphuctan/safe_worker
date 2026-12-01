import os
from frontend.ui_frame import render_ui_frame


def render_webcam_component(
    backend_url: str = os.getenv("KIOSK_CAPTURE_URL", "http://127.0.0.1:8000/api/attendance/capture"),
    ppe_detect_url: str = os.getenv("KIOSK_PPE_URL", "http://127.0.0.1:8000/api/ppe/detect"),
):
    """
    Render HTML5/WebRTC Kiosk Webcam component với:
    - State machine 5 trạng thái: READY, SCANNING, VERIFYING, SUCCESS, FAILED
    - Live feed & YOLO11 PPE Detection HUD (COMPLIANT / NON_COMPLIANT / UNKNOWN)
    - Input mã công nhân (Phase 1 trước khi có ArcFace 1:N)
    - Cooldown & chống bấm liên tục khi đang xác thực
    - Xử lý lỗi webcam, timeout, backend offline, PPE FAIL/UNKNOWN rõ ràng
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

            .kiosk-state-bar {{
                width: 100%;
                max-width: 680px;
                display: flex;
                justify-content: space-between;
                align-items: center;
                background: #0f172a;
                border: 1px solid #1e293b;
                border-radius: 10px;
                padding: 8px 14px;
                margin-bottom: 10px;
                font-size: 12px;
            }}
            .state-pill {{
                padding: 3px 10px;
                border-radius: 6px;
                font-weight: 700;
                letter-spacing: 0.03em;
                font-size: 11px;
            }}
            .st-ready     {{ background: rgba(148, 163, 184, 0.16); color: #cbd5e1; border: 1px solid #475569; }}
            .st-scanning  {{ background: rgba(56, 189, 248, 0.16);  color: #38bdf8; border: 1px solid #0284c7; }}
            .st-verifying {{ background: rgba(245, 158, 11, 0.18);  color: #fbbf24; border: 1px solid #d97706; }}
            .st-success   {{ background: rgba(16, 185, 129, 0.18);  color: #34d399; border: 1px solid #059669; }}
            .st-failed    {{ background: rgba(239, 68, 68, 0.18);   color: #f87171; border: 1px solid #dc2626; }}

            .camera-container {{
                position: relative;
                width: 100%;
                max-width: 680px;
                aspect-ratio: 4 / 3;
                background-color: #090d16;
                border: 2px solid #1e293b;
                border-radius: 12px;
                overflow: hidden;
                display: flex;
                justify-content: center;
                align-items: center;
            }}
            video {{
                width: 100%;
                height: 100%;
                object-fit: cover;
                transform: scaleX(-1);
            }}
            #detectionCanvas {{
                position: absolute;
                top: 0; left: 0;
                width: 100%; height: 100%;
                pointer-events: none;
                z-index: 8;
            }}
            .off-screen {{
                position: absolute;
                width: 100%; height: 100%;
                background: #090d16;
                display: flex;
                flex-direction: column;
                justify-content: center;
                align-items: center;
                padding: 20px;
                text-align: center;
                color: #94a3b8;
                z-index: 15;
            }}
            .off-screen .msg {{ font-size: 16px; font-weight: 700; color: #e2e8f0; margin-bottom: 6px; }}
            .off-screen .sub {{ font-size: 13px; color: #64748b; max-width: 440px; }}

            .hud-overlay {{
                position: absolute;
                inset: 0;
                pointer-events: none;
                z-index: 10;
                display: none;
            }}
            .live-badge {{
                position: absolute;
                top: 12px; left: 12px;
                background: rgba(15, 23, 42, 0.88);
                border: 1px solid #10b981;
                color: #34d399;
                font-size: 11px; font-weight: 700;
                padding: 4px 10px;
                border-radius: 6px;
                display: flex; align-items: center; gap: 6px;
            }}
            .live-dot {{
                width: 7px; height: 7px;
                background-color: #10b981;
                border-radius: 50%;
                animation: pulse 1.5s infinite;
            }}
            @keyframes pulse {{
                0%, 100% {{ opacity: 1; }}
                50% {{ opacity: 0.35; }}
            }}
            .fps-badge {{
                position: absolute;
                top: 12px; right: 12px;
                background: rgba(15, 23, 42, 0.88);
                border: 1px solid #334155;
                color: #cbd5e1;
                font-size: 11px; font-weight: 600;
                padding: 4px 10px;
                border-radius: 6px;
            }}
            .clock-badge {{
                position: absolute;
                top: 44px; right: 12px;
                background: rgba(15, 23, 42, 0.88);
                border: 1px solid #334155;
                color: #e2e8f0;
                font-size: 11px; font-weight: 600;
                padding: 4px 10px;
                border-radius: 6px;
                font-variant-numeric: tabular-nums;
            }}
            .ppe-status-bar {{
                position: absolute;
                bottom: 12px; left: 12px; right: 12px;
                display: flex;
                justify-content: space-between;
                align-items: center;
                gap: 8px;
                flex-wrap: wrap;
            }}
            .ppe-pill {{
                padding: 6px 12px;
                border-radius: 6px;
                font-size: 12px;
                font-weight: 700;
                background: rgba(15, 23, 42, 0.9);
            }}
            .ppe-pill-pass    {{ border: 1px solid #10b981; color: #34d399; }}
            .ppe-pill-fail    {{ border: 1px solid #ef4444; color: #f87171; }}
            .ppe-pill-unknown {{ border: 1px solid #f59e0b; color: #fbbf24; }}
            .ppe-pill-none    {{ border: 1px solid #475569; color: #cbd5e1; }}

            .ppe-indicators {{ display: flex; gap: 6px; }}
            .ppe-tag {{
                padding: 5px 10px;
                border-radius: 6px;
                font-size: 12px;
                font-weight: 600;
                background: rgba(15, 23, 42, 0.9);
            }}
            .ppe-tag-ok      {{ border: 1px solid #10b981; color: #34d399; }}
            .ppe-tag-miss    {{ border: 1px solid #ef4444; color: #f87171; }}
            .ppe-tag-unknown {{ border: 1px solid #f59e0b; color: #fbbf24; }}

            .flash-effect {{
                position: absolute; inset: 0;
                background: white; opacity: 0;
                pointer-events: none; z-index: 20;
                transition: opacity 0.15s ease-out;
            }}

            .worker-bar {{
                margin-top: 12px;
                width: 100%;
                max-width: 680px;
                display: flex;
                gap: 10px;
                align-items: center;
                background: #0f172a;
                border: 1px solid #1e293b;
                border-radius: 10px;
                padding: 10px 14px;
            }}
            .worker-bar label {{
                font-size: 13px;
                font-weight: 600;
                color: #cbd5e1;
                white-space: nowrap;
            }}
            .worker-bar input {{
                flex: 1;
                background: #020617;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 8px 12px;
                color: #f8fafc;
                font-size: 14px;
                font-weight: 600;
                text-transform: uppercase;
                outline: none;
            }}
            .worker-bar input:focus {{
                border-color: #0284c7;
            }}

            .control-panel {{
                margin-top: 10px;
                width: 100%;
                max-width: 680px;
                display: flex;
                gap: 10px;
            }}
            .btn {{
                flex: 1;
                padding: 11px 14px;
                font-size: 14px;
                font-weight: 700;
                border: none;
                border-radius: 8px;
                cursor: pointer;
                display: flex;
                align-items: center;
                justify-content: center;
                gap: 6px;
                transition: opacity 0.15s ease;
            }}
            .btn:disabled {{ opacity: 0.45; cursor: not-allowed; }}
            .btn-start    {{ background: #0284c7; color: #ffffff; }}
            .btn-checkin  {{ background: #059669; color: #ffffff; }}
            .btn-checkout {{ background: #d97706; color: #ffffff; }}
            .btn-stop     {{ background: #dc2626; color: #ffffff; }}

            .result-card {{
                margin-top: 12px;
                width: 100%;
                max-width: 680px;
                background-color: #0f172a;
                border: 1px solid #334155;
                border-radius: 10px;
                padding: 12px 16px;
                display: none;
                align-items: center;
                gap: 14px;
            }}
            .result-card.card-success {{ border-color: #10b981; }}
            .result-card.card-failed  {{ border-color: #ef4444; }}
            .result-thumb {{
                width: 68px; height: 68px;
                border-radius: 8px;
                object-fit: cover;
                border: 1px solid #334155;
                transform: scaleX(-1);
            }}
            .result-badge {{
                display: inline-block;
                padding: 2px 8px;
                border-radius: 6px;
                font-size: 11px; font-weight: 700;
                margin-bottom: 4px;
            }}
            .badge-checkin  {{ background: rgba(16, 185, 129, 0.18); color: #34d399; border: 1px solid #10b981; }}
            .badge-checkout {{ background: rgba(245, 158, 11, 0.18); color: #fbbf24; border: 1px solid #f59e0b; }}
            .result-details {{ flex: 1; }}
            .result-title   {{ font-size: 14px; font-weight: 700; color: #f8fafc; }}
            .result-time    {{ font-size: 11px; color: #94a3b8; margin-top: 2px; }}
            .result-msg     {{ font-size: 13px; color: #cbd5e1; margin-top: 4px; line-height: 1.4; }}
        </style>
    </head>
    <body>
        <div class="kiosk-state-bar">
            <div>Trạng thái Kiosk: <span id="kioskStatePill" class="state-pill st-ready">READY</span></div>
            <div id="kioskStateHint" style="color: #94a3b8;">Sẵn sàng — Bấm Bật Webcam để bắt đầu điểm danh</div>
        </div>

        <div class="camera-container">
            <div id="offScreen" class="off-screen">
                <div class="msg" id="offTitle">Webcam đang tắt</div>
                <div class="sub" id="offSub">Nhấn "Bật Webcam" bên dưới và cấp quyền truy cập camera cho trình duyệt.</div>
            </div>

            <video id="webcamVideo" autoplay playsinline muted></video>
            <canvas id="detectionCanvas"></canvas>

            <div id="hudOverlay" class="hud-overlay">
                <div class="live-badge">
                    <div class="live-dot"></div>
                    <span>PPE SCANNING LIVE</span>
                </div>
                <div id="fpsBadge" class="fps-badge">⚡ 0 ms | 0 FPS</div>
                <div id="clockBadge" class="clock-badge">--:--:--</div>

                <div class="ppe-status-bar">
                    <div id="ppePill" class="ppe-pill ppe-pill-none">Đang căn chỉnh khung hình...</div>
                    <div class="ppe-indicators">
                        <div id="tagHelmet" class="ppe-tag ppe-tag-unknown">
                            <span id="iconHelmet">❓</span> Mũ bảo hộ
                        </div>
                        <div id="tagVest" class="ppe-tag ppe-tag-unknown">
                            <span id="iconVest">❓</span> Áo bảo hộ
                        </div>
                    </div>
                </div>
            </div>

            <div id="flashEffect" class="flash-effect"></div>
        </div>

        <div class="worker-bar">
            <label for="workerCodeInput">Mã công nhân:</label>
            <input id="workerCodeInput" type="text" placeholder="Nhập mã công nhân (VD: CN001)" maxlength="50" />
        </div>

        <div class="control-panel">
            <button id="btnStart" class="btn btn-start" onclick="startCamera()">Bật Webcam</button>
            <button id="btnCheckIn" class="btn btn-checkin" style="display: none;" onclick="captureAttendance('CHECK_IN')">Vào ca (CHECK IN)</button>
            <button id="btnCheckOut" class="btn btn-checkout" style="display: none;" onclick="captureAttendance('CHECK_OUT')">Ra ca (CHECK OUT)</button>
            <button id="btnStop" class="btn btn-stop" style="display: none;" onclick="stopCamera()">Tắt Webcam</button>
        </div>

        <div id="resultCard" class="result-card">
            <img id="resultThumb" class="result-thumb" src="" alt="Snapshot" />
            <div class="result-details">
                <div id="resultBadge" class="result-badge badge-checkin">VÀO CA</div>
                <div id="resultTitle" class="result-title">Đã chụp ảnh chấm công</div>
                <div id="resultTime" class="result-time">--:--:--</div>
                <div id="resultMsg" class="result-msg">Đang xử lý...</div>
            </div>
        </div>

        <canvas id="captureCanvas" style="display: none;"></canvas>

        <script>
            let videoStream = null;
            let detectInterval = null;
            let isDetecting = false;
            let isVerifying = false;
            let lastCaptureTs = 0;
            const CLIENT_COOLDOWN_MS = 3000;

            const video = document.getElementById("webcamVideo");
            const offScreen = document.getElementById("offScreen");
            const offTitle = document.getElementById("offTitle");
            const offSub = document.getElementById("offSub");
            const hudOverlay = document.getElementById("hudOverlay");
            const flashEffect = document.getElementById("flashEffect");
            const canvas = document.getElementById("captureCanvas");
            const detectionCanvas = document.getElementById("detectionCanvas");
            const detCtx = detectionCanvas.getContext("2d");

            const kioskStatePill = document.getElementById("kioskStatePill");
            const kioskStateHint = document.getElementById("kioskStateHint");
            const workerCodeInput = document.getElementById("workerCodeInput");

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

            const CLASS_COLORS = {{
                "person": "#f59e0b",
                "helmet": "#10b981",
                "safety_vest": "#38bdf8",
                "no_helmet": "#ef4444",
                "no_vest": "#f43f5e"
            }};

            function setKioskState(state, hintText) {{
                const clsMap = {{
                    "READY": "state-pill st-ready",
                    "SCANNING": "state-pill st-scanning",
                    "VERIFYING": "state-pill st-verifying",
                    "SUCCESS": "state-pill st-success",
                    "FAILED": "state-pill st-failed"
                }};
                if (kioskStatePill) {{
                    kioskStatePill.className = clsMap[state] || "state-pill st-ready";
                    kioskStatePill.textContent = state;
                }}
                if (kioskStateHint && hintText) {{
                    kioskStateHint.textContent = hintText;
                }}
            }}

            function setActionButtonsDisabled(disabled) {{
                btnCheckIn.disabled = disabled;
                btnCheckOut.disabled = disabled;
            }}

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
                        if (typeof document.querySelector === "function") {{
                            const container = document.querySelector(".camera-container");
                            if (container && vW > 0 && vH > 0) {{
                                container.style.aspectRatio = `${{vW}} / ${{vH}}`;
                            }}
                        }}
                    }};

                    offScreen.style.display = "none";
                    hudOverlay.style.display = "block";
                    btnStart.style.display = "none";
                    btnCheckIn.style.display = "flex";
                    btnCheckOut.style.display = "flex";
                    btnStop.style.display = "flex";
                    setActionButtonsDisabled(false);
                    setKioskState("SCANNING", "Đứng ngay ngắn trước camera để kiểm tra bảo hộ PPE");

                    startRealtimePPEDetection();
                }} catch (err) {{
                    const errText = err.message || "Vui lòng cấp quyền truy cập camera cho trình duyệt.";
                    setKioskState("FAILED", "Lỗi camera: " + errText);
                    if (offTitle) offTitle.textContent = "Không thể mở Webcam";
                    if (offSub) offSub.textContent = errText;
                    alert("Không thể truy cập Webcam: " + errText);
                }}
            }}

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

                btnStart.style.display = "flex";
                btnCheckIn.style.display = "none";
                btnCheckOut.style.display = "none";
                btnStop.style.display = "none";
                isDetecting = false;
                isVerifying = false;
                if (offTitle) offTitle.textContent = "Webcam đang tắt";
                if (offSub) offSub.textContent = 'Nhấn "Bật Webcam" bên dưới và cấp quyền truy cập camera cho trình duyệt.';
                setKioskState("READY", "Sẵn sàng — Bấm Bật Webcam để bắt đầu điểm danh");
            }}

            function startRealtimePPEDetection() {{
                if (detectInterval) clearInterval(detectInterval);
                detectInterval = setInterval(async () => {{
                    updateWebcamClock();
                    if (!videoStream || isDetecting || isVerifying || video.readyState < 2) return;
                    isDetecting = true;
                    try {{
                        await performPPEDetection();
                    }} catch (e) {{
                        ppePill.className = "ppe-pill ppe-pill-fail";
                        ppePill.textContent = "Mất kết nối tới Backend (port 8000)";
                        fpsBadge.textContent = "API Offline";
                        detCtx.clearRect(0, 0, detectionCanvas.width, detectionCanvas.height);
                    }} finally {{
                        isDetecting = false;
                    }}
                }}, 350);
            }}

            async function performPPEDetection() {{
                const width = video.videoWidth || 640;
                const height = video.videoHeight || 480;
                canvas.width = width;
                canvas.height = height;

                const ctx = canvas.getContext("2d");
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
                    ppePill.textContent = "Lỗi Backend PPE (HTTP " + res.status + ")";
                    fpsBadge.textContent = "API Error";
                    detCtx.clearRect(0, 0, detectionCanvas.width, detectionCanvas.height);
                    return;
                }}
                const data = await res.json();
                const totalTime = Math.max(1, Math.round(performance.now() - startTime));
                fpsBadge.textContent = "⚡ " + (data.inference_time_ms || totalTime) + " ms | " + (data.fps || Math.round(1000 / totalTime)) + " FPS";

                updatePPEStatusUI(data);
                drawDetections(data.detections || [], width, height);
            }}

            function updatePPEStatusUI(data) {{
                const ovStatus = data.overall_status || data.status;
                if (ovStatus === "PASS") {{
                    ppePill.className = "ppe-pill ppe-pill-pass";
                    ppePill.textContent = "PPE: ĐẠT CHUẨN AN TOÀN";
                    if (!isVerifying) setKioskState("SCANNING", "Phát hiện đủ Mũ & Áo bảo hộ — Sẵn sàng bấm Vào ca / Ra ca");
                }} else if (ovStatus === "FAIL") {{
                    ppePill.className = "ppe-pill ppe-pill-fail";
                    ppePill.textContent = "PPE: KHÔNG ĐẠT (THIẾU ĐỒ BẢO HỘ)";
                    if (!isVerifying) setKioskState("SCANNING", "Thiếu mũ hoặc áo bảo hộ — Vui lòng trang bị đầy đủ trước khi Vào ca");
                }} else if (ovStatus === "UNKNOWN" && data.workers_count > 0) {{
                    ppePill.className = "ppe-pill ppe-pill-unknown";
                    ppePill.textContent = data.status_message || "PPE: CHƯA ĐỦ BẰNG CHỨNG (UNKNOWN)";
                    if (!isVerifying) setKioskState("SCANNING", "Vui lòng đứng thẳng, đủ sáng và không cắt mép đầu");
                }} else {{
                    ppePill.className = "ppe-pill ppe-pill-none";
                    ppePill.textContent = data.status_message || "Chưa phát hiện công nhân trong khung hình";
                    if (!isVerifying) setKioskState("SCANNING", "Đứng trước camera để hệ thống nhận diện");
                }}

                const hStatus = data.helmet_status;
                if (hStatus === "COMPLIANT" || (data.helmet && !hStatus)) {{
                    tagHelmet.className = "ppe-tag ppe-tag-ok";
                    iconHelmet.textContent = "✅";
                }} else if (hStatus === "NON_COMPLIANT") {{
                    tagHelmet.className = "ppe-tag ppe-tag-miss";
                    iconHelmet.textContent = "❌";
                }} else {{
                    tagHelmet.className = "ppe-tag ppe-tag-unknown";
                    iconHelmet.textContent = "❓";
                }}

                const vStatus = data.vest_status;
                if (vStatus === "COMPLIANT" || (data.safety_vest && !vStatus)) {{
                    tagVest.className = "ppe-tag ppe-tag-ok";
                    iconVest.textContent = "✅";
                }} else if (vStatus === "NON_COMPLIANT") {{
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

                    const x1 = (vidW - rawX2) * scaleX;
                    const x2 = (vidW - rawX1) * scaleX;
                    const dy1 = y1 * scaleY;
                    const dy2 = y2 * scaleY;
                    const boxW = x2 - x1;
                    const boxH = dy2 - dy1;

                    const color = CLASS_COLORS[cls] || "#38bdf8";
                    detCtx.strokeStyle = color;
                    detCtx.lineWidth = cls === "person" ? 3 : 2;
                    detCtx.strokeRect(x1, dy1, boxW, boxH);

                    const CLASS_LABELS = {{
                        "helmet": "Mũ bảo hộ",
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

            function captureAttendance(actionType) {{
                if (!videoStream || isVerifying) return;

                const codeVal = (workerCodeInput ? workerCodeInput.value : "").trim().toUpperCase();
                if (!codeVal) {{
                    setKioskState("FAILED", "Vui lòng nhập Mã công nhân trước khi bấm chấm công");
                    resultCard.style.display = "flex";
                    resultCard.className = "result-card card-failed";
                    resultBadge.textContent = "THIẾU MÃ CÔNG NHÂN";
                    resultBadge.className = "result-badge badge-checkout";
                    resultTitle.textContent = "Chưa nhập mã công nhân";
                    resultTime.textContent = new Date().toLocaleTimeString("vi-VN");
                    resultMsg.textContent = "Vui lòng nhập Mã công nhân (VD: CN001) vào ô bên trên rồi thử lại.";
                    return;
                }}

                const nowMs = Date.now();
                if (nowMs - lastCaptureTs < CLIENT_COOLDOWN_MS) {{
                    const waitSec = ((CLIENT_COOLDOWN_MS - (nowMs - lastCaptureTs)) / 1000).toFixed(1);
                    setKioskState("FAILED", "Thao tác quá nhanh — chờ " + waitSec + "s");
                    return;
                }}

                isVerifying = true;
                lastCaptureTs = nowMs;
                setActionButtonsDisabled(true);
                setKioskState("VERIFYING", "Đang xác thực mã công nhân " + codeVal + " và kiểm tra PPE...");

                flashEffect.style.opacity = "0.85";
                setTimeout(() => {{ flashEffect.style.opacity = "0"; }}, 150);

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
                resultCard.style.display = "flex";
                resultCard.className = "result-card";

                if (actionType === "CHECK_IN") {{
                    resultBadge.textContent = "VÀO CA (CHECK IN)";
                    resultBadge.className = "result-badge badge-checkin";
                    resultTitle.textContent = "Đang xác thực Vào ca: " + codeVal;
                }} else {{
                    resultBadge.textContent = "RA CA (CHECK OUT)";
                    resultBadge.className = "result-badge badge-checkout";
                    resultTitle.textContent = "Đang xác thực Ra ca: " + codeVal;
                }}
                resultMsg.textContent = "Đang gửi ảnh lên máy chủ kiểm tra PPE và ghi nhận...";

                sendToBackend(codeVal, actionType, dataUrl);
            }}

            async function sendToBackend(workerCode, actionType, base64Image) {{
                const controller = new AbortController();
                const timeoutId = setTimeout(() => controller.abort(), 15000);
                try {{
                    const response = await fetch(BACKEND_ENDPOINT, {{
                        method: "POST",
                        headers: {{ "Content-Type": "application/json" }},
                        body: JSON.stringify({{
                            worker_code: workerCode,
                            action_type: actionType,
                            image_base64: base64Image
                        }}),
                        signal: controller.signal
                    }});
                    clearTimeout(timeoutId);

                    let resData = null;
                    try {{ resData = await response.json(); }} catch (e) {{}}

                    if (response.ok && resData) {{
                        if (resData.success) {{
                            setKioskState("SUCCESS", "Ghi nhận thành công cho " + (resData.worker_name || workerCode));
                            resultCard.className = "result-card card-success";
                            resultTitle.textContent = (resData.worker_name || "") + " (" + (resData.worker_code || workerCode) + ")";
                            resultMsg.textContent = resData.message + " | PPE: " + (resData.overall_status || "PASS");
                        }} else {{
                            setKioskState("FAILED", resData.message || "Chưa đạt điều kiện chấm công");
                            resultCard.className = "result-card card-failed";
                            resultTitle.textContent = (resData.worker_name || workerCode) + " — Không đạt";
                            resultMsg.textContent = resData.message + " (PPE: " + (resData.overall_status || "UNKNOWN") + ")";
                        }}
                    }} else {{
                        const detail = (resData && resData.detail) ? resData.detail : ("Lỗi máy chủ (HTTP " + response.status + ")");
                        setKioskState("FAILED", detail);
                        resultCard.className = "result-card card-failed";
                        resultTitle.textContent = "Xác thực thất bại (" + response.status + ")";
                        resultMsg.textContent = detail;
                    }}
                }} catch (e) {{
                    clearTimeout(timeoutId);
                    const errTxt = (e && e.name === "AbortError")
                        ? "Kết nối máy chủ quá thời gian chờ (Timeout)."
                        : "Không thể kết nối tới Backend. Vui lòng kiểm tra máy chủ API (port 8000).";
                    setKioskState("FAILED", errTxt);
                    resultCard.className = "result-card card-failed";
                    resultTitle.textContent = "Lỗi kết nối máy chủ";
                    resultMsg.textContent = errTxt;
                }} finally {{
                    isVerifying = false;
                    setActionButtonsDisabled(false);
                }}
            }}

            function updateWebcamClock() {{
                const now = new Date();
                const timeStr = now.toLocaleTimeString("vi-VN", {{
                    hour12: false,
                    hour: "2-digit",
                    minute: "2-digit",
                    second: "2-digit"
                }});
                if (clockBadge) {{
                    clockBadge.textContent = "🕐 " + timeStr;
                }}
            }}
            updateWebcamClock();
        </script>
    </body>
    </html>
    """

    render_ui_frame(html_code, fallback_height=760)
