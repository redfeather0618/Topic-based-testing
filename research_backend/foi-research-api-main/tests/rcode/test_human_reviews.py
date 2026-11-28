"""人工複核隔離驗收：合成檔案與身分，不簽核正式案件。"""
import csv
import hashlib
import io
import json
import pytest
from fastapi.testclient import TestClient
from foi_api.app import create_app
from foi_api.config import Settings
from foi_rcode.core import VERSION
from foi_rcode.sections import VERSION as SV
from foi_rcode.csv_export import CODES, HEADERS
from foi_storage.documents import register

B='/api/v1/rcode'
READ={'Authorization':'Bearer test'}
WRITE={'Authorization':'Bearer isolated-review-token'}

@pytest.fixture
def env(tmp_path,monkeypatch):
    # 不是 Chris，也不是正式 PDF；不使用既有人工資料。
    monkeypatch.setenv('FOI_REVIEW_PRINCIPALS',json.dumps([{'reviewer_id':'synthetic-reviewer','token':'isolated-review-token','role':'reviewer'}]))
    raw=b'%PDF-1.4\nsynthetic isolated fixture';sha=hashlib.sha256(raw).hexdigest();doc='doc-'+sha
    pdf=tmp_path/'pdfs/test.pdf';pdf.parent.mkdir();pdf.write_bytes(raw);register(tmp_path,pdf)
    value={'version':VERSION,'document_id':doc,'pdf_sha256':sha,'status':'needs_review','r_codes':['R03'],'uncertain_codes':['R07'],'review_reasons':['CONFLICT'],'case_numbers':['115-1'],'page_count':1,'human_review_status':'not_performed','effective_case_mapping':False}
    result=tmp_path/'api/rcode'/VERSION/(doc+'.json');result.parent.mkdir(parents=True);result.write_text(json.dumps(value),encoding='utf8')
    quote='本案依第二十四條第二項第三款及第七款不受理。'
    section={'version':SV,'document_id':doc,'pdf_sha256':sha,'page_count':1,'sections':[{'kind':'header','spans':[{'page':1,'start':0,'end':0,'text':''}]},{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(quote),'text':quote}]}]}
    sec=tmp_path/'api/sections'/SV/(doc+'.json');sec.parent.mkdir(parents=True);sec.write_text(json.dumps(section),encoding='utf8')
    app=create_app(Settings(token='test',data_root=tmp_path,annotation_root=tmp_path/'gold'));c=TestClient(app)
    return c,tmp_path,doc,result,sec,quote,pdf

def post(c,path,body,key='key',etag=None,auth=WRITE):
    h={**auth,'Idempotency-Key':key}
    if etag:h['If-Match']=etag
    return c.post(B+path,json=body,headers=h)

def create(env):
    c,root,doc,*_=env
    r=post(c,'/reviews',{'document_id':doc,'classification_version':VERSION,'base_result_sha256':hashlib.sha256((root/'api/rcode'/VERSION/(doc+'.json')).read_bytes()).hexdigest()})
    assert r.status_code==201,r.text
    return r.json(),r.headers['etag']

def draft(env,review,etag,key='draft'):
    c,root,doc,result,sec,quote,_=env
    body={'base_result_sha256':hashlib.sha256(result.read_bytes()).hexdigest(),'proposed_r_code_decisions':{code:'YES' if code in ['R03','R07'] else 'NO' for code in CODES},'change_reasons':{code:'已核對完整判斷理由，依本案引用款次區分。' for code in CODES if code!='R03'},'evidence':[{'document_id':doc,'pdf_sha256':doc[4:],'section_version':SV,'section_sha256':hashlib.sha256(sec.read_bytes()).hexdigest(),'page':1,'start':0,'end':len(quote),'quote':quote,'r_codes':['R03','R07'],'context_role':'current_basis'}],'scope_notes':'本案整份不受理','review_note':'隔離測試','full_reasons_reviewed':True}
    r=post(c,f'/reviews/{review["review_id"]}/revisions',body,key,etag)
    assert r.status_code==201,r.text
    return r.json(),r.headers['etag'],body

def confirm(c,r,etag):
    response=post(c,f'/reviews/{r["review_id"]}/confirmations',{'revision_id':r['latest_revision_id'],'base_result_sha256':r['baseline']['base_result_sha256'],'full_reasons_reviewed':True,'reason':'已核對原文及適用範圍'},'confirm-'+r['latest_revision_id'],etag)
    assert response.status_code==201,response.text
    return response

