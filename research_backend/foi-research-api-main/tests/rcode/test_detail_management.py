"""細表管理整合，合成資料不代表真實案件人工批准。"""
import pytest

def test_registry_readonly_empty_does_not_create_store(tmp_path):
 from foi_details.registry import DetailRegistry
 assert DetailRegistry(tmp_path).items()==[]
 assert not list(tmp_path.iterdir())

def test_management_empty_http_readonly(tmp_path):
 from foi_details.management_query import DetailQuery
 from foi_details.review_store import DetailReviewStore
 from foi_details.review_models import Filters
 service=DetailQuery(tmp_path,DetailReviewStore(tmp_path))
 page=service.page(Filters())
 assert page['total']==0 and page['count_unit']=='detail_item'
 assert not list(tmp_path.iterdir())


def test_import_rejects_missing_bundle_without_writing(tmp_path):
 from foi_details.import_drafts import import_bundle
 from foi_api.models import ApiError
 root=tmp_path/'data'
 with pytest.raises(ApiError):import_bundle(root,tmp_path/'missing',apply=True)
 assert not root.exists()


@pytest.fixture
def env(tmp_path,monkeypatch):
 import io,json,time,uuid,hashlib
 from pypdf import PdfWriter,PdfReader
 from pypdf.generic import NameObject,DictionaryObject,DecodedStreamObject
 from fastapi.testclient import TestClient
 from foi_api.app import create_app
 from foi_api.config import Settings
 from foi_storage.documents import register
 from foi_details.store import DetailStore
 from foi_rcode.core import VERSION
 writer=PdfWriter();page=writer.add_blank_page(612,792)
 font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
 page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
 stream=DecodedStreamObject();stream.set_data(b'BT /F1 12 Tf 30 700 Td (SYNTHETIC TEST. No prior complaint before this application.) Tj ET');page[NameObject('/Contents')]=writer._add_object(stream)
 buff=io.BytesIO();writer.write(buff);raw=buff.getvalue();doc='doc-'+hashlib.sha256(raw).hexdigest();text=PdfReader(io.BytesIO(raw)).pages[0].extract_text()
 root=tmp_path/'data';pdf=root/'pdfs/test.pdf';pdf.parent.mkdir(parents=True);pdf.write_bytes(raw);register(root,pdf)
 classification={'version':VERSION,'document_id':doc,'pdf_sha256':doc[4:],'status':'classified','r_codes':['R03'],'uncertain_codes':[],'review_reasons':[],'case_numbers':['999-1'],'human_review_status':'not_performed','effective_case_mapping':False}
 sections={'version':'sections-v2','document_id':doc,'pdf_sha256':doc[4:],'status':'segmented','sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]}
 rp=root/'api/rcode'/VERSION/(doc+'.json');rp.parent.mkdir(parents=True);rp.write_text(json.dumps(classification),encoding='utf8');sp=root/'api/sections/sections-v2'/(doc+'.json');sp.parent.mkdir(parents=True);sp.write_text(json.dumps(sections),encoding='utf8')
 source={'classification_version':VERSION,'classification_sha256':hashlib.sha256(rp.read_bytes()).hexdigest(),'section_sha256':hashlib.sha256(sp.read_bytes()).hexdigest(),'rule_source_version':'1'*64,'workflow_version':'synthetic-v1'}
 item={'r_code':'R03','case_id':None,'case_link_status':'unconfirmed','formal_case_mapping':False,'result_source':'automatic_draft','status':'needs_review','fields':{'先行申訴缺失類型':'無本案先行申訴紀錄'},'evidence':[{'page':1,'start':0,'end':len(text),'quote':text,'fields':['先行申訴缺失類型']}],'human_review_status':'not_performed','qc_flags':['CASE_SCOPE_UNCONFIRMED'],'attempts':[]}
 result={'workflow_version':'synthetic-v1','document_id':doc,'pdf_sha256':doc[4:],'classification_version':VERSION,'rule_source_version':'1'*64,'rule_source_conflicts':{},'status':'needs_review','formal_case_mapping':False,'human_review_status':'not_performed','items':[item],'source':source}
 jid=str(uuid.uuid4());payload=json.dumps(result,ensure_ascii=False,sort_keys=True)
 with DetailStore(root).db(True) as db:
  db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)',(jid,'test-fixture',doc,json.dumps(source),'needs_review',time.time(),None,time.time(),None));db.execute('INSERT INTO outputs VALUES (?,?,?)',(jid,payload,hashlib.sha256(payload.encode()).hexdigest()))
 monkeypatch.setenv('FOI_REVIEW_PRINCIPALS',json.dumps([{'reviewer_id':'synthetic-detail-reviewer','token':'synthetic-detail-review-token','role':'reviewer'},{'reviewer_id':'synthetic-other','token':'synthetic-other-review-token','role':'reviewer'},{'reviewer_id':'synthetic-admin','token':'synthetic-admin-review-token','role':'review_admin'}]))
 client=TestClient(create_app(Settings(token='read-test',data_root=root,annotation_root=root/'gold')))
 return client,root,doc,text,rp,sp,jid

