"""Client-side header clock. Ticks never request a Streamlit rerun."""

import base64
from pathlib import Path
from frontend.ui_frame import render_ui_frame

_ASSETS_DIR = Path(__file__).resolve().parent / "assets"
_AVATAR_PATH = _ASSETS_DIR / "avatar_small.png"


def _get_avatar_b64() -> str:
    if _AVATAR_PATH.exists():
        try:
            with open(_AVATAR_PATH, "rb") as f:
                return base64.b64encode(f.read()).decode("utf-8")
        except Exception:
            pass
    return ""


def render_kiosk_header() -> None:
    avatar_b64 = _get_avatar_b64()
    logo_img_tag = (
        f'<img src="data:image/png;base64,{avatar_b64}" alt="Logo" class="kiosk-logo">'
        if avatar_b64
        else '<span style="font-size:32px;">🛡️</span>'
    )

    html_code = f"""
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <style>
        * {{ box-sizing: border-box; }}
        body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
        .kiosk-header {{
            background: linear-gradient(135deg, #0f172a 0%, #1e293b 50%, #0369a1 100%);
            padding: 24px 36px; border-radius: 16px; color: white;
            display: flex; flex-wrap: wrap; justify-content: space-between;
            align-items: center; gap: 16px 24px;
        }}
        .brand-wrap {{
            display: flex; align-items: center; gap: 18px; flex: 1 1 600px;
        }}
        .kiosk-logo {{
            width: 68px; height: 68px; border-radius: 50%;
            background: #ffffff; padding: 2px;
            box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
            flex-shrink: 0;
            object-fit: contain;
        }}
        .heading {{ flex: 1; }}
        .kiosk-title {{ font-size: 28px; font-weight: 800; margin: 0 0 6px; }}
        .kiosk-sub {{ font-size: 15px; color: #93c5fd; margin: 0; }}
        .clock {{ font-size: 18px; font-weight: 600; color: #f8fafc;
            white-space: nowrap; font-variant-numeric: tabular-nums; }}
        @media (max-width: 600px) {{
            .kiosk-header {{ padding: 18px 16px; }}
            .kiosk-title {{ font-size: 22px; }}
            .kiosk-logo {{ width: 50px; height: 50px; }}
        }}
    </style>
</head>
<body>
    <header class="kiosk-header">
        <div class="brand-wrap">
            {logo_img_tag}
            <div class="heading">
                <h1 class="kiosk-title">Safe Worker - Trạm Chấm Công &amp; Giám Sát PPE</h1>
                <p class="kiosk-sub">Hệ thống điểm danh tự động nhận diện khuôn mặt và kiểm tra bảo hộ lao động bằng AI</p>
            </div>
        </div>
        <div class="clock">🕒 <time id="kioskClock" aria-label="Giờ Việt Nam"></time></div>
    </header>
    <script>
        const clock = document.getElementById("kioskClock");
        const formatter = new Intl.DateTimeFormat("en-GB", {{
            timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit",
            year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit",
            hourCycle: "h23"
        }});
        function updateClock() {{
            const now = new Date();
            const parts = Object.fromEntries(formatter.formatToParts(now).map(p => [p.type, p.value]));
            clock.textContent = `${{parts.day}}/${{parts.month}}/${{parts.year}} • ${{parts.hour}}:${{parts.minute}}:${{parts.second}}`;
            clock.dateTime = now.toISOString();
        }}
        updateClock();
        const timer = setInterval(updateClock, 1000);
        window.addEventListener("pagehide", () => clearInterval(timer));
    </script>
</body>
</html>
"""
    render_ui_frame(html_code, fallback_height=230)

