"""以真實本機HTTP和JavaScript驗證標註API，不連線外部網站。"""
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
from foi_api.app import create_app
from foi_api.config import Settings
from test_annotations import setup

def test_javascript_dashboard_pins_version_and_drills_down(tmp_path):
    if shutil.which("node") is None:
        pytest.skip("需要Node.js執行前端範例")
    setup(tmp_path)
    app=create_app(Settings(token="synthetic-only",data_root=tmp_path/"crawl",annotation_root=tmp_path/"store"))
    listener=socket.socket();listener.bind(("127.0.0.1",0))
    server=uvicorn.Server(uvicorn.Config(app,log_level="error"))
    thread=threading.Thread(target=server.run,kwargs={"sockets":[listener]},daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:break
            time.sleep(.01)
        assert server.started
        url=(Path(__file__).resolve().parents[2]/"examples"/"annotations-client.mjs").as_uri()
        script=f'''
import {{createAnnotationsClient}} from {json.dumps(url)};
const api=createAnnotationsClient(process.env.BASE_URL,"synthetic-only");
const dashboard=await api.dashboard({{cohort:"annotated"}});
const cases=await api.cases(dashboard.filters);
const detail=await api.case(cases.items[0].case_id,dashboard.filters);
console.log(JSON.stringify({{
 same:[dashboard.overview,dashboard.rCodes,dashboard.categories,cases,detail].every(x=>x.dataset_version===dashboard.filters.dataset_version),
 count:cases.total,overview:dashboard.overview.eligible_count,
 codes:dashboard.rCodes.items.map(x=>x.r_code),id:detail.item.case_id
}}));
'''
        result=subprocess.run(["node","--input-type=module","-e",script],
          env={**os.environ,"BASE_URL":f"http://127.0.0.1:{listener.getsockname()[1]}"},
          capture_output=True,text=True,encoding="utf-8",timeout=15)
        assert result.returncode==0,result.stderr
        assert json.loads(result.stdout)=={"same":True,"count":2,"overview":2,
          "codes":["R03","R04","R05","R07","R08"],"id":"115-1-C1"}
    finally:
        server.should_exit=True;thread.join(5);listener.close()
        assert not thread.is_alive()
