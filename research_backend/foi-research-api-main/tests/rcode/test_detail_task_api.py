"""隔離API驗證：排程、任務查詢、局部重試及CSV；測試替身不是模型驗收。"""
import csv,io,json
from fastapi.testclient import TestClient
from foi_api.app import create_app
from foi_api.config import Settings
from foi_details.source import RuleSource
from foi_details.task_provider import TaskOllamaProvider
from foi_details.worker import run_one
from foi_rcode.core import VERSION
from foi_rcode.sections import VERSION as SECTION_VERSION

def test_default_worker_tasks_retry_and_csv_are_consistent(tmp_path,monkeypatch):
    doc='doc-'+'a'*64;text='申請人於民國（下同）112年1月2日向相對人提出申訴，於112年1月5日提出評議，仍未逾三十日處理中。'
    result={'document_id':doc,'pdf_sha256':doc[4:],'version':VERSION,'status':'classified','r_codes':['R04'],'uncertain_codes':[],'review_reasons':[],'case_numbers':['112-1'],'human_review_status':'not_performed','effective_case_mapping':False}
    sections={'document_id':doc,'pdf_sha256':doc[4:],'version':SECTION_VERSION,'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]}
    rp=tmp_path/'api/rcode'/VERSION/(doc+'.json');sp=tmp_path/'api/sections'/SECTION_VERSION/(doc+'.json')
    for p,v in ((rp,result),(sp,sections)):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v),encoding='utf8')
    protected=(rp.read_bytes(),sp.read_bytes());source=RuleSource('b'*64,{}, {'R04':{'title':'規則','rows':[]}},[],{})
    monkeypatch.setattr('foi_details.worker.load_source',lambda:source)
    calls=[];correct=False
    def exchange(body):
        task=json.loads(body['messages'][1]['content'])['task'];role=task['date_roles'][0];calls.append(role)
        if role=='complaint' and not correct:answer={'date_events':[{'event_type':role,'raw_date':'捏造日期','snippet_id':'p1-0'}]}
        else:
            value={'complaint':'112年1月2日','evaluation_submitted':'112年1月5日'}.get(role)
            answer={'date_events':[{'event_type':role,'raw_date':value,'snippet_id':'p1-0'}] if value else []}
        return {'message':{'content':json.dumps(answer,ensure_ascii=False)}}
    monkeypatch.setattr('foi_details.worker.TaskOllamaProvider',lambda:TaskOllamaProvider(transport=exchange))
    client=TestClient(create_app(Settings(token='task-test',data_root=tmp_path,annotation_root=tmp_path/'gold')));headers={'Authorization':'Bearer task-test'}
    first=client.post('/api/v1/details/jobs',json={'document_id':doc},headers=headers);assert first.status_code==202
    jid=first.json()['job_id'];run_one(tmp_path,source_loader=lambda:source)
    old=client.get('/api/v1/details/jobs/'+jid,headers=headers).json();item=old['result']['items'][0]
    from foi_details.tasks import VERSION as TASK_VERSION
    assert any(t['status']=='needs_review' for t in item['tasks']) and item['task_workflow_version']==TASK_VERSION
    correct=True;calls.clear()
    retry=client.post('/api/v1/details/jobs',json={'document_id':doc,'retry_of':jid},headers=headers);assert retry.status_code==202
    retry_id=retry.json()['job_id'];assert retry_id!=jid;run_one(tmp_path,source_loader=lambda:source)
    fresh=client.get('/api/v1/details/jobs/'+retry_id,headers=headers);assert fresh.status_code==200
    new=fresh.json()['result']['items'][0]
    assert calls==['complaint'] and new['fields']['相隔日數']==3
    assert next(t for t in new['tasks'] if t['task_id']=='date_evaluation_submitted')['status']=='reused'
    download=client.get('/api/v1/details/jobs/'+retry_id+'/exports/R04.csv',headers=headers);assert download.status_code==200
    rows=list(csv.DictReader(io.StringIO(download.content.decode('utf-8-sig'))));assert rows[0]['相隔日數']=='3' and rows[0]['檢核者']=='' and rows[0]['檢核狀態']=='未完成'
    assert client.get('/api/v1/details/jobs/'+jid,headers=headers).json()==old
    assert (rp.read_bytes(),sp.read_bytes())==protected and not (tmp_path/'gold').exists()

def test_shared_pdf_case_aliases_require_matching_classification_bytes(tmp_path):
    import hashlib
    from foi_details.routes import view_with_case_aliases

    digest = 'a' * 64
    doc = 'doc-' + digest
    classification = {'document_id': doc, 'pdf_sha256': digest, 'version': VERSION,
                      'status': 'classified', 'case_numbers': ['999-10', '999-11']}
    path = tmp_path / 'api' / 'rcode' / VERSION / (doc + '.json')
    path.parent.mkdir(parents=True)
    raw = json.dumps(classification).encode()
    path.write_bytes(raw)
    draft = {'case_id': None, 'result_source': 'automatic_draft',
             'fields': {'欄位': '草稿原值'}, 'formal_case_mapping': False}
    human = {'case_id': '999-10-C1', 'result_source': 'human_existing'}
    job = {'document_id': doc,
           'source': {'classification_version': VERSION, 'classification_sha256': hashlib.sha256(raw).hexdigest()},
           'result': {'classification_version': VERSION, 'document_id': doc, 'pdf_sha256': digest,
                      'items': [draft, human]}}
    items = view_with_case_aliases(tmp_path, job)['result']['items']
    assert [item['case_id'] for item in items] == ['999-10-C1', '999-11-C1', '999-10-C1']
    assert all(item['case_id_source'] == 'shared_pdf_header' for item in items[:2])
    assert draft['case_id'] is None and items[-1] == human
    path.write_bytes(raw + b' ')
    assert view_with_case_aliases(tmp_path, job) == job
