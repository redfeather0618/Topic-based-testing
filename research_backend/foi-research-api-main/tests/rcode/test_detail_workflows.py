"""五碼細表隔離測試；不使用真實人工簽名。"""
import hashlib,json
from pathlib import Path
import pytest
from foi_details.source import RuleSource
from foi_details.pipeline import build, validate_proposal
from foi_details.store import DetailStore
from foi_rcode.core import VERSION
from foi_rcode.sections import VERSION as SV
from foi_api.annotations_import import FIELDS

@pytest.fixture
def sample(tmp_path):
    text='申請人於114年12月31日申訴，於115年1月3日提出評議。縱認已有申訴，仍未逾三十日處理期限。'
    doc='doc-'+'a'*64
    result={'document_id':doc,'pdf_sha256':'a'*64,'version':VERSION,'status':'classified','r_codes':['R04'],'uncertain_codes':[],'review_reasons':[],'case_numbers':['115-82'],'human_review_status':'not_performed','effective_case_mapping':False}
    sections={'document_id':doc,'pdf_sha256':'a'*64,'version':SV,'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]}
    rules={c:{'title':'規則_'+c,'rows':[[c+'-F01','欄位','規則','依本案原文，不得推測']]} for c in FIELDS}
    source=RuleSource('b'*64,{'source':{'captured_at':'2026-11-17T00:00:00Z'}},rules,[],{})
    return tmp_path,result,sections,source

def proposal(code='R04'):
    fields={k:None for k in FIELDS[code]}
    if code=='R04':fields.update({'申訴日期':'2025-12-31','評議日期':'2026-01-03'})
    return {'fields':fields,'evidence':[{'snippet_id':'p1-0','fields':[k for k,v in fields.items() if v is not None]}],'missing':[]}

def test_multicode_independent_and_no_fake_case(sample):
    root,r,s,source=sample;r['r_codes']=['R03','R04'];calls=[]
    def provider(code,*args):calls.append(code);return proposal(code)
    out=build(r,s,source,provider)
    assert calls==['R03','R04']
    assert {x['r_code'] for x in out['items']}=={'R03','R04'}
    assert all(x['case_id'] is None and x['human_review_status']=='not_performed' for x in out['items'])
    assert all('CASE_SCOPE_UNCONFIRMED' in x['qc_flags'] for x in out['items'])

def test_completed_human_never_calls_model(sample):
    root,r,s,source=sample
    source.cases=[{'case_id':'115-82-C1','annotation_document_id':'115-82','case_result':'不受理','annotation_status':'已完成','review_status':'已完成','supported_r_labels':{'R04':'YES'},'details':{'R04':{'fields':{'申訴日期':'2025/12/31','評議日期':'2026/01/03','相隔日數':'3'},'evidence':'已存在人工原文','annotation_status':'已完成','review_status':'已完成'}}}]
    def forbidden(*args):raise AssertionError('不可重做人工')
    out=build(r,s,source,forbidden);item=out['items'][0]
    assert item['result_source']=='human_existing' and item['status']=='preserved'
    assert item['fields']['相隔日數']=='3' and item['existing_review_status']=='已完成'
    assert item['formal_case_mapping'] is False

def test_dates_qc_and_no_invented_date(sample):
    root,r,s,source=sample
    out=build(r,s,source,lambda *args:proposal());item=out['items'][0]
    assert item['fields']['相隔日數']==3
    bad=proposal();bad['fields']['評議日期']='2026-02-03'
    invalid=build(r,s,source,lambda *args:bad)['items'][0]
    assert 'DATE_NOT_IN_EVIDENCE:評議日期' in invalid['qc_flags']

def test_missing_rule_source_does_not_guess(sample):
    root,r,s,_=sample
    out=build(r,s,None,lambda *args:(_ for _ in ()).throw(AssertionError()))
    assert 'RULE_SOURCE_UNAVAILABLE' in out['items'][0]['qc_flags']

def test_r05_missing_receipt_not_replaced(sample):
    root,r,s,source=sample;r['r_codes']=['R05']
    p=proposal('R05');p['fields']['60日期限起算類型']='收受申訴處理結果'
    out=build(r,s,source,lambda *args:p)['items'][0]
    assert out['fields']['申請人收受處理結果日期'] is None and out['fields']['可確認相隔日數'] is None

def test_quote_wrong_snippet_rejected(sample):
    root,r,s,source=sample;p=proposal();p['evidence'][0]['snippet_id']='invented'
    out=build(r,s,source,lambda *args:p)['items'][0]
    assert 'INVALID_EVIDENCE_REFERENCE' in out['qc_flags']

def test_queue_idempotent_versioned_and_no_formal_writes(sample):
    root,r,s,source=sample
    rp=root/'api/rcode'/VERSION/(r['document_id']+'.json');rp.parent.mkdir(parents=True);rp.write_text(json.dumps(r),encoding='utf8')
    sp=root/'api/sections'/SV/rp.name;sp.parent.mkdir(parents=True);sp.write_text(json.dumps(s),encoding='utf8')
    store=DetailStore(root);a=store.enqueue(r,source_fingerprint='source-a');b=store.enqueue(r,source_fingerprint='source-a')
    assert a['job_id']==b['job_id']
    c=store.enqueue(r,source_fingerprint='source-b');assert c['job_id']!=a['job_id']
    assert not (root/'api/reviews').exists()

def saved(sample):
    root,r,s,source=sample
    p=root/'api/rcode'/VERSION/(r['document_id']+'.json');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(r),encoding='utf8')
    q=root/'api/sections'/SV/p.name;q.parent.mkdir(parents=True,exist_ok=True);q.write_text(json.dumps(s),encoding='utf8')
    return p,q

