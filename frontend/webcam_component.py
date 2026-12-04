"""
Kiosk Webcam Component v3 — Trạm chấm công tự động (KHÔNG nhập mã).

Luồng:
  1. Công nhân bấm "Bật Webcam".
  2. Hệ thống tự động nhận diện khuôn mặt mỗi ~2.5s:
     → POST /api/attendance/capture/identify (MiniFASNet Liveness + ArcFace 1:N).
  3. Khi nhận diện thành công → hiển thị thông tin công nhân bên phải,
     bật 2 nút CHECK IN / CHECK OUT.
  4. Công nhân bấm nút → backend xác minh lại toàn bộ (liveness + PPE) rồi ghi nhận.

Không có ô nhập mã. Không thao tác bàn phím. Toàn bộ thông báo tiếng Việt.
"""

import os
from frontend.ui_frame import render_ui_frame


def render_webcam_component(
    backend_url: str = os.getenv("KIOSK_CAPTURE_URL", "http://127.0.0.1:8000/api/attendance/capture"),
    ppe_detect_url: str = os.getenv("KIOSK_PPE_URL", "http://127.0.0.1:8000/api/ppe/detect"),
    identify_url: str = os.getenv("KIOSK_IDENTIFY_URL", "http://127.0.0.1:8000/api/attendance/capture/identify"),
):
    """Render toàn bộ UI Kiosk 2 cột: camera (trái) + thông tin & thao tác (phải)."""
    html_code = f"""
    <!DOCTYPE html>
    <html lang="vi">
    <head>
        <meta charset="UTF-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1.0" />
        <style>
            * {{
                box-sizing: border-box; margin: 0; padding: 0;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            }}
            html, body {{
                background: #f1f5f9; color: #0f172a;
                width: 100%; min-height: 100%;
            }}
            .kiosk-wrap {{
                display: grid;
                grid-template-columns: 65fr 35fr;
                gap: 18px;
                width: 100%;
            }}
            @media (max-width: 900px) {{
                .kiosk-wrap {{ grid-template-columns: 1fr; }}
            }}

            /* ══════ CỘT TRÁI — CAMERA ══════ */
            .col-left {{ min-width: 0; }}
            .kiosk-title {{
                font-size: 20px; font-weight: 800; color: #0f172a;
                letter-spacing: 0.02em;
            }}
            .kiosk-subtitle {{ font-size: 13px; color: #64748b; margin-top: 2px; }}

            .kiosk-top-bar {{
                display: flex; justify-content: space-between; align-items: center;
                background: #0f172a; border-radius: 12px;
                padding: 12px 18px; margin: 10px 0 12px;
                color: #f8fafc;
            }}
            .kiosk-clock {{
                font-size: 26px; font-weight: 800;
                font-variant-numeric: tabular-nums;
                color: #38bdf8;
                letter-spacing: 1px;
            }}
            .kiosk-clock-date {{ font-size: 12px; color: #94a3b8; text-align: right; margin-top: 2px; }}
            .sys-state {{
                padding: 4px 14px; border-radius: 8px;
                font-size: 12px; font-weight: 700; letter-spacing: 0.05em;
                align-self: center;
            }}
            .sys-ready    {{ background: rgba(148,163,184,.2); color: #cbd5e1; }}
            .sys-processing{{ background: rgba(56,189,248,.2); color: #38bdf8; animation: blink 1.2s infinite; }}
            .sys-error    {{ background: rgba(239,68,68,.25); color: #f87171; }}
            @keyframes blink {{ 50% {{ opacity: .5; }} }}

            .camera-box {{
                position: relative; width: 100%; aspect-ratio: 16 / 9;
                background: #090d16; border-radius: 16px; overflow: hidden;
                box-shadow: 0 12px 40px -12px rgba(15,23,42,.35);
            }}
            .camera-box video {{
                position: absolute; inset: 0; width: 100%; height: 100%;
                object-fit: cover; transform: scaleX(-1);
            }}
            #detCanvas {{
                position: absolute; inset: 0; width: 100%; height: 100%;
                pointer-events: none; z-index: 5;
            }}
            .cam-off {{
                position: absolute; inset: 0; z-index: 10;
                display: flex; flex-direction: column;
                justify-content: center; align-items: center;
                gap: 10px; text-align: center; padding: 24px;
                background: radial-gradient(80% 80% at 50% 40%, #101a2e, #05080e);
                color: #94a3b8;
            }}
            .cam-off .ico {{
                width: 68px; height: 68px; border-radius: 18px;
                border: 1px solid rgba(56,189,248,.4);
                background: rgba(56,189,248,.08);
                display: flex; align-items: center; justify-content: center;
                font-size: 30px;
            }}
            .cam-off .t {{ font-size: 16px; font-weight: 700; color: #e2e8f0; }}
            .cam-off .s {{ font-size: 13px; max-width: 400px; line-height: 1.6; }}

            .face-frame {{
                position: absolute; top: 50%; left: 50%;
                transform: translate(-50%, -52%);
                width: 30%; aspect-ratio: 3 / 4;
                border: 2px dashed rgba(56,189,248,.55);
                border-radius: 50% 50% 46% 46% / 36% 36% 52% 52%;
                pointer-events: none; z-index: 6; display: none;
            }}
            .face-frame::after {{
                content: "Đặt khuôn mặt vào khung";
                position: absolute; bottom: -30px; left: 50%;
                transform: translateX(-50%);
                white-space: nowrap;
                font-size: 12px; font-weight: 600; color: rgba(165,243,252,.85);
                background: rgba(9,13,22,.7); padding: 3px 12px; border-radius: 8px;
            }}

            .scan-line {{
                position: absolute; left: 10%; right: 10%; height: 2px;
                background: linear-gradient(90deg, transparent, #38bdf8, transparent);
                box-shadow: 0 0 10px #38bdf8;
                top: 0; z-index: 7; pointer-events: none; display: none;
                animation: scanmove 2.2s infinite ease-in-out;
            }}
            @keyframes scanmove {{
                0% {{ top: 4%; }} 50% {{ top: 94%; }} 100% {{ top: 4%; }}
            }}

            .live-pill {{
                position: absolute; top: 12px; left: 12px; z-index: 8;
                background: rgba(9,13,22,.75); border: 1px solid #10b981;
                color: #34d399; font-size: 11px; font-weight: 700;
                padding: 4px 12px; border-radius: 999px;
                display: none; align-items: center; gap: 6px;
                backdrop-filter: blur(4px);
            }}
            .live-pill .d {{ width: 7px; height: 7px; background: #10b981; border-radius: 50%; animation: blink 1.4s infinite; }}

            /* Trạng thái bước dưới camera */
            .step-bar {{
                display: flex; gap: 6px; margin-top: 10px; flex-wrap: wrap;
            }}
            .step-chip {{
                flex: 1; min-width: 110px; text-align: center;
                background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px;
                padding: 8px 6px; font-size: 11.5px; font-weight: 600; color: #94a3b8;
                transition: all .25s;
            }}
            .step-chip.active {{
                background: #0f172a; color: #38bdf8; border-color: #0f172a;
                box-shadow: 0 4px 14px -4px rgba(15,23,42,.4);
            }}
            .step-chip.done {{ background: #ecfdf5; color: #059669; border-color: #a7f3d0; }}

            .ppe-hud {{
                position: absolute; bottom: 10px; left: 10px; right: 10px; z-index: 8;
                display: none; justify-content: space-between; align-items: center; gap: 8px;
            }}
            .ppe-pill {{
                padding: 5px 12px; border-radius: 8px; font-size: 11.5px; font-weight: 700;
                background: rgba(9,13,22,.85); backdrop-filter: blur(4px);
            }}
            .pp-pass {{ border: 1px solid #10b981; color: #34d399; }}
            .pp-fail {{ border: 1px solid #ef4444; color: #f87171; }}
            .pp-unk  {{ border: 1px solid #f59e0b; color: #fbbf24; }}
            .ppe-tags {{ display: flex; gap: 6px; }}
            .ptag {{
                padding: 5px 10px; border-radius: 8px; font-size: 11.5px; font-weight: 700;
                background: rgba(9,13,22,.85); backdrop-filter: blur(4px);
            }}
            .pt-ok   {{ border: 1px solid #10b981; color: #34d399; }}
            .pt-miss {{ border: 1px solid #ef4444; color: #f87171; }}
            .pt-unk  {{ border: 1px solid #f59e0b; color: #fbbf24; }}

            .btn-cam {{
                margin-top: 12px; width: 100%;
                padding: 13px; font-size: 15px; font-weight: 800;
                background: #0f172a; color: #fff; border: none; border-radius: 12px;
                cursor: pointer; letter-spacing: .03em;
                transition: transform .1s;
            }}
            .btn-cam:active {{ transform: scale(.98); }}
            .btn-cam.stop {{ background: #475569; margin-top: 8px; }}

            /* ══════ CỘT PHẢI — THÔNG TIN & THAO TÁC ══════ */
            .col-right {{ display: flex; flex-direction: column; gap: 14px; min-width: 0; }}

            .info-card {{
                background: #ffffff; border: 1px solid #e2e8f0;
                border-radius: 16px; padding: 18px;
                box-shadow: 0 4px 20px -8px rgba(15,23,42,.08);
            }}
            .info-card h4 {{
                font-size: 12px; font-weight: 700; color: #64748b;
                text-transform: uppercase; letter-spacing: .08em; margin-bottom: 12px;
            }}

            .worker-found {{ display: flex; gap: 14px; align-items: center; }}
            .worker-avatar {{
                width: 76px; height: 76px; border-radius: 14px;
                object-fit: cover; border: 2px solid #0284c7; flex-shrink: 0;
                background: #f1f5f9;
            }}
            .worker-avatar.placeholder {{
                display: flex; align-items: center; justify-content: center;
                font-size: 34px; color: #cbd5e1;
            }}
            .worker-meta {{ min-width: 0; }}
            .worker-name {{ font-size: 18px; font-weight: 800; color: #0f172a; line-height: 1.25; }}
            .worker-code {{ font-size: 13px; font-weight: 700; color: #0284c7; margin-top: 2px; }}
            .worker-dept {{ font-size: 12.5px; color: #64748b; margin-top: 2px; }}

            .worker-absent {{
                display: flex; flex-direction: column; align-items: center;
                gap: 8px; padding: 18px 8px; text-align: center;
            }}
            .worker-absent .ico {{
                width: 56px; height: 56px; border-radius: 50%;
                background: #f1f5f9; display: flex; align-items: center; justify-content: center;
                font-size: 24px; color: #94a3b8;
            }}
            .worker-absent .t {{ font-size: 13.5px; font-weight: 600; color: #475569; line-height: 1.5; }}

            .verify-badges {{ display: flex; gap: 6px; margin-top: 12px; flex-wrap: wrap; }}
            .vbadge {{
                padding: 3px 10px; border-radius: 8px; font-size: 10.5px; font-weight: 700;
            }}
            .vb-ok   {{ background: #ecfdf5; color: #059669; border: 1px solid #a7f3d0; }}
            .vb-warn {{ background: #fffbeb; color: #b45309; border: 1px solid #fde68a; }}
            .vb-off  {{ background: #f8fafc; color: #64748b; border: 1px solid #e2e8f0; }}

            .action-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
            .btn-act {{
                padding: 18px 10px; border: none; border-radius: 14px;
                font-size: 15px; font-weight: 800; color: #fff; cursor: pointer;
                display: flex; flex-direction: column; align-items: center; gap: 4px;
                letter-spacing: .02em; transition: transform .1s, box-shadow .15s;
            }}
            .btn-act:disabled {{ opacity: .4; cursor: not-allowed; transform: none !important; box-shadow: none !important; }}
            .btn-act .ico {{ font-size: 22px; }}
            .btn-act .sm {{ font-size: 11px; font-weight: 600; opacity: .85; }}
            .btn-checkin  {{ background: linear-gradient(135deg, #059669, #047857); box-shadow: 0 8px 20px -6px rgba(5,150,105,.5); }}
            .btn-checkin:not(:disabled):hover {{ transform: translateY(-2px); }}
            .btn-checkout {{ background: linear-gradient(135deg, #d97706, #b45309); box-shadow: 0 8px 20px -6px rgba(217,119,6,.5); }}
            .btn-checkout:not(:disabled):hover {{ transform: translateY(-2px); }}

            .ppe-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
            .ppe-item {{
                background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px;
                padding: 10px 12px; display: flex; justify-content: space-between; align-items: center;
            }}
            .ppe-item .lbl {{ font-size: 12.5px; font-weight: 600; color: #475569; }}
            .ppe-item .st  {{ font-size: 11.5px; font-weight: 800; padding: 3px 10px; border-radius: 8px; }}
            .st-ok   {{ background: #ecfdf5; color: #059669; }}
            .st-miss {{ background: #fef2f2; color: #dc2626; }}
            .st-unk  {{ background: #f8fafc; color: #94a3b8; }}

            .guide-list {{ list-style: none; }}
            .guide-list li {{
                display: flex; gap: 8px; align-items: flex-start;
                font-size: 12.5px; color: #475569; line-height: 1.55; margin-bottom: 8px;
            }}
            .guide-list li .b {{ color: #0284c7; font-weight: 700; }}

            .result-banner {{
                display: none; border-radius: 12px; padding: 12px 16px;
                font-size: 13.5px; font-weight: 600; line-height: 1.5;
                align-items: center; gap: 10px;
            }}
            .result-banner.show {{ display: flex; }}
            .rb-success {{ background: #ecfdf5; color: #065f46; border: 1px solid #a7f3d0; }}
            .rb-fail    {{ background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; }}
        </style>
    </head>
    <body>
    <div class="kiosk-wrap">

        <!-- ════ CỘT TRÁI ════ -->
        <div class="col-left">
            <div class="kiosk-title">TRẠM CHẤM CÔNG TỰ ĐỘNG</div>
            <div class="kiosk-subtitle">Nhận diện khuôn mặt và kiểm tra an toàn lao động</div>

            <div class="kiosk-top-bar">
                <div>
                    <div class="kiosk-clock" id="kClock">--:--:--</div>
                </div>
                <div>
                    <div class="kiosk-clock-date" id="kDate">--- --</div>
                    <span class="sys-state sys-ready" id="sysState">SẴN SÀNG</span>
                </div>
            </div>

            <div class="camera-box">
                <video id="vid" autoplay playsinline muted></video>
                <canvas id="detCanvas"></canvas>
                <div class="face-frame" id="faceFrame"></div>
                <div class="scan-line" id="scanLine"></div>
                <div class="live-pill" id="livePill"><span class="d"></span> ĐANG NHẬN DIỆN</div>

                <div class="ppe-hud" id="ppeHud">
                    <div class="ppe-pill pp-unk" id="ppePill">Chưa kiểm tra PPE</div>
                    <div class="ppe-tags">
                        <div class="ptag pt-unk" id="tagH">❓ Mũ</div>
                        <div class="ptag pt-unk" id="tagV">❓ Áo</div>
                    </div>
                </div>

                <div class="cam-off" id="camOff">
                    <div class="ico">📷</div>
                    <div class="t">Camera đang tắt</div>
                    <div class="s">Bấm nút "BẬT CAMERA" phía dưới để bắt đầu.<br/>Hệ thống sẽ tự động nhận diện khuôn mặt.</div>
                </div>
            </div>

            <div class="step-bar">
                <div class="step-chip" id="st1">① Tìm khuôn mặt</div>
                <div class="step-chip" id="st2">② Xác minh khuôn mặt</div>
                <div class="step-chip" id="st3">③ Nhận diện công nhân</div>
                <div class="step-chip" id="st4">④ Kiểm tra PPE</div>
                <div class="step-chip" id="st5">⑤ Hoàn tất</div>
            </div>

            <button class="btn-cam" id="btnCam" onclick="startCam()">▶ BẬT CAMERA</button>
            <button class="btn-cam stop" id="btnCamStop" style="display:none" onclick="stopCam()">⏹ TẮT CAMERA</button>
        </div>

        <!-- ════ CỘT PHẢI ════ -->
        <div class="col-right">
            <div class="result-banner" id="banner"></div>

            <div class="info-card">
                <h4>👤 Công nhân</h4>
                <div id="workerBox">
                    <div class="worker-absent">
                        <div class="ico">🧍</div>
                        <div class="t">Vui lòng đứng trước camera<br/>để hệ thống nhận diện</div>
                    </div>
                </div>
                <div class="verify-badges" id="vBadges" style="display:none">
                    <span class="vbadge vb-ok" id="vbLive">Khuôn mặt: Hợp lệ</span>
                    <span class="vbadge vb-ok" id="vbId">Danh tính: Đã xác nhận</span>
                </div>
            </div>

            <div class="info-card">
                <h4>✅ Thao tác chấm công</h4>
                <div class="action-grid">
                    <button class="btn-act btn-checkin" id="btnIn" disabled onclick="doCapture('CHECK_IN')">
                        <span class="ico">🟢</span>
                        CHECK IN<span class="sm">VÀO CA</span>
                    </button>
                    <button class="btn-act btn-checkout" id="btnOut" disabled onclick="doCapture('CHECK_OUT')">
                        <span class="ico">🔴</span>
                        CHECK OUT<span class="sm">RA CA</span>
                    </button>
                </div>
            </div>

            <div class="info-card">
                <h4>🦺 Kiểm tra an toàn PPE</h4>
                <div class="ppe-grid">
                    <div class="ppe-item">
                        <span class="lbl">⛑️ Mũ bảo hộ</span>
                        <span class="st st-unk" id="ppeH">CHƯA KIỂM TRA</span>
                    </div>
                    <div class="ppe-item">
                        <span class="lbl">🦷 Áo phản quang</span>
                        <span class="st st-unk" id="ppeV">CHƯA KIỂM TRA</span>
                    </div>
                </div>
            </div>

            <div class="info-card">
                <h4>📋 Hướng dẫn tại trạm</h4>
                <ul class="guide-list">
                    <li><span class="b">①</span> Đứng cách camera 0.6 – 1.2m, nhìn thẳng.</li>
                    <li><span class="b">②</span> Đảm bảo khuôn mặt đủ sáng, không bị che.</li>
                    <li><span class="b">③</span> Đội mũ bảo hộ, mặc áo phản quang khi vào ca.</li>
                    <li><span class="b">④</span> Chờ hệ thống nhận diện rồi bấm nút chấm công.</li>
                </ul>
            </div>
        </div>
    </div>

    <canvas id="capCanvas" style="display:none"></canvas>

    <script>
        const CAPTURE_URL  = "{backend_url}";
        const PPE_URL      = "{ppe_detect_url}";
        const IDENTIFY_URL = "{identify_url}";

        let stream = null, ppeTimer = null, idTimer = null;
        let ppeBusy = false, idBusy = false, capturing = false;
        let lastCaptureTs = 0;
        let identified = null;   // {{worker_code, worker_name, ...}}
        let lastIdOk = 0;
        const ID_INTERVAL = 2500;
        const CLIENT_COOLDOWN = 3000;

        const $ = id => document.getElementById(id);
        const vid = $("vid"), detCanvas = $("detCanvas"), detCtx = detCanvas.getContext("2d");
        const capCanvas = $("capCanvas");

        /* ── Đồng hồ ── */
        const DAYS = ["Chủ nhật","Thứ hai","Thứ ba","Thứ tư","Thứ năm","Thứ sáu","Thứ bảy"];
        function tick() {{
            const n = new Date();
            $("kClock").textContent = n.toLocaleTimeString("vi-VN", {{hour12:false}});
            $("kDate").textContent = DAYS[n.getDay()] + " • " + n.toLocaleDateString("vi-VN");
        }}
        tick(); setInterval(tick, 1000);

        /* ── Trạng thái hệ thống ── */
        function sysState(state, hint) {{
            const el = $("sysState");
            el.className = "sys-state " + (state === "SẴN SÀNG" ? "sys-ready" :
                             state === "LỖI" ? "sys-error" : "sys-processing");
            el.textContent = state;
        }}

        /* ── Step chips ── */
        function setSteps(active, doneList) {{
            [1,2,3,4,5].forEach(i => {{
                const c = $("st" + i);
                c.className = "step-chip" + (doneList.includes(i) ? " done" : i === active ? " active" : "");
            }});
        }}
        setSteps(0, []);

        /* ── Camera ── */
        async function startCam() {{
            try {{
                stream = await navigator.mediaDevices.getUserMedia({{
                    video: {{ width: {{ideal: 1280}}, height: {{ideal: 720}}, facingMode: "user" }},
                    audio: false
                }});
                vid.srcObject = stream;
                vid.onloadedmetadata = () => {{
                    detCanvas.width = vid.videoWidth || 1280;
                    detCanvas.height = vid.videoHeight || 720;
                }};
                $("camOff").style.display = "none";
                $("faceFrame").style.display = "block";
                $("scanLine").style.display = "block";
                $("livePill").style.display = "flex";
                $("ppeHud").style.display = "flex";
                $("btnCam").style.display = "none";
                $("btnCamStop").style.display = "block";
                sysState("ĐANG XỬ LÝ");
                setSteps(1, []);
                startLoops();
            }} catch (err) {{
                sysState("LỖI");
                alert("Không thể truy cập camera: " + (err.message || "Vui lòng cấp quyền camera."));
            }}
        }}

        function stopCam() {{
            if (ppeTimer) clearInterval(ppeTimer);
            if (idTimer) clearInterval(idTimer);
            ppeTimer = idTimer = null;
            if (stream) {{ stream.getTracks().forEach(t => t.stop()); stream = null; }}
            vid.srcObject = null;
            detCtx.clearRect(0, 0, detCanvas.width, detCanvas.height);
            $("camOff").style.display = "flex";
            $("faceFrame").style.display = "none";
            $("scanLine").style.display = "none";
            $("livePill").style.display = "none";
            $("ppeHud").style.display = "none";
            $("btnCam").style.display = "block";
            $("btnCamStop").style.display = "none";
            resetWorker();
            sysState("SẴN SÀNG");
            setSteps(0, []);
        }}

        function startLoops() {{
            startPPE();
            startIdentify();
        }}

        /* ── PPE realtime ── */
        function startPPE() {{
            if (ppeTimer) clearInterval(ppeTimer);
            ppeTimer = setInterval(async () => {{
                if (!stream || ppeBusy || vid.readyState < 2) return;
                ppeBusy = true;
                try {{
                    const w = vid.videoWidth || 640, h = vid.videoHeight || 480;
                    capCanvas.width = w; capCanvas.height = h;
                    capCanvas.getContext("2d").drawImage(vid, 0, 0, w, h);
                    const img = capCanvas.toDataURL("image/jpeg", 0.7);
                    const res = await fetch(PPE_URL, {{
                        method: "POST",
                        headers: {{"Content-Type": "application/json"}},
                        body: JSON.stringify({{image_base64: img, return_annotated: false}})
                    }});
                    if (res.ok) {{
                        const data = await res.json();
                        updatePPE(data);
                        drawBoxes(data.detections || [], w, h);
                    }}
                }} catch (e) {{ /* im lặng — PPE HUD giữ nguyên trạng thái */ }}
                finally {{ ppeBusy = false; }}
            }}, 400);
        }}

        function updatePPE(data) {{
            const ov = data.overall_status || data.status;
            const pill = $("ppePill");
            const pH = $("ppeH"), pV = $("ppeV");
            const tagH = $("tagH"), tagV = $("tagV");

            if (ov === "PASS") {{
                pill.className = "ppe-pill pp-pass"; pill.textContent = "PPE: ĐẠT";
                tagH.className = "ptag pt-ok"; tagH.textContent = "✅ Mũ";
                tagV.className = "ptag pt-ok"; tagV.textContent = "✅ Áo";
                pH.className = "st st-ok";  pH.textContent = "ĐẠT";
                pV.className = "st st-ok";  pV.textContent = "ĐẠT";
            }} else if (ov === "FAIL") {{
                pill.className = "ppe-pill pp-fail"; pill.textContent = "PPE: KHÔNG ĐẠT";
                tagH.className = "ptag " + (data.helmet_status === "COMPLIANT" ? "pt-ok" : "pt-miss");
                tagH.textContent = (data.helmet_status === "COMPLIANT" ? "✅" : "❌") + " Mũ";
                tagV.className = "ptag " + (data.vest_status === "COMPLIANT" ? "pt-ok" : "pt-miss");
                tagV.textContent = (data.vest_status === "COMPLIANT" ? "✅" : "❌") + " Áo";
                pH.className = "st " + (data.helmet_status === "COMPLIANT" ? "st-ok" : "st-miss");
                pH.textContent = data.helmet_status === "COMPLIANT" ? "ĐẠT" : "KHÔNG ĐẠT";
                pV.className = "st " + (data.vest_status === "COMPLIANT" ? "st-ok" : "st-miss");
                pV.textContent = data.vest_status === "COMPLIANT" ? "ĐẠT" : "KHÔNG ĐẠT";
            }} else {{
                pill.className = "ppe-pill pp-unk"; pill.textContent = "PPE: " + (data.status_message || "Chưa rõ");
                tagH.className = "ptag pt-unk"; tagH.textContent = "❓ Mũ";
                tagV.className = "ptag pt-unk"; tagV.textContent = "❓ Áo";
                pH.className = "st st-unk"; pH.textContent = "CHƯA KIỂM TRA";
                pV.className = "st st-unk"; pV.textContent = "CHƯA KIỂM TRA";
            }}
        }}

        function drawBoxes(dets, vidW, vidH) {{
            detCtx.clearRect(0, 0, detCanvas.width, detCanvas.height);
            if (!dets || dets.length === 0) return;
            const COLORS = {{"helmet":"#10b981","safety_vest":"#38bdf8","no_helmet":"#ef4444","no_vest":"#f43f5e","person":"#f59e0b"}};
            const LABELS = {{"helmet":"Mũ","safety_vest":"Áo","no_helmet":"Thiếu mũ","no_vest":"Thiếu áo","person":"Công nhân"}};
            dets.forEach(d => {{
                const [rx1, y1, rx2, y2] = d.bbox;
                const x1 = (vidW - rx2) * (detCanvas.width / vidW);
                const x2 = (vidW - rx1) * (detCanvas.width / vidW);
                const dy1 = y1 * (detCanvas.height / vidH);
                const dy2 = y2 * (detCanvas.height / vidH);
                const color = COLORS[d.class] || "#38bdf8";
                detCtx.strokeStyle = color;
                detCtx.lineWidth = d.class === "person" ? 3 : 2;
                detCtx.strokeRect(x1, dy1, x2 - x1, dy2 - dy1);
                const lbl = (LABELS[d.class] || d.class) + " " + Math.round(d.confidence * 100) + "%";
                detCtx.font = "bold 11px sans-serif";
                detCtx.fillStyle = color;
                detCtx.fillRect(x1, Math.max(dy1 - 18, 0), detCtx.measureText(lbl).width + 8, 18);
                detCtx.fillStyle = "#fff";
                detCtx.fillText(lbl, x1 + 4, Math.max(dy1 - 4, 12));
            }});
        }}

        /* ── Auto Identify (ArcFace 1:N) ── */
        function startIdentify() {{
            if (idTimer) clearInterval(idTimer);
            idTimer = setInterval(doIdentify, ID_INTERVAL);
            doIdentify();
        }}

        async function doIdentify() {{
            if (!stream || idBusy || capturing || vid.readyState < 2) return;
            idBusy = true;
            try {{
                const w = vid.videoWidth || 640, h = vid.videoHeight || 480;
                capCanvas.width = w; capCanvas.height = h;
                capCanvas.getContext("2d").drawImage(vid, 0, 0, w, h);
                const img = capCanvas.toDataURL("image/jpeg", 0.9);

                const res = await fetch(IDENTIFY_URL, {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}},
                    body: JSON.stringify({{image_base64: img}}),
                    signal: AbortSignal.timeout(8000)
                }});
                if (!res.ok) return;
                const data = await res.json();

                if (data.passed && data.worker_code) {{
                    lastIdOk = Date.now();
                    identified = data;
                    renderWorker(data);
                    enableActions();
                    setSteps(3, [1, 2]);
                    sysState("ĐANG XỬ LÝ");
                    $("livePill").innerHTML = '<span class="d"></span> ĐÃ NHẬN DIỆN';
                }} else {{
                    if (Date.now() - lastIdOk > 8000) {{
                        resetWorker();
                        if (data.identity_status === "NOT_INTEGRATED") {{
                            setSteps(0, []);
                            sysState("LỖI");
                            showBanner("fail", "Hệ thống nhận diện khuôn mặt chưa sẵn sàng (ArcFace chưa tích hợp hoặc chưa có công nhân nào đăng ký Face ID).");
                        }} else if (data.liveness_status === "SPOOF") {{
                            setSteps(2, [1]);
                            showBanner("fail", data.liveness_message || "Không thể xác minh khuôn mặt.");
                        }} else if (data.identity_status === "NOT_FOUND") {{
                            setSteps(3, [1, 2]);
                            showBanner("fail", "Không tìm thấy công nhân trong hệ thống. Vui lòng đăng ký Face ID với HR.");
                        }} else {{
                            setSteps(1, []);
                        }}
                        $("livePill").innerHTML = '<span class="d"></span> ĐANG NHẬN DIỆN';
                    }}
                }}
            }} catch (e) {{ /* mạng chập chờn — giữ trạng thái */ }}
            finally {{ idBusy = false; }}
        }}

        function renderWorker(data) {{
            const box = $("workerBox");
            const avatarSrc = data.worker_face_image
                ? "http://127.0.0.1:8000/static/" + data.worker_face_image
                : null;
            box.innerHTML = `
                <div class="worker-found">
                    ${{avatarSrc
                        ? `<img class="worker-avatar" src="${{avatarSrc}}" alt="ảnh"/>`
                        : `<div class="worker-avatar placeholder">👤</div>`}}
                    <div class="worker-meta">
                        <div class="worker-name">${{data.worker_name || ""}}</div>
                        <div class="worker-code">${{data.worker_code || ""}}</div>
                        <div class="worker-dept">${{data.worker_department || "—"}} • ${{data.worker_status === "ACTIVE" ? "Đang làm việc" : data.worker_status}}</div>
                    </div>
                </div>`;
            $("vBadges").style.display = "flex";
        }}

        function resetWorker() {{
            identified = null;
            $("btnIn").disabled = true;
            $("btnOut").disabled = true;
            $("workerBox").innerHTML = `
                <div class="worker-absent">
                    <div class="ico">🧍</div>
                    <div class="t">Vui lòng đứng trước camera<br/>để hệ thống nhận diện</div>
                </div>`;
            $("vBadges").style.display = "none";
        }}

        function enableActions() {{
            $("btnIn").disabled = false;
            $("btnOut").disabled = false;
        }}

        function showBanner(kind, msg) {{
            const b = $("banner");
            b.className = "result-banner show " + (kind === "ok" ? "rb-success" : "rb-fail");
            b.textContent = msg;
        }}

        /* ── Chấm công ── */
        async function doCapture(actionType) {{
            if (!stream || capturing) return;
            if (!identified || !identified.worker_code) {{
                showBanner("fail", "Chưa nhận diện được công nhân. Vui lòng đứng trước camera.");
                return;
            }}
            const nowMs = Date.now();
            if (nowMs - lastCaptureTs < CLIENT_COOLDOWN) {{
                showBanner("fail", "Thao tác quá nhanh — vui lòng chờ " +
                    Math.ceil((CLIENT_COOLDOWN - (nowMs - lastCaptureTs)) / 1000) + " giây.");
                return;
            }}

            capturing = true;
            lastCaptureTs = nowMs;
            $("btnIn").disabled = true;
            $("btnOut").disabled = true;
            sysState("ĐANG XỬ LÝ");
            setSteps(4, [1, 2, 3]);
            showBanner("ok", "Đang kiểm tra PPE và ghi nhận chấm công...");

            const w = vid.videoWidth || 640, h = vid.videoHeight || 480;
            capCanvas.width = w; capCanvas.height = h;
            capCanvas.getContext("2d").drawImage(vid, 0, 0, w, h);
            const img = capCanvas.toDataURL("image/jpeg", 0.92);

            try {{
                const res = await fetch(CAPTURE_URL, {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}},
                    body: JSON.stringify({{
                        worker_code: identified.worker_code,
                        action_type: actionType,
                        image_base64: img
                    }}),
                    signal: AbortSignal.timeout(15000)
                }});
                const data = await res.json().catch(() => null);

                if (res.ok && data && data.success) {{
                    setSteps(5, [1, 2, 3, 4]);
                    sysState("SẴN SÀNG");
                    showBanner("ok", "✅ " + (data.worker_name || "") + " — " + data.message);
                }} else {{
                    setSteps(4, [1, 2, 3]);
                    sysState("LỖI");
                    showBanner("fail", "❌ " + ((data && (data.message || data.detail)) || "Chấm công thất bại."));
                }}
            }} catch (e) {{
                sysState("LỖI");
                showBanner("fail", "Lỗi kết nối máy chủ. Vui lòng thử lại.");
            }} finally {{
                capturing = false;
                // Nút chỉ bật lại khi vẫn còn danh tính hợp lệ
                if (identified && Date.now() - lastIdOk < 8000) {{
                    $("btnIn").disabled = false;
                    $("btnOut").disabled = false;
                }}
            }}
        }}
    </script>
    </body>
    </html>
    """

    render_ui_frame(html_code, fallback_height=900)