READ={'Authorization':'Bearer read-test'}
WRITE={'Authorization':'Bearer synthetic-detail-review-token'}
B='/api/v1/details'
def post(client,path,body,key='test',etag=None,headers=None):
 h={**(headers or WRITE),'Idempotency-Key':key}
 if etag:h['If-Match']=etag
 return client.post(B+path,json=body,headers=h)

def test_empty_and_synthetic_read_routes_no_review_write(env):
 c,root,doc,*_=env
 response=c.get(B+'/results',headers=READ)
 assert response.status_code==200,response.text
 page=response.json();assert page['total']==1 and page['count_unit']=='detail_item'
 assert not (root/'api/details/review-ledger').exists()
 assert c.get(B+'/summary',headers=READ).json()['total_items']==1
 assert c.get(B+'/filter-options',headers=READ).json()['r_codes']==['R03']
 assert c.get(B+'/reviews/queue',headers=READ).json()['total']==1

def test_capture_verifies_shared_source_once_and_rechecks_next_capture(env,monkeypatch):
 from foi_details.management_query import DetailQuery
 from foi_details.review_store import DetailReviewStore
 from foi_details.registry import DetailRegistry
 _,root,*_=env
 service=DetailQuery(root,DetailReviewStore(root));record=DetailRegistry(root).items(history=True)[0]
 monkeypatch.setattr(service.registry,'items',lambda **kw:[record,record])
 record['original_item']['attempts']=[{'raw_response':'保留在原始工作，不重複塞進列表快照'}]
 original=service.registry.source_bundle;calls=[]
 def observe(row):calls.append(row['document_id']);return original(row)
 monkeypatch.setattr(service.registry,'source_bundle',observe)
 first=service.capture();assert len(first['rows'])==2 and len(calls)==1
 assert 'attempts' not in first['rows'][0]['_original_item']
 assert record['original_item']['attempts'][0]['raw_response']
 service.capture();assert len(calls)==2


def create(env,key='create'):
 c,root,doc,*_=env;item=c.get(B+'/results',headers=READ).json()['items'][0]
 body={'detail_item_id':item['detail_item_id'],'base_detail_result_sha256':item['detail_result_sha256']}
 r=post(c,'/reviews',body,key);assert r.status_code==201,r.text
 return r.json(),r.headers['etag'],body

def revision(env,review,etag,key='revision',**changes):
 c,root,doc,text,rp,sp,jid=env
 import hashlib
 body={'base_detail_result_sha256':review['baseline']['detail_result_sha256'],'proposed_fields':{'先行申訴缺失類型':'無本案先行申訴紀錄'},'evidence':[{'document_id':doc,'pdf_sha256':doc[4:],'section_sha256':hashlib.sha256(sp.read_bytes()).hexdigest(),'page':1,'start':0,'end':len(text),'quote':text,'field_names':['先行申訴缺失類型']}],'scope_notes':'合成資料整份文件候選','full_reasons_reviewed':True,**changes}
 r=post(c,f'/reviews/{review["review_id"]}/revisions',body,key,etag)
 assert r.status_code==201,r.text
 return r.json(),r.headers['etag'],body