def test_api_job_csv_and_original_json_unchanged(sample,monkeypatch):
    import csv,io
    from fastapi.testclient import TestClient
    from foi_api.app import create_app
    from foi_api.config import Settings
    from foi_details.worker import run_one
    root,r,s,source=sample;p,q=saved(sample);before=p.read_bytes()
    monkeypatch.setattr('foi_details.worker.load_source',lambda:source)
    c=TestClient(create_app(Settings(token='detail-test',data_root=root,annotation_root=root/'gold')));h={'Authorization':'Bearer detail-test'}
    response=c.post('/api/v1/details/jobs',json={'document_id':r['document_id']},headers=h)
    assert response.status_code==202,response.text
    job=response.json();assert job['status']=='queued'
    done=run_one(root,provider=lambda *args:proposal(),source_loader=lambda:source)
    assert done['status']=='needs_review'
    fetched=c.get('/api/v1/details/jobs/'+job['job_id'],headers=h)
    assert fetched.status_code==200 and fetched.json()['result']['items'][0]['fields']['相隔日數']==3
    export=c.get('/api/v1/details/jobs/'+job['job_id']+'/exports/R04.csv',headers=h)
    assert export.status_code==200
    rows=list(csv.DictReader(io.StringIO(export.content.decode('utf-8-sig'))))
    assert rows[0]['案件編號']=='' and rows[0]['檢核狀態']=='未完成' and rows[0]['檢核者']==''
    assert rows[0]['相隔日數']=='3' and p.read_bytes()==before
    assert not (root/'gold').exists() and not (root/'api/reviews').exists()

def test_classification_enqueues_without_calling_model(sample,monkeypatch,synthetic_rule_snapshot):
    import hashlib
    from foi_rcode.integration import classify_and_store
    root,r,s,source=sample;raw=b'isolated source bytes';doc='doc-'+hashlib.sha256(raw).hexdigest()
    r.update(document_id=doc,pdf_sha256=doc[4:]);s.update(document_id=doc,pdf_sha256=doc[4:])
    monkeypatch.setattr('foi_rcode.integration.classify_pdf',lambda raw:r)
    def section_store(root,raw):
        p=root/'api/sections'/SV/(doc+'.json');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(s),encoding='utf8')
    monkeypatch.setattr('foi_rcode.sections.store_sections',section_store)
    monkeypatch.setattr('foi_details.worker.load_source',lambda:source)
    value,_=classify_and_store(root,raw,export_snapshot=False)
    assert DetailStore(root).latest(doc)['status']=='queued'
    assert 'details' not in value

@pytest.mark.parametrize('code',['R03','R04','R05','R07','R08'])
def test_each_code_requires_only_declared_fields(sample,code):
    root,r,s,source=sample;r['r_codes']=[code]
    p=proposal(code)
    if code=='R03':p['fields']['先行申訴缺失類型']='自行新增第四類'
    if code=='R05':p['fields']['60日期限起算類型']='自訂起算'
    if code=='R07':p['fields']['前案終結情形']='明示拒絕';p['fields']['同一事件判斷基礎']='當事人／相對人相同；核心事實／交易事件相同'
    if code=='R08':p['fields']['既有程序類型']='同意書'
    out=build(r,s,source,lambda *args:p)['items'][0]
    if code!='R04':assert any('INVALID_ENUM' in f for f in out['qc_flags'])
    assert set(out['fields'])==set(FIELDS[code])

