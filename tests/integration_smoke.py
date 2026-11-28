"""Run a local HTTP smoke test without touching the project's crawl data."""
from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TOKEN = "integration-smoke-token"


def choose_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def request(base_url: str, path: str, *, method: str = "GET", body: bytes | None = None, token: str | None = None):
    headers = {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    encoded_path = urllib.parse.quote(path, safe="/?=&%+")
    req = urllib.request.Request(base_url + encoded_path, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as response:
        return response.code, response.read(), response.headers


def run_checks() -> None:
    with TemporaryDirectory(prefix="foi-integration-", dir=PROJECT_ROOT / ".venv") as data_root:
        env = os.environ.copy()
        env["FOI_API_TOKEN"] = TOKEN
        env["FOI_DATA_ROOT"] = data_root
        env["FOI_ALLOWED_ORIGINS"] = "http://127.0.0.1:8765,http://localhost:8765"
        port = choose_port()
        base_url = f"http://127.0.0.1:{port}"
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "integrated_app:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=PROJECT_ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        checks = []
        try:
            for _ in range(60):
                if process.poll() is not None:
                    raise RuntimeError("整合服務在健康檢查前已結束。")
                try:
                    status, _, _ = request(base_url, "/health")
                    if status == 200:
                        break
                except (OSError, TimeoutError):
                    time.sleep(0.25)
            else:
                raise RuntimeError("整合服務未能在 15 秒內啟動。")

            status, body, _ = request(base_url, "/")
            assert status == 200 and "智慧檢測" in body.decode("utf-8")
            checks.append("民眾版首頁")

            status, body, _ = request(base_url, "/professional/")
            assert status == 200 and "portal-api-results" in body.decode("utf-8")
            checks.append("專業版入口")

            csv_names = (
                "analysis_main.csv",
                "llm_cases.csv",
                "llm_rejections.csv",
                "llm_surgeries.csv",
                "llm_syllogisms.csv",
            )
            for csv_name in csv_names:
                status, body, _ = request(base_url, f"/professional/{csv_name}")
                assert status == 200 and body.count(b"\n") > 1, f"專業版 CSV 無法載入：{csv_name}，HTTP {status}"
                if csv_name == "analysis_main.csv":
                    assert b"document_id" in body[:300]
            checks.append("專業版五份 CSV")

            status, body, _ = request(base_url, "/statistics/五檔案統計分析_20261128.xlsx")
            assert status == 200 and body.startswith(b"PK")
            with zipfile.ZipFile(io.BytesIO(body)) as workbook:
                assert workbook.testzip() is None
                chart_files = [name for name in workbook.namelist() if name.startswith("xl/charts/chart") and name.endswith(".xml")]
                assert len(chart_files) == 7, f"統計活頁簿圖表數量不符：{len(chart_files)}"
            checks.append("統計活頁簿下載與七張圖表")

            status, _, _ = request(base_url, "/api/v1/rcode/results")
            assert status == 401
            checks.append("研究 API 權杖驗證")

            status, body, _ = request(base_url, "/api/v1/rcode/results", token=TOKEN)
            assert status == 200
            result_page = json.loads(body)
            assert result_page["total"] == 0 and result_page["count_unit"] == "pdf_version"
            checks.append("R 碼分類列表")

            query = urllib.parse.urlencode({"snapshot_id": result_page["snapshot_id"]})
            status, body, _ = request(base_url, f"/api/v1/rcode/summary?{query}", token=TOKEN)
            assert status == 200 and json.loads(body)["total_documents"] == 0
            checks.append("同快照 API 統計")

            screening_body = json.dumps({"application_date": "2026-11-28"}).encode("utf-8")
            status, body, _ = request(base_url, "/api/v1/screening", method="POST", body=screening_body)
            screening = json.loads(body)
            expected_scope = ["R03", "R04", "R05", "R07", "R08"]
            assert status == 200 and screening.get("scope") == expected_scope and len(screening.get("results", [])) == 5, f"五碼 API 回應異常：HTTP {status}，{body[:500]!r}"
            checks.append("民眾版五碼檢核")

            status, _, _ = request(base_url, "/docs")
            assert status == 200
            checks.append("合併 API 文件")
            print("整合 Smoke Test 通過：" + "、".join(checks))
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    run_checks()