def test_auth_no_source_mutation_or_auto_sign(env):
    c,root,doc,result,sec,*_=env;before=result.read_bytes()
    assert c.get(B+'/reviews/queue',headers=READ).status_code==200
    assert not (root/'api/reviews').exists()
    assert post(c,'/reviews',{'document_id':doc,'classification_version':VERSION,'base_result_sha256':hashlib.sha256((root/'api/rcode'/VERSION/(doc+'.json')).read_bytes()).hexdigest()},auth=READ).status_code==403
    r,e=create(env)
    assert r['actor_id']=='synthetic-reviewer' and r['confirmation_status']=='none'
    assert result.read_bytes()==before
    assert c.get(B+'/review-queue',headers=READ).json()['total']==1

def test_confirm_withdraw_history_csv_consistency(env):
    c,root,doc,result,*_=env;before=result.read_bytes();r,e=create(env);r,e,body=draft(env,r,e)
    assert c.get(B+'/reviewed-results',headers=READ).json()['items'][0]['result_source']=='automatic'
    confirmed=confirm(c,r,e);r=confirmed.json();assert r['confirmation_status']=='active'
    listing=c.get(B+'/reviewed-results',headers=READ).json();sid=listing['snapshot_id'];item=listing['items'][0]
    assert item['result_source']=='human' and item['r_codes']==['R03','R07']
    params={'snapshot_id':sid,'result_source':'human'}
    stats=c.get(B+'/reviewed-results/summary',params=params,headers=READ).json();assert stats['total_documents']==1
    csvr=c.get(B+'/reviewed-results/exports/main.csv',params=params,headers=READ);assert csvr.status_code==200,csvr.text
    reader=csv.DictReader(io.StringIO(csvr.content.decode('utf-8-sig')));assert reader.fieldnames==HEADERS
    row=list(reader)[0];assert row[HEADERS[17]]=='R03; R07' and 'synthetic-reviewer' in row[HEADERS[19]]
    withdrawn=post(c,f'/reviews/{r["review_id"]}/withdrawals',{'confirmation_event_id':r['active_confirmation_event_id'],'reason':'隔離撤銷測試'},'withdraw',confirmed.headers['etag']);assert withdrawn.status_code==201,withdrawn.text
    assert c.get(B+'/reviewed-results',headers=READ).json()['items'][0]['result_source']=='automatic'
    assert c.get(B+'/reviewed-results',params={'snapshot_id':sid},headers=READ).json()['items'][0]['result_source']=='human'
    history=c.get(B+f'/reviews/{r["review_id"]}/history',headers=READ).json()
    assert [x['action'] for x in history['events']]==['created','revision_saved','confirmed','withdrawn']
    assert result.read_bytes()==before

def test_concurrency_idempotency_and_forbidden_actor(env):
    c,*_=env;r,e=create(env);r2,e2,body=draft(env,r,e)
    assert post(c,f'/reviews/{r["review_id"]}/revisions',body,'draft',e).status_code==201
    assert post(c,f'/reviews/{r["review_id"]}/revisions',body,'other',e).status_code==412
    assert post(c,f'/reviews/{r["review_id"]}/revisions',{**body,'review_note':'changed'},'draft',e).status_code==409
    assert post(c,f'/reviews/{r["review_id"]}/revisions',{**body,'actor_id':'Chris'},'spoof',e2).status_code==422
    assert post(c,f'/reviews/{r["review_id"]}/revisions',body,'no-etag').status_code==428

def test_quote_and_baseline_guards(env):
    c,root,doc,result,sec,quote,pdf=env;r,e=create(env);r,e,body=draft(env,r,e)
    bad={**body,'evidence':[{**body['evidence'][0],'quote':'不存在原文'}]}
    assert post(c,f'/reviews/{r["review_id"]}/revisions',bad,'bad',e).status_code==422
    result.write_bytes(result.read_bytes()+b' ')
    assert post(c,f'/reviews/{r["review_id"]}/confirmations',{'revision_id':r['latest_revision_id'],'base_result_sha256':r['baseline']['base_result_sha256'],'full_reasons_reviewed':True,'reason':'測試'},'changed',e).status_code==409
    assert c.get(B+'/reviewed-results',headers=READ).json()['items'][0]['baseline_status']=='stale'

