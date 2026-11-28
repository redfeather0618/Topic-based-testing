from fastapi.testclient import TestClient
from foi_api.app import create_app
from foi_api.config import Settings

def test_crawler_independent_and_old_annotation_routes_disabled(tmp_path):
    app=create_app(Settings(token='test',data_root=tmp_path,annotation_root=tmp_path/'gold'))
    with TestClient(app) as c:
        assert c.get('/health').status_code==200
        assert c.post('/api/v1/agent/classify',json={'text':'test'}).status_code==404
        assert c.post('/api/v1/rcode/classify',content=b'invalid').status_code==401
        assert c.post('/api/v1/rcode/classify',content=b'invalid',headers={'Authorization':'Bearer test'}).status_code==422
        paths=c.get('/openapi.json').json()['paths']
        assert '/api/v1/crawl-jobs' in paths
        assert '/api/v1/rcode/classify' in paths
        assert not hasattr(app.state,'harness')
    assert not (tmp_path/'gold').exists()