def test_r08_keeps_existing_content_without_inventing_review(sample):
    root,r,s,source=sample;r['r_codes']=['R08']
    source.cases=[{'case_id':'115-82-C1','annotation_document_id':'115-82','annotation_status':'已完成','review_status':'已完成','supported_r_labels':{'R08':'YES'},'details':{'R08':{'fields':{'既有程序類型':'和解成立','既有程序處理內容':'既有人工摘要'},'evidence':'既有原文','annotation_status':'unknown','review_status':'unknown'}}}]
    item=build(r,s,source,lambda *args:(_ for _ in ()).throw(AssertionError()))['items'][0]
    assert item['fields']['既有程序處理內容']=='既有人工摘要' and item['existing_review_status']=='unknown'
    assert item['human_review_status']=='not_performed'

def test_r07_allowed_unknown_difference_not_new_pending(sample):
    root,r,s,source=sample;r['r_codes']=['R07']
    source.cases=[{'case_id':'115-82-C1','annotation_document_id':'115-82','annotation_status':'已完成','review_status':'已完成','supported_r_labels':{'R07':'YES'},'details':{'R07':{'fields':{'前案終結情形':'未表示接受而不成立','本案新增／差異事項':'無法判斷'},'evidence':'既有原文','annotation_status':'已完成','review_status':'已完成'}}}]
    item=build(r,s,source,lambda *args:(_ for _ in ()).throw(AssertionError()))['items'][0]
    assert item['status']=='preserved' and item['source_review_completed'] is True

def test_model_failure_is_pending_not_faked(sample):
    root,r,s,source=sample
    out=build(r,s,source,lambda *args:(_ for _ in ()).throw(TimeoutError()))
    assert 'MODEL_UNAVAILABLE_OR_INVALID' in out['items'][0]['qc_flags']
    assert out['items'][0]['fields']['申訴日期'] is None

def test_changed_source_job_does_not_use_wrong_version(sample):
    from foi_details.worker import run_one
    root,r,s,source=sample;p,q=saved(sample);store=DetailStore(root)
    job=store.enqueue(r,source_fingerprint=source.fingerprint);p.write_bytes(p.read_bytes()+b' ')
    result=run_one(root,provider=lambda *args:proposal(),source_loader=lambda:source)
    assert result['status']=='failed' and result['error']=='CLASSIFICATION_SOURCE_CHANGED'
    assert store.get(job['job_id'])['result'] is None

def test_source_loader_hash_and_real_fixed_layout(tmp_path):
    from foi_details.source import load_source
    p=tmp_path/'snapshot.json';p.write_text('{}',encoding='utf8');p.with_suffix('.sha256').write_text('0'*64)
    with pytest.raises(ValueError):load_source(p)

def test_no_rule_source_worker_completes_pending(sample):
    from foi_details.worker import run_one
    root,r,s,_=sample;saved(sample);store=DetailStore(root);job=store.enqueue(r)
    out=run_one(root,provider=lambda *args:(_ for _ in ()).throw(AssertionError()),source_loader=lambda:None)
    assert out['status']=='needs_review' and 'RULE_SOURCE_UNAVAILABLE' in out['result']['items'][0]['qc_flags']

def test_r04_negative_and_thirty_day_review(sample):
    root,r,s,source=sample
    p=proposal();p['fields']['評議日期']='2025-12-30'
    out=build(r,s,source,lambda *args:p)['items'][0]
    assert 'DATE_ORDER_CONFLICT' in out['qc_flags']
    p['fields']['評議日期']='2026-01-30'
    out=build(r,s,source,lambda *args:p)['items'][0]
    assert 'R04_DAY_BOUNDARY_REVIEW' in out['qc_flags']

def test_read_does_not_create_store(sample):
    from foi_api.models import ApiError
    root,*_=sample
    with pytest.raises(ApiError):DetailStore(root).get('missing')
    assert not (root/'api/details').exists()

def test_failed_job_explicit_retry_creates_new_history(sample):
    root,r,s,source=sample;saved(sample);store=DetailStore(root)
    a=store.enqueue(r);store.claim();store.finish(a['job_id'],error='TEMPORARY_ERROR')
    b=store.enqueue(r,retry_of=a['job_id'])
    assert a['job_id']!=b['job_id'] and store.get(a['job_id'])['status']=='failed'
    assert store.enqueue(r,retry_of=a['job_id'])['job_id']==b['job_id']
    assert store.claim()['job_id']==b['job_id']

def test_human_reference_is_not_pdf_version_confirmation(sample):
    root,r,s,source=sample
    source.cases=[{'case_id':'115-82-C1','annotation_document_id':'115-82','annotation_status':'已完成','review_status':'已完成','supported_r_labels':{'R04':'YES'},'details':{'R04':{'fields':{'申訴日期':'2025/12/31','評議日期':'2026/01/03','相隔日數':'3'},'evidence':'已有人工原文','annotation_status':'已完成','review_status':'已完成'}}}]
    item=build(r,s,source,lambda *args:(_ for _ in ()).throw(AssertionError()))['items'][0]
    assert item['source_review_completed'] is True
    assert item['pdf_binding_status']=='unverified_reference' and item['case_link_status']=='unconfirmed'
    assert 'HUMAN_REFERENCE_NOT_BOUND_TO_PDF_VERSION' in item['qc_flags']
    assert item['fields']['相隔日數']=='3' and item['existing_review_status']=='已完成'