def confirmation(env,review,etag,key='confirmation'):
 c,*_=env
 return post(c,f'/reviews/{review["review_id"]}/confirmations',{'base_detail_result_sha256':review['baseline']['detail_result_sha256'],'revision_id':review['latest_revision_id'],'full_reasons_reviewed':True,'reason':'隔離合成測試，非人工實案批准'},key,etag)

def test_confirm_withdraw_history_snapshot_and_csv_consistency(env):
 import csv,io,hashlib
 c,root,doc,text,rp,sp,jid=env;before=rp.read_bytes()
 r,e,_=create(env);r,e,_=revision(env,r,e)
 assert c.get(B+'/results',headers=READ).json()['items'][0]['result_source']=='automatic_draft'
 confirmed=confirmation(env,r,e);assert confirmed.status_code==201,confirmed.text
 value=confirmed.json();assert value['review_scope']=='document_detail_candidate' and not value['formal_case_mapping']
 page=c.get(B+'/results',headers=READ).json();sid=page['snapshot_id'];item=page['items'][0]
 assert item['result_source']=='human_revision' and item['case_id'] is None
 params={'snapshot_id':sid,'r_code':'R03','view':'effective'}
 assert c.get(B+'/summary',params=params,headers=READ).json()['human_confirmed_items']==1
 export=c.get(B+'/exports/R03.csv',params=params,headers=READ);assert export.status_code==200,export.text
 manifest=c.get(B+'/exports/R03.manifest.json',params=params,headers=READ).json()
 assert manifest['csv_sha256']==hashlib.sha256(export.content).hexdigest() and manifest['rows'][0]['document_id']==doc
 assert manifest['rows'][0]['revision_id']==value['active_revision_id']
 rows=list(csv.DictReader(io.StringIO(export.content.decode('utf-8-sig'))));assert len(rows)==1
 assert rows[0]['案件編號']=='' and rows[0]['檢核狀態']=='未完成' and rows[0]['檢核者']==''
 original=c.get(B+'/exports/R03.manifest.json',params={**params,'view':'original'},headers=READ).json();assert original['rows'][0]['revision_id'] is None
 withdrawn=post(c,f'/reviews/{r["review_id"]}/withdrawals',{'confirmation_event_id':value['active_confirmation_event_id'],'reason':'隔離撤銷測試'},'withdraw',confirmed.headers['etag']);assert withdrawn.status_code==201,withdrawn.text
 assert c.get(B+'/results',headers=READ).json()['items'][0]['result_source']=='automatic_draft'
 assert c.get(B+'/exports/R03.csv',params=params,headers=READ).status_code==409
 history=c.get(B+f'/reviews/{r["review_id"]}/history',headers=READ).json();assert [x['action'] for x in history['events']]==['created','revision_saved','confirmed','withdrawn']
 assert rp.read_bytes()==before and not (root/'api/reviews').exists()

def test_permissions_owner_idempotency_and_etag(env):
 c,*_=env;r,e,body=create(env)
 assert post(c,'/reviews',body,'read-write',headers=READ).status_code==403
 assert post(c,'/reviews',body,'create').json()['review_id']==r['review_id']
 assert post(c,'/reviews',{**body,'initial_note':'changed'},'create').status_code==409
 revised,e2,rb=revision(env,r,e)
 assert post(c,f'/reviews/{r["review_id"]}/revisions',rb,'revision',e).status_code==201
 assert post(c,f'/reviews/{r["review_id"]}/revisions',rb,'old',e).status_code==412
 assert post(c,f'/reviews/{r["review_id"]}/revisions',rb,'missing').status_code==428
 assert post(c,f'/reviews/{r["review_id"]}/revisions',{**rb,'actor_id':'Chris'},'spoof',e2).status_code==422
 assert post(c,f'/reviews/{r["review_id"]}/revisions',rb,'other',e2,{'Authorization':'Bearer synthetic-other-review-token'}).status_code==403

