"""封存回歸工具：只讀原回答，拒絕改寫或代簽，不呼叫模型。"""
import json,hashlib
from pathlib import Path
import pytest

def packet(root):
 from foi_details.pipeline import validate_proposal
 from foi_details.procedures import chunks_for
 doc='doc-'+'a'*64;t='本件保費計算核屬定價政策。';sections={'document_id':doc,'pdf_sha256':'a'*64,'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(t),'text':t}]}]}
 fields={'程序情境類型':None,'本次請求範圍':None,'判斷理由':None,'適用條件':None,'適用依據':None}
 proposal={'fields':fields,'evidence':{f:[] for f in fields},'scenario_selection':['定價政策範圍'],'scenario_support':[{'scenario':'定價政策範圍','snippet_ids':['p1-0']}],'field_selections':{f:[] if f=='適用條件' else ['p1-0'] for f in fields if f!='程序情境類型'}}
 f,e,flags=validate_proposal('R09',proposal,chunks_for(sections));assert flags==[]
 inp={'trial_id':'T1','r_code':'R09','classification':{'document_id':doc,'pdf_sha256':'a'*64},'sections':sections,'rules':{}}
 raw=json.dumps(inp).encode();(root/'inputs').mkdir(parents=True);(root/'predictions').mkdir();(root/'inputs/T1.json').write_bytes(raw)
 pred={'trial_id':'T1','input_sha256':hashlib.sha256(raw).hexdigest(),'item':{'r_code':'R09','fields':f,'evidence':e,'result_source':'automatic_draft','human_review_status':'not_performed','formal_case_mapping':False,'case_id':None,'attempts':[{'raw_content':json.dumps(proposal),'model':'unit-test-substitute'}]}}
 (root/'predictions/T1.json').write_text(json.dumps(pred),encoding='utf8')
 (root/'manifest.json').write_text(json.dumps({'trial_inputs':[{'trial_id':'T1','r_code':'R09','sha256':hashlib.sha256(raw).hexdigest()}]}),encoding='utf8');seal(root);return pred

def seal(root):
 p=root/'predictions/T1.json';(root/'predictions-sealed.json').write_text(json.dumps({'all_model_runs_finished':True,'records':[{'trial_id':'T1','prediction_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}]}),encoding='utf8')

def test_harness_replays_raw_candidate_without_model(tmp_path):
 from foi_details.harness import audit_bundle
 packet(tmp_path);r=audit_bundle(tmp_path)
 assert r['passed']==1 and r['model_calls']==0 and r['human_approvals']==0 and not r['source_pdf_verified']

@pytest.mark.parametrize('change',['bytes','human','binding','path','replay'])
def test_harness_rejects_untrusted_artifacts(tmp_path,change):
 from foi_details.harness import audit_bundle
 pred=packet(tmp_path)
 if change=='bytes':(tmp_path/'predictions/T1.json').write_text('{}',encoding='utf8')
 elif change=='path':
  m=json.loads((tmp_path/'manifest.json').read_text());m['trial_inputs'][0]['trial_id']='../other';(tmp_path/'manifest.json').write_text(json.dumps(m))
 else:
  if change=='human':pred['item']['human_review_status']='completed'
  if change=='binding':pred['input_sha256']='b'*64
  if change=='replay':pred['item']['fields']['判斷理由']='invented'
  (tmp_path/'predictions/T1.json').write_text(json.dumps(pred),encoding='utf8');seal(tmp_path)
 with pytest.raises(ValueError):audit_bundle(tmp_path)


def test_new_code_cannot_replace_raw_model_answer_with_assembly(tmp_path):
 from foi_details.harness import audit_bundle
 pred=packet(tmp_path);pred['item']['attempts'][0]['assembled_candidate']=json.loads(pred['item']['attempts'][0]['raw_content']);pred['item']['attempts'][0]['raw_content']='{}'
 (tmp_path/'predictions/T1.json').write_text(json.dumps(pred),encoding='utf8');seal(tmp_path)
 with pytest.raises(ValueError):audit_bundle(tmp_path)