def test_active_confirmation_survives_new_draft_and_missing_pdf_withdraw(env):
    c,root,doc,result,sec,quote,pdf=env;r,e=create(env);r,e,body=draft(env,r,e);confirmed=confirm(c,r,e);state=confirmed.json()
    second=post(c,f'/reviews/{r["review_id"]}/revisions',{**body,'review_note':'新的未完成草稿'},'draft2',confirmed.headers['etag'])
    assert second.status_code==201
    item=c.get(B+'/reviewed-results',headers=READ).json()['items'][0]
    assert item['result_source']=='human' and item['revision_in_progress'] and not item['human_pending'] and item['latest_revision_id']!=item['active_revision_id']
    pdf.unlink()
    assert c.get(B+'/reviewed-results',headers=READ).json()['items'][0]['result_source']=='automatic'
    withdrawn=post(c,f'/reviews/{r["review_id"]}/withdrawals',{'confirmation_event_id':state['active_confirmation_event_id'],'reason':'原檔暫不可讀也要停用'},'withdraw-missing',second.headers['etag'])
    assert withdrawn.status_code==201

@pytest.mark.parametrize('change', ['UNCLEAR','NO_YES','NO_SCOPE','NO_CONTEXT','TEMPLATE','PRIOR'])
def test_incomplete_confirmation_rejected(env,change):
    c,*_=env;r,e=create(env);r,e,body=draft(env,r,e)
    if change=='UNCLEAR':body['proposed_r_code_decisions']['R08']='UNCLEAR'
    if change=='NO_YES':body['proposed_r_code_decisions']={code:'NO' for code in CODES}
    if change=='NO_SCOPE':body['scope_notes']=''
    if change=='NO_CONTEXT':body['full_reasons_reviewed']=False
    if change=='TEMPLATE':body['evidence'][0]['context_role']='statute_template'
    if change=='PRIOR':body['evidence'][0]['context_role']='prior_case_reference'
    body['change_reasons']={code:'隔離回歸，修改理由' for code in CODES}
    saved=post(c,f'/reviews/{r["review_id"]}/revisions',body,'incomplete',e)
    assert saved.status_code==201,saved.text
    response=post(c,f'/reviews/{r["review_id"]}/confirmations',{'revision_id':saved.json()['latest_revision_id'],'base_result_sha256':saved.json()['baseline']['base_result_sha256'],'full_reasons_reviewed':True,'reason':'測試'},'confirm-bad',saved.headers['etag'])
    assert response.status_code==422,response.text

@pytest.mark.parametrize('change',['page','start','end','document','section','conditional'])
def test_evidence_anchors_rejected(env,change):
    c,*_=env;r,e=create(env);r,e,body=draft(env,r,e);a=body['evidence'][0]
    if change=='page':a['page']=2
    if change=='start':a['start']=1
    if change=='end':a['end']+=1
    if change=='document':a['document_id']='doc-'+'0'*64
    if change=='section':a['section_sha256']='0'*64
    if change=='conditional':a['context_role']='conditional_current_basis'
    response=post(c,f'/reviews/{r["review_id"]}/revisions',body,'bad-anchor',e)
    assert response.status_code==422,response.text

def test_individual_reader_admin_and_own_withdrawal(env,monkeypatch):
    c,root,*_=env;r,e=create(env);r,e,body=draft(env,r,e);confirmed=confirm(c,r,e);state=confirmed.json()
    monkeypatch.setenv('FOI_REVIEW_PRINCIPALS',json.dumps([{'reviewer_id':'other-reviewer','token':'other-isolated-token','role':'reviewer'},{'reviewer_id':'synthetic-admin','token':'admin-isolated-token','role':'review_admin'}]))
    app=create_app(Settings(token='test',data_root=root,annotation_root=root/'gold'));other=TestClient(app)
    body={'confirmation_event_id':state['active_confirmation_event_id'],'reason':'管理測試'}
    assert post(other,f'/reviews/{r["review_id"]}/withdrawals',body,'other',confirmed.headers['etag'],{'Authorization':'Bearer other-isolated-token'}).status_code==403
    assert post(other,f'/reviews/{r["review_id"]}/withdrawals',body,'admin',confirmed.headers['etag'],{'Authorization':'Bearer admin-isolated-token'}).status_code==201
    assert c.get(B+'/results',headers=WRITE).status_code==200
    assert other.get(B+'/reviews/queue',headers={'Authorization':'Bearer unknown-token'}).status_code==401