def test_new_draft_keeps_old_active_revision_and_reconfirm_requires_new_revision(env):
 c,*_=env;r,e,_=create(env);r,e,_=revision(env,r,e);confirmed=confirmation(env,r,e);assert confirmed.status_code==201
 active=confirmed.json();draft,e2,_=revision(env,active,confirmed.headers['etag'],'draft2',review_note='新增修訂，不抹除原有效確認')
 row=c.get(B+'/results',headers=READ).json()['items'][0];assert row['active_revision_id']==active['active_revision_id'] and row['revision_in_progress']
 assert row['result_source']=='human_revision' and c.get(B+'/reviews/queue',headers=READ).json()['total']==1
 withdraw=post(c,f'/reviews/{r["review_id"]}/withdrawals',{'confirmation_event_id':active['active_confirmation_event_id'],'reason':'test'},'withdraw',e2);assert withdraw.status_code==201
 # 最新未曾確認修訂可確認，已撤銷的舊修訂不能冒充最新。
 bad=post(c,f'/reviews/{r["review_id"]}/confirmations',{'base_detail_result_sha256':r['baseline']['detail_result_sha256'],'revision_id':active['active_revision_id'],'full_reasons_reviewed':True,'reason':'test'},'old-confirm',withdraw.headers['etag']);assert bad.status_code==409

def test_wrong_quote_source_change_and_missing_initialized_ledger_fail_closed(env):
 import json,sqlite3
 c,root,doc,text,rp,sp,jid=env;r,e,_=create(env)
 body={'base_detail_result_sha256':r['baseline']['detail_result_sha256'],'proposed_fields':{'先行申訴缺失類型':'無本案先行申訴紀錄'},'evidence':[{'document_id':doc,'pdf_sha256':doc[4:],'section_sha256':r['baseline']['section_sha256'],'page':1,'start':0,'end':len(text),'quote':'不存在原文','field_names':['先行申訴缺失類型']}],'scope_notes':'test','full_reasons_reviewed':True}
 assert post(c,f'/reviews/{r["review_id"]}/revisions',body,'badquote',e).status_code==422
 r,e,_=revision(env,r,e);sp.write_text('{}',encoding='utf8')
 assert confirmation(env,r,e).status_code in (409,503)
 assert c.get(B+'/exports/R03.csv',headers=READ).status_code==503
 ledger=root/'api/details/review-ledger/reviews.sqlite3'
 with sqlite3.connect(ledger) as db:
  with pytest.raises(sqlite3.IntegrityError):db.execute('DELETE FROM events')
 db.close()
 ledger.unlink()
 assert c.get(B+'/results',headers=READ).status_code==503


