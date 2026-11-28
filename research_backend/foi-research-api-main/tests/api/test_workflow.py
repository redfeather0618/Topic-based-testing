"""以真實loopback HTTP驗證前端範例；爬取來源為合成資料。"""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import threading
import time
import pytest
import uvicorn
from fastapi.testclient import TestClient
from foi_api.app import create_app
from foi_api.config import Settings
from test_catalog import record, write
from test_jobs import completed


@pytest.mark.parametrize("complete", [True, False])
def test_frontend_client_over_real_http(tmp_path, complete):
    if shutil.which("node") is None:
        pytest.skip("此環境未安裝Node.js")
    def runner(request, root, callback):
        callback({"stage": "querying", "records_discovered": 2})
        metadata = root / "metadata"
        metadata.mkdir(exist_ok=True)
        write(metadata / "synthetic.json", [record("1"), record("2")])
        return completed(complete)
    app = create_app(Settings(data_root=tmp_path, token="only-test-token"), runner=runner)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(.01)
        assert server.started
        module_url = (Path(__file__).resolve().parents[2] / "examples" / "crawler-client.mjs").as_uri()
        script = f'''
import {{createCrawlerClient}} from {json.dumps(module_url)};
const client = createCrawlerClient(process.env.BASE_URL, process.env.TEST_TOKEN);
const job = await client.createJob({{roc_year: 115}}, "workflow-key");
const done = await client.waitForJob(job.job_id, {{intervalMs: 10, timeoutMs: 5000}});
const same = await client.createJob({{roc_year: 115}}, "workflow-key");
const docs = await client.listDocuments({{roc_year: 115, page_size: 1}});
const detail = await client.getDocument(docs.items[0].id);
let denied;
try {{await createCrawlerClient(process.env.BASE_URL, "wrong").listDocuments();}}
catch (error) {{denied=error.status;}}
console.log(JSON.stringify({{status: done.status, same: same.job_id===job.job_id,
    total: docs.total, length: docs.items.length, id: detail.id, denied}}));
'''
        env = {**os.environ, "BASE_URL": f"http://127.0.0.1:{port}", "TEST_TOKEN": "only-test-token"}
        result = subprocess.run(["node", "--input-type=module", "-e", script], env=env,
                                capture_output=True, text=True, encoding="utf-8", timeout=15)
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == {"status": "succeeded" if complete else "partial", "same": True,
                                            "total": 2, "length": 1, "id": "1", "denied": 401}
    finally:
        server.should_exit = True
        thread.join(5)
        listener.close()
        assert not thread.is_alive()


def test_failed_task_through_http(tmp_path):
    def runner(*args):
        raise OSError("private path")
    with TestClient(create_app(Settings(data_root=tmp_path, token="test"), runner=runner)) as client:
        headers = {"Authorization": "Bearer test"}
        job = client.post("/api/v1/crawl-jobs", headers=headers, json={"roc_year": 115}).json()
        for _ in range(200):
            response = client.get(job["status_url"], headers=headers)
            if response.json()["status"] == "failed":
                break
            time.sleep(.01)
        assert response.json()["status"] == "failed"
        assert "private" not in response.text