def test_stale_active_revision_and_explicit_rebase(env):
    c,root,doc,result,sec,*_=env;r,e=create(env);r,e,body=draft(env,r,e);confirmed=confirm(c,r,e)
    result.write_bytes(result.read_bytes()+b' ')
    item=c.get(B+'/reviewed-results',headers=READ).json()['items'][0]
    assert item['result_source']=='automatic' and item['baseline_status']=='stale'
    assert post(c,f'/reviews/{r["review_id"]}/revisions',body,'stale',confirmed.headers['etag']).status_code==409
    rebased=post(c,f'/reviews/{r["review_id"]}/revisions',{**body,'rebase':True,'base_result_sha256':hashlib.sha256(result.read_bytes()).hexdigest()},'rebase',confirmed.headers['etag'])
    assert rebased.status_code==201,rebased.text
    assert c.get(B+'/reviewed-results',headers=READ).json()['items'][0]['result_source']=='automatic'
    assert confirm(c,rebased.json(),rebased.headers['etag']).status_code==201

def test_same_revision_cannot_confirm_twice_or_reactivate(env):
    c,*_=env;r,e=create(env);r,e,_=draft(env,r,e);confirmed=confirm(c,r,e);s=confirmed.json()
    again=post(c,f'/reviews/{r["review_id"]}/confirmations',{'revision_id':s['latest_revision_id'],'base_result_sha256':s['baseline']['base_result_sha256'],'full_reasons_reviewed':True,'reason':'重複確認'},'again',confirmed.headers['etag'])
    assert again.status_code==409
    withdrawn=post(c,f'/reviews/{r["review_id"]}/withdrawals',{'confirmation_event_id':s['active_confirmation_event_id'],'reason':'撤銷'},'w',confirmed.headers['etag'])
    assert withdrawn.status_code==201
    assert post(c,f'/reviews/{r["review_id"]}/confirmations',{'revision_id':s['latest_revision_id'],'base_result_sha256':s['baseline']['base_result_sha256'],'full_reasons_reviewed':True,'reason':'不可重新啟用'},'reactivate',withdrawn.headers['etag']).status_code==409

def test_ledger_immutability_and_corruption(env):
    import sqlite3
    c,root,*_=env;r,e=create(env);r,e,_=draft(env,r,e)
    path=root/'api/reviews/reviews.sqlite3'
    with sqlite3.connect(path) as db:
        for table in ('baselines','revisions','events'):
            with pytest.raises(sqlite3.IntegrityError):db.execute(f'DELETE FROM {table}')
    path.write_bytes(b'broken database')
    assert c.get(B+'/reviewed-results',headers=READ).status_code==503
    assert c.get(B+f'/reviews/{r["review_id"]}',headers=READ).status_code==503

def test_missing_initialized_store_is_not_empty(env):
    c,root,*_=env;create(env)
    (root/'api/reviews/reviews.sqlite3').unlink()
    assert c.get(B+'/reviewed-results',headers=READ).status_code==503

def test_oversize_body_rejected(env):
    c,root,doc,*_=env
    response=post(c,'/reviews',{'document_id':doc,'classification_version':VERSION,'extra':'x'*1_000_001},'oversize')
    assert response.status_code==413

def test_move_root_preserves_history_and_effective_csv(env,tmp_path):
    import shutil
    c,root,*_=env;r,e=create(env);r,e,_=draft(env,r,e);confirm(c,r,e)
    moved=tmp_path/'moved';shutil.copytree(root,moved,ignore=shutil.ignore_patterns('moved'))
    other=TestClient(create_app(Settings(token='test',data_root=moved,annotation_root=moved/'gold')))
    assert other.get(B+'/reviewed-results',headers=READ).json()['items'][0]['result_source']=='human'
    assert other.get(B+f'/reviews/{r["review_id"]}/history',headers=READ).json()['review_store_id']==r['review_store_id']