def test_import_validates_whole_bundle_is_idempotent_and_keeps_raw_output(env,tmp_path):
 import json,hashlib
 from foi_details.import_drafts import import_bundle
 from foi_details.store import DetailStore
 c,root,doc,text,rp,sp,jid=env
 result=DetailStore(root).get(jid)['result'];item=result['items'][0]
 bundle=tmp_path/'bundle';(bundle/'inputs').mkdir(parents=True);(bundle/'predictions').mkdir()
 inp={'trial_id':'S001','r_code':'R03','classification':json.loads(rp.read_text()),'sections':json.loads(sp.read_text()),'rules':{'title':'合成規則','rows':[]}}
 iraw=json.dumps(inp,ensure_ascii=False).encode();(bundle/'inputs/S001.json').write_bytes(iraw)
 pred={'trial_id':'S001','workflow_version':'synthetic-v1','input_sha256':hashlib.sha256(iraw).hexdigest(),'item':item};praw=json.dumps(pred,ensure_ascii=False).encode();(bundle/'predictions/S001.json').write_bytes(praw)
 manifest={'workflow_version':'synthetic-v1','rule_source_fingerprint':'1'*64,'trial_inputs':[{'trial_id':'S001','r_code':'R03','sha256':hashlib.sha256(iraw).hexdigest()}]};seal={'all_model_runs_finished':True,'records':[{'trial_id':'S001','prediction_sha256':hashlib.sha256(praw).hexdigest()}]}
 (bundle/'manifest.json').write_text(json.dumps(manifest),encoding='utf8');(bundle/'predictions-sealed.json').write_text(json.dumps(seal),encoding='utf8')
 before=len(DetailStore(root).get(jid)['result']['items'])
 a=import_bundle(root,bundle,apply=True);b=import_bundle(root,bundle,apply=True)
 assert a['job_ids']==b['job_ids'] and a['model_calls']==0
 stored=DetailStore(root).get(a['job_ids'][0]);assert stored['status']=='needs_review' and stored['result']['items'][0]==item
 assert stored['result']['workflow_version']=='synthetic-v1' and not stored['result']['formal_case_mapping']
 (bundle/'predictions/S001.json').write_bytes(praw+b' ')
 from foi_api.models import ApiError
 with pytest.raises(ApiError):import_bundle(root,bundle,apply=True)
 assert DetailStore(root).get(jid)['result']['items']==[item]