def test_unsupported_summary_not_marked_supported(sample):
    root,r,s,source=sample;r['r_codes']=['R08'];p=proposal('R08')
    p['fields'].update({'既有程序類型':'和解成立','既有程序處理內容':'法院和解並給付1000000元'})
    p['evidence']=[{'snippet_id':'p1-0','fields':['既有程序類型','既有程序處理內容']}]
    item=build(r,s,source,lambda *args:p)['items'][0]
    assert 'UNSUPPORTED_SUMMARY_NUMBER' in item['qc_flags']
    assert 'PROCEDURE_EVIDENCE_REVIEW' in item['qc_flags']
    assert item['validation_status']!='candidate_checked'

def test_malformed_codes_api_returns_controlled_error(sample):
    from fastapi.testclient import TestClient
    from foi_api.app import create_app
    from foi_api.config import Settings
    root,r,s,source=sample;r['r_codes']=None;saved(sample)
    c=TestClient(create_app(Settings(token='x',data_root=root)),raise_server_exceptions=False)
    resp=c.post('/api/v1/details/jobs',headers={'Authorization':'Bearer x'},json={'document_id':r['document_id']})
    assert resp.status_code in (422,503),resp.text

def test_old_worker_lease_cannot_overwrite_reclaimed_job(sample):
    import time
    from foi_api.models import ApiError
    root,r,s,source=sample;saved(sample);store=DetailStore(root);job=store.enqueue(r);claimed=store.claim()
    with store.db(True) as db:db.execute('UPDATE jobs SET started=? WHERE id=?',(time.time()-7300,job['job_id']))
    current=store.claim();assert current['started_at']!=claimed['started_at']
    with pytest.raises(ApiError):store.finish(job['job_id'],error='OLD_WORKER',expected_started=claimed['started_at'])
    assert store.get(job['job_id'])['status']=='running'

def test_r05_legal_blank_dates_are_not_model_errors(sample):
    root,r,s,source=sample;r['r_codes']=['R05'];p=proposal('R05')
    p['fields']['60日期限起算類型']='收受申訴處理結果'
    p['evidence']=[{'snippet_id':'p1-0','fields':['60日期限起算類型']}]
    p['missing']=['金融服務業收受申訴日期','申請人收受處理結果日期','可確認相隔日數']
    item=build(r,s,source,lambda *args:p)['items'][0]
    assert not any(f.startswith('MODEL_UNRESOLVED:') for f in item['qc_flags'])
    assert item['fields']['可確認相隔日數'] is None

def test_provider_receives_upstream_entry_context(monkeypatch,sample):
    from foi_details.provider import OllamaProvider
    root,r,s,source=sample;sent=[]
    class Reply:
        def __init__(self,data):self.data=data
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,*args):return json.dumps(self.data).encode()
    def fake(request,timeout):
        if isinstance(request,str):return Reply({'models':[]})
        sent.append(json.loads(request.data))
        return Reply({'done':True,'message':{'content':json.dumps(proposal())}})
    monkeypatch.setattr('foi_details.provider.urlopen',fake)
    from foi_details.pipeline import snippets
    OllamaProvider()('R04',snippets(s),source.rules['R04'])
    payload=json.loads(sent[0]['messages'][1]['content'])
    assert payload['entry_context']['document_decision']=='YES'
    assert payload['entry_context']['case_scope']=='single_inadmissible_document'
    assert payload['entry_context']['formal_mapping'] is False

def test_uncertain_code_not_presented_to_model_as_yes(sample):
    root,r,s,source=sample;r['r_codes']=[];r['uncertain_codes']=['R04'];r['status']='needs_review';calls=[]
    item=build(r,s,source,lambda *args:(calls.append(args) or proposal()))['items'][0]
    assert not calls and item['fields']['申訴日期'] is None


def test_workflow_upgrade_does_not_reuse_old_candidate(sample,monkeypatch):
    from foi_details.store import DetailStore
    root,r,_,_=sample
    saved(sample)
    monkeypatch.setattr('foi_details.store.VERSION','detail-workflows-v2')
    store=DetailStore(root);old=store.enqueue(r)
    monkeypatch.setattr('foi_details.store.VERSION','detail-workflows-v3')
    new=store.enqueue(r)
    assert old['job_id']!=new['job_id']
    assert store.get(old['job_id'])['source']['workflow_version']=='detail-workflows-v2'
    assert store.enqueue(r)['job_id']==new['job_id']
