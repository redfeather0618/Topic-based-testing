from __future__ import annotations

import shutil
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = PROJECT_ROOT / "open-portal.ps1"
POWERSHELL = shutil.which("powershell.exe") or shutil.which("powershell")


class HealthHandler(BaseHTTPRequestHandler):
    status_code = 200

    def do_GET(self):
        self.send_response(self.status_code if self.path == "/health" else 404)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *_args):
        pass


@unittest.skipUnless(POWERSHELL, "PowerShell is required for launcher tests")
class PortalLauncherTests(unittest.TestCase):
    def run_launcher_against(self, status_code: int) -> subprocess.CompletedProcess[str]:
        handler = type(f"HealthHandler{status_code}", (HealthHandler,), {"status_code": status_code})
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            return subprocess.run(
                [
                    POWERSHELL,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(LAUNCHER),
                    "-Portal",
                    "citizen",
                    "-Port",
                    str(port),
                    "-SkipBrowser",
                ],
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_reuses_a_healthy_integrated_server_without_launching_another(self):
        result = self.run_launcher_against(200)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("already running", result.stdout.lower())

    def test_refuses_to_start_over_another_service_using_the_port(self):
        result = self.run_launcher_against(404)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("occupied", (result.stdout + result.stderr).lower())


if __name__ == "__main__":
    unittest.main()
