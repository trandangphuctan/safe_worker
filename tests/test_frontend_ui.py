"""UI regression checks; no camera, backend, model weights or database needed."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from frontend.kiosk_header import render_kiosk_header
from frontend.webcam_component import render_webcam_component


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class HomeTests(unittest.TestCase):
    def test_home_loads_with_backend_offline(self):
        with patch("frontend.api_client.check_backend_health", return_value=(False, "Backend offline")) as health:
            app = AppTest.from_file(str(PROJECT_ROOT / "frontend/Home.py")).run(timeout=15)
        self.assertEqual(len(app.exception), 0)
        health.assert_called_once()
        self.assertTrue(any("Backend offline" in warning.value for warning in app.warning))
        frames = app.get("iframe")
        self.assertEqual(len(frames), 2)
        self.assertIn('id="kioskClock"', frames[0].proto.srcdoc)
        self.assertIn('id="webcamVideo"', frames[1].proto.srcdoc)

    def test_old_camera_setting_cannot_enable_mock_ui(self):
        # A leftover variable from the old version must not change the real UI.
        with patch.dict(os.environ, {"CAMERA_MODE": "mock"}), patch(
            "frontend.api_client.check_backend_health", return_value=(True, "OK")
        ):
            app = AppTest.from_file(str(PROJECT_ROOT / "frontend/Home.py")).run(timeout=15)
        self.assertEqual(len(app.exception), 0)
        camera_html = app.get("iframe")[1].proto.srcdoc
        self.assertIn("getUserMedia", camera_html)
        self.assertNotIn("mockScreen", camera_html)
        self.assertNotIn("MOCK CAMERA", camera_html)


class BrowserLogicTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is required for JavaScript unit tests")
    def test_camera_and_clock_javascript(self):
        # Execute the scripts emitted by the actual renderers, not copied code.
        with patch("frontend.webcam_component.render_ui_frame") as frame:
            render_webcam_component()
            webcam_html = frame.call_args.args[0]
        with patch("frontend.kiosk_header.render_ui_frame") as frame:
            render_kiosk_header()
            header_html = frame.call_args.args[0]
        result = subprocess.run(
            [shutil.which("node"), str(PROJECT_ROOT / "tests/webcam_logic.cjs")],
            input=json.dumps({"webcam": webcam_html, "header": header_html}),
            text=True, encoding="utf-8", capture_output=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print("\n" + result.stdout, end="")


if __name__ == "__main__":
    unittest.main()
