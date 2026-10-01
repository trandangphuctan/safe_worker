"""
Webcam Component - Trạm chấm công Safe Worker.

Tính năng:
- Hiển thị live video từ webcam (HTML5/WebRTC)
- Đồng hồ thời gian thực overlay trên video
- Realtime YOLO11 PPE Detection HUD
- 3 nút hành động: Vào ca (Check-in), Ra ca (Check-out), Tắt (Turn off)
- In timestamp lên ảnh khi chụp (góc dưới phải)
- Gửi ảnh + client_timestamp lên backend để lưu và kiểm tra PPE
"""

import streamlit.components.v1 as components


def render_webcam_component(
    backend_url: str = "http://127.0.0.1:8000/api/attendance/capture",
    ppe_detect_url: str = "http://127.0.0.1:8000/api/ppe/detect"
):
    """
    Render HTML5/WebRTC Webcam component cho trạm chấm công:
    - Realtime PPE detection bằng YOLOv11
    - Đồng hồ thời gian thực
    - Chụp ảnh kèm timestamp và phân tích PPE khi chấm công
    """
    html_code = f"""
    <!DOCTYPE html>
    <html lang="vi">
    <head>
        <meta charset="UTF-8">
        <style>
            * {{
                box-sizing: border-box;
                margin: 0; padding: 0;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
                margin: 0; padding: 0;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
            }}
            body {{
                background: transparent;
                background: transparent;
                color: #f8fafc;
                display: flex;
                flex-direction: column;
                align-items: center;
                width: 100%;
                overflow: visible;
            }}

            /* ── Camera container ── */

            /* ── Camera container ── */
            .camera-container {{
                position: relative;
                width: 100%;
                max-width: 580px;
                height: 380px;
                background: #090d16;
                background: #090d16;
                border: 2px solid #334155;
                border-radius: 16px;
                overflow: hidden;
                box-shadow: 0 10px 25px -5px rgba(0,0,0,0.5);
                box-shadow: 0 10px 25px -5px rgba(0,0,0,0.5);
                display: flex;
                justify-content: center;
                align-items: center;
            }}
            video {{
                width: 100%; height: 100%;
                object-fit: cover;
                transform: scaleX(-1);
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
                position: absolute; inset: 0;
                position: absolute; inset: 0;
                background: #090d16;
                display: flex; flex-direction: column;
                justify-content: center; align-items: center;
                color: #64748b; z-index: 15;
            }}
            .off-screen .icon {{ font-size: 54px; margin-bottom: 12px; color: #475569; }}
            .off-screen .msg  {{ font-size: 16px; font-weight: 600; color: #94a3b8; }}
            .off-screen .sub  {{ font-size: 13px; color: #64748b; margin-top: 4px; }}

            /* ── HUD Overlay ── */
            .off-screen .icon {{ font-size: 54px; margin-bottom: 12px; color: #475569; }}
            .off-screen .msg  {{ font-size: 16px; font-weight: 600; color: #94a3b8; }}
            .off-screen .sub  {{ font-size: 13px; color: #64748b; margin-top: 4px; }}

            /* ── HUD Overlay ── */
            .hud-overlay {{
                position: absolute; inset: 0;
                pointer-events: none; z-index: 10;
                position: absolute; inset: 0;
                pointer-events: none; z-index: 10;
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
                width: 6px; height: 6px;
                background: #22c55e; border-radius: 50%;
                animation: pulse-dot 1.5s infinite;
                width: 6px; height: 6px;
                background: #22c55e; border-radius: 50%;
                animation: pulse-dot 1.5s infinite;
            }}
            @keyframes pulse-dot {{
                0%,100% {{ opacity: 1; transform: scale(1); }}
                50%      {{ opacity: 0.25; transform: scale(0.75); }}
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

            .flash-effect {{
                position: absolute; inset: 0;
                background: white; opacity: 0;
                pointer-events: none; z-index: 20;
                transition: opacity 0.15s ease-out;
            }}

            /* ── CLOCK OVERLAY (top center) ── */
            .clock-overlay {{
                position: absolute;
                top: 14px;
                left: 50%;
                transform: translateX(-50%);
                background: rgba(15, 23, 42, 0.75);
                backdrop-filter: blur(5px);
                -webkit-backdrop-filter: blur(5px);
                border: 1px solid rgba(255, 255, 255, 0.18);
                border-radius: 10px;
                padding: 4px 14px;
                text-align: center;
                z-index: 12;
                display: none;
                white-space: nowrap;
            }}
            .clock-time {{
                font-size: 18px;
                font-weight: 700;
                color: #38bdf8;
                letter-spacing: 1.5px;
                font-family: "SF Mono", "Fira Code", "Courier New", Courier, monospace;
                font-variant-numeric: tabular-nums;
                line-height: 1.1;
                text-shadow: 0 0 8px rgba(56,189,248,0.45);
            }}
            .clock-date {{
                font-size: 10px;
                font-weight: 500;
                color: rgba(255,255,255,0.7);
                margin-top: 1px;
            }}

            /* ── Control panel ── */
            .control-panel {{
                margin-top: 14px;
                display: flex; gap: 10px;
                width: 100%; max-width: 580px;
                justify-content: center;
            }}
            .btn {{
                flex: 1; padding: 12px 14px;
                font-size: 14px; font-weight: 700;
                border: none; border-radius: 10px;
                cursor: pointer; transition: all 0.18s;
                display: flex; align-items: center; justify-content: center; gap: 7px;
                box-shadow: 0 3px 8px rgba(0,0,0,0.25);
                letter-spacing: 0.2px;
            }}
            .btn:active {{ transform: scale(0.97); box-shadow: none; }}
            .btn-start   {{ background: linear-gradient(135deg,#0284c7,#0369a1); color:#fff; }}
            .btn-start:hover   {{ background: linear-gradient(135deg,#0369a1,#075985); }}
            .btn-checkin {{ background: linear-gradient(135deg,#10b981,#059669); color:#fff; }}
            .btn-checkin:hover {{ background: linear-gradient(135deg,#059669,#047857); }}
            .btn-checkout{{ background: linear-gradient(135deg,#f59e0b,#d97706); color:#fff; }}
            .btn-checkout:hover{{ background: linear-gradient(135deg,#d97706,#b45309); }}
            .btn-stop    {{ background: linear-gradient(135deg,#ef4444,#dc2626); color:#fff; }}
            .btn-stop:hover    {{ background: linear-gradient(135deg,#dc2626,#b91c1c); }}

            /* ── Result Card ── */
            .result-card {{
                margin-top: 14px;
                width: 100%; max-width: 580px;
                background: rgba(15,23,42,0.95);
                border: 1px solid #1e293b;
                border-radius: 14px;
                padding: 14px 16px;
                display: none;
                align-items: center;
                gap: 14px;
                box-shadow: 0 4px 16px rgba(0,0,0,0.3);
                box-shadow: 0 4px 16px rgba(0,0,0,0.3);
            }}
            .result-thumb {{
                width: 68px; height: 68px;
                border-radius: 10px; object-fit: cover;
                width: 68px; height: 68px;
                border-radius: 10px; object-fit: cover;
                transform: scaleX(-1);
                flex-shrink: 0;
                border: 2px solid #334155;
            }}
            .result-details {{ flex: 1; min-width: 0; }}
            .result-badge {{
                display: inline-flex; align-items: center; gap: 5px;
                padding: 3px 10px; border-radius: 6px;
                font-size: 11px; font-weight: 700;
                margin-bottom: 5px; text-transform: uppercase;
                letter-spacing: 0.5px;
            }}
            .badge-checkin  {{
                background: rgba(16,185,129,0.15);
            .badge-checkin  {{
                background: rgba(16,185,129,0.15);
                color: #34d399;
                border: 1px solid rgba(16,185,129,0.4);
                border: 1px solid rgba(16,185,129,0.4);
            }}
            .badge-checkout {{
                background: rgba(245,158,11,0.15);
                background: rgba(245,158,11,0.15);
                color: #fbbf24;
                border: 1px solid rgba(245,158,11,0.4);
                border: 1px solid rgba(245,158,11,0.4);
            }}
            .result-time-big {{
                font-size: 26px;
                font-weight: 800;
                color: #38bdf8;
                letter-spacing: 2px;
                font-family: "SF Mono", "Fira Code", "Courier New", Courier, monospace;
                font-variant-numeric: tabular-nums;
                line-height: 1.1;
                text-shadow: 0 0 10px rgba(56,189,248,0.35);
            }}
            .result-date {{
            .result-date {{
                font-size: 12px;
                color: #94a3b8;
                margin-top: 2px;
                font-weight: 500;
            }}
            .result-msg {{
                font-size: 11px;
                color: #38bdf8;
                margin-top: 6px;
                line-height: 1.5;
            }}
        </style>
    </head>
    <body>
        <div class="camera-container">
            <!-- Màn hình tắt -->
            <div id="offScreen" class="off-screen">
                <div class="icon">📷</div>
                <div class="msg">Webcam đang ở trạng thái TẮT</div>
                <div class="sub">Nhấn "Bật Webcam" để kích hoạt</div>
                <div class="sub">Nhấn "Bật Webcam" để kích hoạt</div>
            </div>

            <!-- Video -->
            <!-- Video -->
            <video id="webcamVideo" autoplay playsinline muted></video>

            <!-- Canvas vẽ Bounding Box realtime -->
            <canvas id="detectionCanvas"></canvas>

            <!-- HUD Overlay -->
            <div id="hudOverlay" class="hud-overlay">
                <div class="live-badge">
                    <div class="live-dot"></div>
                    <span>YOLO11 PPE LIVE</span>
                </div>
                <div id="fpsBadge" class="fps-badge">
                    <span>⚡ 0 ms | 0 FPS</span>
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

            <!-- Clock overlay (top center) -->
            <div id="clockOverlay" class="clock-overlay">
                <div id="clockTime" class="clock-time">00:00:00</div>
                <div id="clockDate" class="clock-date">Đang tải...</div>
            </div>

            <!-- Flash -->
            <div id="flashEffect" class="flash-effect"></div>
        </div>

        <!-- Nút điều khiển -->
        <!-- Nút điều khiển -->
        <div class="control-panel">
            <button id="btnStart"    class="btn btn-start"    onclick="startCamera()">▶️ Bật Webcam</button>
            <button id="btnCheckIn"  class="btn btn-checkin"  style="display:none" onclick="captureAttendance('CHECK_IN')">🟢 Vào ca</button>
            <button id="btnCheckOut" class="btn btn-checkout" style="display:none" onclick="captureAttendance('CHECK_OUT')">🔴 Ra ca</button>
            <button id="btnStop"     class="btn btn-stop"     style="display:none" onclick="stopCamera()">⏹️ Tắt</button>
            <button id="btnStart"    class="btn btn-start"    onclick="startCamera()">▶️ Bật Webcam</button>
            <button id="btnCheckIn"  class="btn btn-checkin"  style="display:none" onclick="captureAttendance('CHECK_IN')">🟢 Vào ca</button>
            <button id="btnCheckOut" class="btn btn-checkout" style="display:none" onclick="captureAttendance('CHECK_OUT')">🔴 Ra ca</button>
            <button id="btnStop"     class="btn btn-stop"     style="display:none" onclick="stopCamera()">⏹️ Tắt</button>
        </div>

        <!-- Kết quả chấm công -->
        <!-- Kết quả chấm công -->
        <div id="resultCard" class="result-card">
            <img id="resultThumb" class="result-thumb" src="" alt="Snapshot"/>
            <img id="resultThumb" class="result-thumb" src="" alt="Snapshot"/>
            <div class="result-details">
                <div id="resultBadge"   class="result-badge badge-checkin">VÀO CA</div>
                <div id="resultTimeBig" class="result-time-big">--:--:--</div>
                <div id="resultDate"    class="result-date">--/--/----</div>
                <div id="resultMsg"     class="result-msg">Đang gửi lên máy chủ...</div>
            </div>
        </div>

        <!-- Canvas ẩn để capture frame gửi backend -->
        <canvas id="captureCanvas" style="display: none;"></canvas>

        <script>
            const BACKEND_URL = "{backend_url}";
            const PPE_ENDPOINT = "{ppe_detect_url}";

            let videoStream = null;
            let clockTimer  = null;
            let detectInterval = null;
            let isDetecting = false;

            const video         = document.getElementById("webcamVideo");
            const offScreen     = document.getElementById("offScreen");
            const hudOverlay    = document.getElementById("hudOverlay");
            const clockOverlay  = document.getElementById("clockOverlay");
            const clockTime     = document.getElementById("clockTime");
            const clockDate     = document.getElementById("clockDate");
            const flashEffect   = document.getElementById("flashEffect");
            const canvas        = document.getElementById("captureCanvas");
            const detectionCanvas = document.getElementById("detectionCanvas");
            const detCtx        = detectionCanvas.getContext("2d");

            const resultCard    = document.getElementById("resultCard");
            const resultThumb   = document.getElementById("resultThumb");
            const resultBadge   = document.getElementById("resultBadge");
            const resultTimeBig = document.getElementById("resultTimeBig");
            const resultDate    = document.getElementById("resultDate");
            const resultMsg     = document.getElementById("resultMsg");

            const btnStart      = document.getElementById("btnStart");
            const btnCheckIn    = document.getElementById("btnCheckIn");
            const btnCheckOut   = document.getElementById("btnCheckOut");
            const btnStop       = document.getElementById("btnStop");

            const fpsBadge      = document.getElementById("fpsBadge");
            const ppePill       = document.getElementById("ppePill");
            const tagHelmet     = document.getElementById("tagHelmet");
            const tagVest       = document.getElementById("tagVest");
            const iconHelmet    = document.getElementById("iconHelmet");
            const iconVest      = document.getElementById("iconVest");

            const DAYS = ["Chủ nhật","Thứ hai","Thứ ba","Thứ tư","Thứ năm","Thứ sáu","Thứ bảy"];

            // Bảng màu cho các class YOLO
            const CLASS_COLORS = {{
                "person": "#f59e0b",
                "helmet": "#10b981",
                "safety_vest": "#38bdf8",
                "no_helmet": "#ef4444",
                "no_vest": "#f43f5e"
            }};

            // ── Đồng hồ real-time ──
            function updateClock() {{
                const now = new Date();
                const hh = String(now.getHours()).padStart(2,"0");
                const mm = String(now.getMinutes()).padStart(2,"0");
                const ss = String(now.getSeconds()).padStart(2,"0");
                const dd = String(now.getDate()).padStart(2,"0");
                const mo = String(now.getMonth()+1).padStart(2,"0");
                const yy = now.getFullYear();
                clockTime.textContent = `${{hh}}:${{mm}}:${{ss}}`;
                clockDate.textContent = `${{DAYS[now.getDay()]}} \u2022 ${{dd}}/${{mo}}/${{yy}}`;
            }}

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
                    videoStream     = stream;
                    videoStream     = stream;
                    video.srcObject = stream;

                    video.onloadedmetadata = () => {{
                        detectionCanvas.width  = video.videoWidth || 640;
                        detectionCanvas.height = video.videoHeight || 480;
                    }};

                    offScreen.style.display    = "none";
                    hudOverlay.style.display   = "block";
                    clockOverlay.style.display = "block";

                    btnStart.style.display    = "none";
                    btnCheckIn.style.display  = "flex";
                    btnCheckOut.style.display = "flex";
                    btnStop.style.display     = "flex";

                    updateClock();
                    clockTimer = setInterval(updateClock, 1000);

                    // Bắt đầu vòng lặp Realtime PPE Detection (~3.3 FPS)
                    startRealtimePPEDetection();
                }} catch(err) {{
                    alert("Không thể truy cập Webcam: " + (err.message || "Vui lòng cấp quyền truy cập camera."));
                }}
            }}

            // ── Tắt camera ──
            function stopCamera() {{
                if (detectInterval) {{
                    clearInterval(detectInterval);
                    detectInterval = null;
                }}
                if (clockTimer) {{
                    clearInterval(clockTimer);
                    clockTimer = null;
                }}
                if (videoStream) {{
                    videoStream.getTracks().forEach(t => t.stop());
                    videoStream = null;
                }}
                video.srcObject = null;

                offScreen.style.display    = "flex";
                hudOverlay.style.display   = "none";
                clockOverlay.style.display = "none";
                detCtx.clearRect(0, 0, detectionCanvas.width, detectionCanvas.height);

                btnStart.style.display    = "flex";
                btnCheckIn.style.display  = "none";
                btnCheckOut.style.display = "none";
                btnStop.style.display     = "none";
                btnStop.style.display     = "none";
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
                    }} finally {{
                        isDetecting = false;
                    }}
                }}, 300);
            }}

            async function performPPEDetection() {{
                const width  = video.videoWidth || 640;
                const height = video.videoHeight || 480;
                canvas.width  = width;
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

                if (!res.ok) return;
                const data = await res.json();
                const totalTime = Math.round(performance.now() - startTime);

                fpsBadge.textContent = "⚡ " + (data.inference_time_ms || totalTime) + " ms | " + (data.fps || Math.round(1000/totalTime)) + " FPS";
                updatePPEStatusUI(data);
                drawDetections(data.detections || [], width, height);
            }}

            function updatePPEStatusUI(data) {{
                if (data.status === "PASS") {{
                    ppePill.className = "ppe-pill ppe-pill-pass";
                    ppePill.innerHTML = "<span>🛡️ PPE: ĐẠT</span>";
                }} else if (data.status === "FAIL") {{
                    ppePill.className = "ppe-pill ppe-pill-fail";
                    ppePill.innerHTML = "<span>⚠️ PPE: KHÔNG ĐẠT</span>";
                }} else {{
                    ppePill.className = "ppe-pill ppe-pill-none";
                    ppePill.innerHTML = "<span>👤 " + (data.status_message || "Không phát hiện công nhân") + "</span>";
                }}

                if (data.helmet) {{
                    tagHelmet.className = "ppe-tag ppe-tag-ok";
                    iconHelmet.textContent = "✅";
                }} else {{
                    tagHelmet.className = "ppe-tag ppe-tag-miss";
                    iconHelmet.textContent = "❌";
                }}

                if (data.safety_vest) {{
                    tagVest.className = "ppe-tag ppe-tag-ok";
                    iconVest.textContent = "✅";
                }} else {{
                    tagVest.className = "ppe-tag ppe-tag-miss";
                    iconVest.textContent = "❌";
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

                    // Video scaleX(-1) nên canvas cũng lật trục X tương ứng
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

                const captureTime  = new Date();
                const isoTimestamp = captureTime.toISOString();

                // Flash effect
                flashEffect.style.opacity = "0.85";
                setTimeout(() => {{ flashEffect.style.opacity = "0"; }}, 150);
                setTimeout(() => {{ flashEffect.style.opacity = "0"; }}, 150);

                const w = video.videoWidth  || 640;
                const h = video.videoHeight || 480;
                canvas.width  = w;
                canvas.height = h;

                const ctx = canvas.getContext("2d");
                ctx.translate(w, 0);
                ctx.translate(w, 0);
                ctx.scale(-1, 1);
                ctx.drawImage(video, 0, 0, w, h);

                // In timestamp lên ảnh (góc dưới phải)
                ctx.setTransform(1, 0, 0, 1, 0, 0);
                const hh = String(captureTime.getHours()).padStart(2,"0");
                const mm = String(captureTime.getMinutes()).padStart(2,"0");
                const ss = String(captureTime.getSeconds()).padStart(2,"0");
                const dd = String(captureTime.getDate()).padStart(2,"0");
                const mo = String(captureTime.getMonth()+1).padStart(2,"0");
                const yy = captureTime.getFullYear();
                const label    = actionType === "CHECK_IN" ? "VÀO CA" : "RA CA";
                const timeStr  = `${{hh}}:${{mm}}:${{ss}}`;
                const dateStr  = `${{dd}}/${{mo}}/${{yy}}`;
                const fullText = `[${{label}}] ${{timeStr}}  ${{dateStr}}`;

                const fontSize = Math.max(16, Math.round(w * 0.028));
                ctx.font = `bold ${{fontSize}}px "Courier New", monospace`;
                const textW = ctx.measureText(fullText).width;
                const padX = 14, padY = 8;
                const boxH = fontSize + padY * 2;
                const boxW = textW + padX * 2;
                const boxX = w - boxW - 14;
                const boxY = h - boxH - 14;

                ctx.fillStyle = "rgba(9,13,22,0.78)";
                ctx.beginPath();
                if (ctx.roundRect) {{
                    ctx.roundRect(boxX, boxY, boxW, boxH, 6);
                }} else {{
                    ctx.rect(boxX, boxY, boxW, boxH);
                }}
                ctx.fill();
                ctx.strokeStyle = actionType === "CHECK_IN" ? "#10b981" : "#f59e0b";
                ctx.lineWidth = 2;
                ctx.stroke();
                ctx.fillStyle = "#f8fafc";
                ctx.fillText(fullText, boxX + padX, boxY + padY + fontSize * 0.82);

                const dataUrl = canvas.toDataURL("image/jpeg", 0.92);

                // Cập nhật Result Card
                resultThumb.src = dataUrl;
                if (actionType === "CHECK_IN") {{
                    resultBadge.textContent = "🟢 VÀO CA";
                    resultBadge.className   = "result-badge badge-checkin";
                    resultBadge.textContent = "🟢 VÀO CA";
                    resultBadge.className   = "result-badge badge-checkin";
                }} else {{
                    resultBadge.textContent = "🔴 RA CA";
                    resultBadge.className   = "result-badge badge-checkout";
                }}
                resultTimeBig.textContent = timeStr;
                resultDate.textContent    = `${{DAYS[captureTime.getDay()]}} \u2022 ${{dateStr}}`;
                resultMsg.textContent     = "⏳ Đang gửi lên máy chủ...";
                resultCard.style.display  = "flex";

                sendToBackend(actionType, dataUrl, isoTimestamp);
                sendToBackend(actionType, dataUrl, isoTimestamp);
            }}

            async function sendToBackend(actionType, base64Image, isoTimestamp) {{
            async function sendToBackend(actionType, base64Image, isoTimestamp) {{
                try {{
                    const res = await fetch(BACKEND_URL, {{
                    const res = await fetch(BACKEND_URL, {{
                        method: "POST",
                        headers: {{ "Content-Type": "application/json" }},
                        headers: {{ "Content-Type": "application/json" }},
                        body: JSON.stringify({{
                            action_type: actionType,
                            image_base64: base64Image,
                            client_timestamp: isoTimestamp
                            image_base64: base64Image,
                            client_timestamp: isoTimestamp
                        }})
                    }});
                    if (res.ok) {{
                        const data = await res.json();
                        const ts   = data.timestamp || "??";
                        const lbl  = actionType === "CHECK_IN" ? "Vào ca" : "Ra ca";
                        const ppeStatusText = data.ppe_status ? (" • " + data.ppe_status) : "";
                        resultMsg.innerHTML =
                            `✅ Đã lưu — <strong>${{lbl}}: ${{ts}}</strong>${{ppeStatusText}}` +
                            `<br><span style="font-size:11px;color:#94a3b8;">File: ${{data.image_filename}}</span>`;
                    }} else {{
                        const err = await res.json().catch(() => ({{}}));
                        resultMsg.textContent = `⚠️ Lỗi (${{res.status}}): ${{err.detail || "Không rõ"}}`;
                    }}
                }} catch(e) {{
                    resultMsg.textContent = "⚠️ Không thể kết nối Backend.";
                }}
            }}
        </script>
    </body>
    </html>
    """
    components.html(html_code, height=620, scrolling=False)