def test_two_date_policies_block_confirmation_but_legal_absence_is_allowed():
 import hashlib
 from foi_details.review_validation import validate_revision
 from foi_api.models import ApiError
 def data(code,text,values,nulls):
  doc='doc-'+'0'*64;section='1'*64
  baseline={'document_id':doc,'pdf_sha256':doc[4:],'section_sha256':section,'r_code':code}
  source={'sections':{'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]}}
  body={'proposed_fields':values,'evidence':[{'document_id':doc,'pdf_sha256':doc[4:],'section_sha256':section,'page':1,'start':0,'end':len(text),'quote':text,'field_names':list(values),'context_role':'current_basis'}],'null_reasons':nulls,'change_reasons':{},'unresolved_reasons':[],'scope_notes':'合成程序事實','full_reasons_reviewed':True}
  return body,baseline,source
 t='申請書填載申訴日期為民國114年6月18日，相對人表示本案於114年6月19日申訴立案，尚在處理中。申請人於114年6月27日提出評議申請。'
 values={'申訴日期':None,'評議日期':'2025-06-27'};b,base,s=data('R04',t,values,{'申訴日期':'legal_absence'})
 fields,flags=validate_revision(b,base,s,values);assert 'DATE_POLICY_PENDING:申訴日期' not in flags and fields['相隔日數'] is None
 t='相對人於民國115年1月5日回覆申訴結果，於同年1月26日再次回覆申訴處理結果。本中心於115年4月7日收受評議申請。'
 values={'60日期限起算類型':'收受申訴處理結果','金融服務業收受申訴日期':None,'相對人回覆日期':None,'申請人收受處理結果日期':None,'評議中心收文日期':'2026-04-07'}
 b,base,s=data('R05',t,values,{f:'legal_absence' for f,v in values.items() if v is None});fields,flags=validate_revision(b,base,s,values)
 assert 'DATE_POLICY_PENDING:相對人回覆日期' not in flags
 t='相對人已函覆處理結果，惟申請人逾期。本中心於民國115年4月7日收受評議申請。'
 b,base,s=data('R05',t,values,{f:'legal_absence' for f,v in values.items() if v is None});fields,flags=validate_revision(b,base,s,values)
 assert flags==[] and fields['可確認相隔日數'] is None
 b['proposed_fields']['可確認相隔日數']='99'
 with pytest.raises(ApiError):validate_revision(b,base,s,values)

def test_readonly_corrupt_output_and_move_root_preserve_confirmed_history(env,tmp_path):
 import shutil,sqlite3
 from fastapi.testclient import TestClient
 from foi_api.app import create_app
 from foi_api.config import Settings
 c,root,*_=env;r,e,_=create(env);r,e,_=revision(env,r,e);confirmed=confirmation(env,r,e);assert confirmed.status_code==201
 moved=tmp_path/'moved-root';shutil.copytree(root,moved)
 nc=TestClient(create_app(Settings(token='read-test',data_root=moved,annotation_root=moved/'gold')))
 page=nc.get(B+'/results',headers=READ);assert page.status_code==200 and page.json()['items'][0]['result_source']=='human_revision'
 assert nc.get(B+'/exports/R03.csv',headers=READ).status_code==200
 assert nc.get(B+f'/reviews/{r["review_id"]}/history',headers=READ).json()['total']==3
 with sqlite3.connect(moved/'api/details/jobs.sqlite3') as db:
  db.execute('DROP TRIGGER immutable_output_UPDATE');db.execute("UPDATE outputs SET payload='{}'")
 assert nc.get(B+'/results',headers=READ).status_code==503

def test_stale_snapshot_and_expired_snapshot_rejected_and_download_headers(env):
 from foi_details.management_query import DetailQuery
 from foi_details.review_store import DetailReviewStore
 from foi_details.review_models import Filters
 from foi_api.models import ApiError
 import time
 c,root,*_=env
 response=c.get(B+'/exports/R03.csv',headers={**READ,'Origin':'http://localhost:5173'})
 assert response.status_code==200 and response.headers['x-result-count']=='1'
 assert 'X-CSV-SHA256' in response.headers['access-control-expose-headers']
 service=DetailQuery(root,DetailReviewStore(root),ttl=0.001)
 sid=service.page(Filters())['snapshot_id'];time.sleep(0.01)
 with pytest.raises(ApiError):service.page(Filters(snapshot_id=sid))


def test_job_source_metadata_cannot_be_rebound_without_changing_immutable_output(env):
 import sqlite3,json
 c,root,*_=env
 with sqlite3.connect(root/'api/details/jobs.sqlite3') as db:
  raw=db.execute('SELECT payload FROM jobs').fetchone()[0];source=json.loads(raw);source['rule_source_version']='2'*64
  db.execute('UPDATE jobs SET payload=?',(json.dumps(source),))
 assert c.get(B+'/results',headers=READ).status_code==503

def test_r04_ambiguous_receipt_fallback_stays_pending():
 from foi_details.review_validation import validate_revision
 doc='doc-'+'0'*64;sha='1'*64;t='申請人於民國115年1月1日向相對人提出申訴，本中心於115年1月5日收受評議申請，本中心另於115年1月6日收受評議申請，業者尚在處理中。'
 base={'document_id':doc,'pdf_sha256':doc[4:],'section_sha256':sha,'r_code':'R04'}
 source={'sections':{'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(t),'text':t}]}]}}
 fields={'申訴日期':'2026-01-01','評議日期':None}
 b={'proposed_fields':fields,'evidence':[{'document_id':doc,'pdf_sha256':doc[4:],'section_sha256':sha,'page':1,'start':0,'end':len(t),'quote':t,'field_names':['申訴日期'],'context_role':'current_basis'}],'null_reasons':{'評議日期':'legal_absence'},'change_reasons':{},'unresolved_reasons':[],'scope_notes':'test','full_reasons_reviewed':True}
 assert 'DATE_POLICY_PENDING:評議日期' in validate_revision(b,base,source,fields)[1]


def test_multicode_import_is_one_job_and_completed_human_is_not_hidden(env,tmp_path):
 import json,hashlib,copy,time,uuid
 from foi_details.import_drafts import import_bundle
 from foi_details.store import DetailStore
 c,root,doc,text,rp,sp,jid=env
 result=DetailStore(root).get(jid)['result'];original=result['items'][0]
 classification=json.loads(rp.read_text());classification['r_codes']=['R03','R07'];rp.write_text(json.dumps(classification),encoding='utf8')
 bundle=tmp_path/'multi';(bundle/'inputs').mkdir(parents=True);(bundle/'predictions').mkdir()
 trials=[];records=[]
 for tid,code,fields in [('S001','R03',original['fields']),('S002','R07',{'前案終結情形':None,'前案終結日期':None,'同一事件判斷基礎':None})]:
  item=copy.deepcopy(original);item['r_code']=code;item['fields']=fields
  item['evidence'][0]['fields']=list(fields)
  inp={'trial_id':tid,'r_code':code,'classification':classification,'sections':json.loads(sp.read_text()),'rules':{'title':'合成'+code,'rows':[]}}
  iraw=json.dumps(inp,ensure_ascii=False).encode();(bundle/f'inputs/{tid}.json').write_bytes(iraw)
  pred={'trial_id':tid,'workflow_version':'synthetic-v1','input_sha256':hashlib.sha256(iraw).hexdigest(),'item':item}
  praw=json.dumps(pred,ensure_ascii=False).encode();(bundle/f'predictions/{tid}.json').write_bytes(praw)
  trials.append({'trial_id':tid,'r_code':code,'sha256':hashlib.sha256(iraw).hexdigest()});records.append({'trial_id':tid,'prediction_sha256':hashlib.sha256(praw).hexdigest()})
 (bundle/'manifest.json').write_text(json.dumps({'workflow_version':'synthetic-v1','rule_source_fingerprint':'1'*64,'trial_inputs':trials}),encoding='utf8')
 (bundle/'predictions-sealed.json').write_text(json.dumps({'all_model_runs_finished':True,'records':records}),encoding='utf8')
 imported=import_bundle(root,bundle,apply=True)
 assert imported['validated']==2 and imported['document_jobs']==1 and len(imported['job_ids'])==1
 assert c.get(B+'/results',headers=READ).json()['total']==2
 for code in ('R03','R07'):
  assert c.get(B+'/results',params={'r_code':code},headers=READ).json()['total']==1
  assert c.get(B+f'/exports/{code}.manifest.json',headers=READ).json()['row_count']==1
 # 後續只登錄部分碼的同來源包，不使先前另一碼消失。
 manifest=json.loads((bundle/'manifest.json').read_text());manifest['trial_inputs']=manifest['trial_inputs'][1:]
 (bundle/'manifest.json').write_text(json.dumps(manifest),encoding='utf8')
 partial=import_bundle(root,bundle,apply=True);assert len(partial['job_ids'])==1
 assert c.get(B+'/results',headers=READ).json()['total']==2
 assert c.get(B+'/results',params={'r_code':'R03'},headers=READ).json()['total']==1
 # 同來源已完成的人工列，比新草稿更早；新草稿不能使它退回待確認。
 from foi_rcode.review_store import encode,sha
 source=DetailStore(root).get(imported['job_ids'][0])['result']['source']
 human=copy.deepcopy(original);human.update(result_source='human_existing',source_review_completed=True,existing_review_status='已完成')
 outcome={**result,'source':source,'items':[human]};payload=encode(outcome)
 with DetailStore(root).db(True) as db:
  hid=str(uuid.uuid4());stamp=time.time()-10
  db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)',(hid,'human-fixture',doc,encode(source),'needs_review',stamp,None,stamp,None));db.execute('INSERT INTO outputs VALUES (?,?,?)',(hid,payload,sha(payload.encode())))
 page=c.get(B+'/results',headers=READ).json();assert page['total']==2
 r03=next(r for r in page['items'] if r['r_code']=='R03')
 assert r03['content_review_status']=='preserved_completed' and not r03['human_pending']
 assert c.get(B+'/reviews/queue',headers=READ).json()['total']==1


def test_partial_date_cannot_be_confirmed_as_legal_absence():
 from foi_details.review_validation import validate_revision
 doc='doc-'+'0'*64;sha='1'*64;t='申請人於民國115年1月向相對人提出申訴，業者尚在處理中。申請人於民國115年1月27日提出評議申請。'
 fields={'申訴日期':None,'評議日期':'2026-01-27'}
 b={'proposed_fields':fields,'evidence':[{'document_id':doc,'pdf_sha256':doc[4:],'section_sha256':sha,'page':1,'start':0,'end':len(t),'quote':t,'field_names':list(fields),'context_role':'current_basis'}],'null_reasons':{'申訴日期':'legal_absence'},'change_reasons':{},'unresolved_reasons':[],'scope_notes':'test','full_reasons_reviewed':True}
 baseline={'document_id':doc,'pdf_sha256':doc[4:],'section_sha256':sha,'r_code':'R04'}
 source={'sections':{'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(t),'text':t}]}]}}
 assert 'DATE_POLICY_PENDING:申訴日期' in validate_revision(b,baseline,source,fields)[1]


def test_new_automatic_job_does_not_replace_confirmed_same_source(env):
 import uuid,time
 from foi_details.store import DetailStore
 from foi_rcode.review_store import encode,sha
 c,root,*rest=env;r,e,_=create(env);r,e,_=revision(env,r,e)
 confirmed=confirmation(env,r,e);assert confirmed.status_code==201
 original_job=DetailStore(root).get(env[-1]);outcome=original_job['result'];payload=encode(outcome)
 with DetailStore(root).db(True) as db:
  jid=str(uuid.uuid4());stamp=time.time()+1
  db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)',(jid,'new-automatic',env[2],encode(outcome['source']),'needs_review',stamp,None,stamp,None));db.execute('INSERT INTO outputs VALUES (?,?,?)',(jid,payload,sha(payload.encode())))
 item=c.get(B+'/results',headers=READ).json()['items'][0]
 assert item['result_source']=='human_revision' and item['active_revision_id']==confirmed.json()['active_revision_id']
 assert c.get(B+'/results',params={'detail_job_id':jid},headers=READ).json()['items'][0]['result_source']=='automatic_draft'


@pytest.mark.parametrize('code',['R01','R02','R06','R09'])
def test_new_four_codes_read_filter_job_and_csv(env,code):
 import json,hashlib,csv,io,time,uuid
 from foi_details.store import DetailStore
 from foi_details.contract import FIELDS
 c,root,doc,text,rp,sp,jid=env
 classification=json.loads(rp.read_text(encoding='utf8'));classification['r_codes']=[code];rp.write_text(json.dumps(classification),encoding='utf8')
 # 僅改隔離fixture，建立來源一致的未確認草稿，並非模型成功證據。
 with DetailStore(root).db(True) as db:
  source=json.loads(db.execute('select payload from jobs where id=?',(jid,)).fetchone()[0]);source['classification_sha256']=hashlib.sha256(rp.read_bytes()).hexdigest()
  outcome=json.loads(db.execute('select payload from outputs where job_id=?',(jid,)).fetchone()[0]);outcome['source']=source;outcome['items'][0].update(r_code=code,fields=dict.fromkeys(FIELDS[code]),evidence=[],qc_flags=['CASE_SCOPE_UNCONFIRMED','FIELD_UNRESOLVED'])
  payload=json.dumps(outcome,ensure_ascii=False,sort_keys=True)
  jid=str(uuid.uuid4())
  db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)',(jid,jid,doc,json.dumps(source),'needs_review',time.time()+1,None,time.time(),None))
  db.execute('INSERT INTO outputs VALUES (?,?,?)',(jid,payload,hashlib.sha256(payload.encode()).hexdigest()))
 page=c.get(B+'/results',params={'r_code':code},headers=READ)
 assert page.status_code==200,page.text
 assert page.json()['total']==1 and page.json()['items'][0]['r_code']==code
 assert c.get(B+'/summary',params={'r_code':code},headers=READ).json()['by_r_code']=={code:1}
 for url in [B+'/exports/'+code+'.csv',B+'/jobs/'+jid+'/exports/'+code+'.csv']:
  response=c.get(url,headers=READ);assert response.status_code==200,response.text
  rows=list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))
  assert rows[0]==['案件編號',*FIELDS[code],'關鍵依據原文','標註狀態','標註者','檢核狀態','檢核者']
  assert len(rows)==2 and rows[1][0]==''
 assert not (root/'api/details/review-ledger').exists()
