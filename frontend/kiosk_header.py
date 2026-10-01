"""Client-side header clock. Ticks never request a Streamlit rerun."""

from frontend.ui_frame import render_ui_frame


def render_kiosk_header() -> None:
    render_ui_frame("""
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <style>
        * { box-sizing: border-box; }
        body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
        .kiosk-header {
            background: linear-gradient(135deg, #0f172a 0%, #1e293b 50%, #0369a1 100%);
            padding: 30px 40px; border-radius: 16px; color: white;
            display: flex; flex-wrap: wrap; justify-content: space-between;
            align-items: center; gap: 16px 24px;
        }
        .heading { flex: 1 1 600px; }
        .kiosk-title { font-size: 32px; font-weight: 800; margin: 0 0 8px; }
        .kiosk-sub { font-size: 16px; color: #93c5fd; margin: 0; }
        .clock { font-size: 18px; font-weight: 600; color: #f8fafc;
            white-space: nowrap; font-variant-numeric: tabular-nums; }
        @media (max-width: 600px) {
            .kiosk-header { padding: 22px 20px; }
            .kiosk-title { font-size: 24px; }
        }
    </style>
</head>
<body>
    <header class="kiosk-header">
        <div class="heading">
            <h1 class="kiosk-title">🛡️ Safe Worker - Trạm Chấm Công &amp; Giám Sát PPE</h1>
            <p class="kiosk-sub">Hệ thống điểm danh tự động nhận diện khuôn mặt và kiểm tra bảo hộ lao động bằng AI</p>
        </div>
        <div class="clock">🕒 <time id="kioskClock" aria-label="Giờ Việt Nam"></time></div>
    </header>
    <script>
        const clock = document.getElementById("kioskClock");
        const formatter = new Intl.DateTimeFormat("en-GB", {
            timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit",
            year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit",
            hourCycle: "h23"
        });
        function updateClock() {
            const now = new Date();
            const parts = Object.fromEntries(formatter.formatToParts(now).map(p => [p.type, p.value]));
            clock.textContent = `${parts.day}/${parts.month}/${parts.year} • ${parts.hour}:${parts.minute}:${parts.second}`;
            clock.dateTime = now.toISOString();
        }
        updateClock();
        const timer = setInterval(updateClock, 1000);
        window.addEventListener("pagehide", () => clearInterval(timer));
    </script>
</body>
</html>
""", fallback_height=230)