def test_review_owner_cannot_be_impersonated_by_other_reviewer(env,monkeypatch):
    c,root,*_=env;r,e=create(env);r,e,body=draft(env,r,e)
    monkeypatch.setenv('FOI_REVIEW_PRINCIPALS',json.dumps([{'reviewer_id':'other','token':'other-person-token','role':'reviewer'}]))
    other=TestClient(create_app(Settings(token='test',data_root=root,annotation_root=root/'gold')))
    headers={'Authorization':'Bearer other-person-token'}
    assert post(other,f'/reviews/{r["review_id"]}/revisions',body,'steal-draft',e,headers).status_code==403
    assert post(other,f'/reviews/{r["review_id"]}/confirmations',{'revision_id':r['latest_revision_id'],'base_result_sha256':r['baseline']['base_result_sha256'],'full_reasons_reviewed':True,'reason':'越權確認'},'steal-confirm',e,headers).status_code==403

def test_create_rejects_unseen_changed_source(env):
    c,root,doc,result,*_=env
    seen=hashlib.sha256(result.read_bytes()).hexdigest();result.write_bytes(result.read_bytes()+b' ')
    r=post(c,'/reviews',{'document_id':doc,'classification_version':VERSION,'base_result_sha256':seen})
    assert r.status_code==409,r.text

def test_source_headers_and_review_token_cannot_classify(env):
    c,root,doc,result,sec,*_=env
    r=c.get(B+'/results/'+doc,headers=WRITE)
    assert r.headers['x-result-sha256']==hashlib.sha256(result.read_bytes()).hexdigest()
    r=c.get(B+'/sections/'+doc,headers=WRITE)
    assert r.headers['x-section-sha256']==hashlib.sha256(sec.read_bytes()).hexdigest()
    assert c.post(B+'/classify',content=b'not PDF',headers=WRITE).status_code==403

def test_new_draft_is_separate_from_first_review_pending(env):
    c,*_=env;r,e=create(env);r,e,body=draft(env,r,e);confirmed=confirm(c,r,e)
    saved=post(c,f'/reviews/{r["review_id"]}/revisions',body,'later-draft',confirmed.headers['etag']);assert saved.status_code==201
    stats=c.get(B+'/reviewed-results/summary',headers=READ).json()
    assert stats['human_pending_count']==0 and stats['revision_in_progress_count']==1
    assert c.get(B+'/reviews/queue',headers=READ).json()['total']==1

def test_effective_view_keeps_original_nested_codes(env):
    c,*_=env;r,e=create(env);r,e,_=draft(env,r,e);confirm(c,r,e)
    item=c.get(B+'/reviewed-results',headers=READ).json()['items'][0]
    assert item['automatic_result']['r_codes']==['R03']
    assert item['effective_result']['r_codes']==['R03','R07']
    assert c.get(B+'/reviewed-results/summary',params={'page':1},headers=READ).status_code==422
    assert c.get(B+'/reviewed-results/exports/main.csv',params={'page_size':1},headers=READ).status_code==422

def test_rejected_first_write_does_not_leave_broken_store(env):
    c,root,doc,result,*_=env
    r=post(c,'/reviews',{'document_id':doc,'classification_version':VERSION,'base_result_sha256':'0'*64},'wrong-first')
    assert r.status_code==409
    assert c.get(B+'/reviewed-results',headers=READ).status_code==200
    assert c.get(B+'/reviews/queue',headers=READ).json()['total']==1
    create(env)

def test_unknown_existing_database_not_reinitialized(env):
    import sqlite3
    c,root,doc,result,*_=env
    p=root/'api/reviews/reviews.sqlite3';p.parent.mkdir(parents=True)
    with sqlite3.connect(p) as db:db.execute('CREATE TABLE wrong(x)')
    assert post(c,'/reviews',{'document_id':doc,'classification_version':VERSION,'base_result_sha256':hashlib.sha256(result.read_bytes()).hexdigest()}).status_code==503

def test_stale_confirmation_is_not_reported_as_active_mapping(env):
    c,root,doc,result,*_=env;r,e=create(env);r,e,_=draft(env,r,e);confirmed=confirm(c,r,e)
    result.write_bytes(result.read_bytes()+b' ')
    state=c.get(B+f'/reviews/{r["review_id"]}',headers=READ).json()
    assert state['active_revision_id'] is None
    assert state['confirmation_revision_id']==confirmed.json()['latest_revision_id']
