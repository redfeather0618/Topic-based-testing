"""已檢核樣本轉開發回歸；用去識別句型，不依案號給答案。"""
import pytest
from foi_api.annotations_import import FIELDS
from foi_details.dates import resolve_dates,observed_events
from foi_details.pipeline import validate_proposal

def chunk(text,start=0,page=1):return {'snippet_id':f'p{page}-{start}','page':page,'start':start,'end':start+len(text),'text':text}
def event(role,date,id='p1-0'):return {'event_type':role,'raw_date':date,'snippet_id':id}
def proposal(code,values,text):
 p={'fields':{**dict.fromkeys(FIELDS[code]),**values},'evidence':[{'snippet_id':'p1-0','fields':list(values)}],'missing':[]}
 return p,[chunk(text)]

def test_delivery_role_across_contiguous_chunks_is_found_and_validated():
 a='本件日期民國（下同）。於115年1月16日始送達到本中';b='心，已逾申請期限。'
 cs=[chunk(a),chunk(b,len(a))]
 assert observed_events(cs,'center_received')==[event('center_received','115年1月16日')]
 r=resolve_dates('R05',[event('center_received','115年1月16日')],cs)
 assert r['fields']['評議中心收文日期']=='2026-01-16' and r['errors']==[]
 assert r['events'][0]['context_snippet_ids']==['p1-0',f'p1-{len(a)}']

def test_context_must_not_bridge_a_source_gap():
 a='民國115年1月16日送達本中';b='心。'
 r=resolve_dates('R05',[event('center_received','115年1月16日')],[chunk(a),chunk(b,len(a)+20)])
 assert r['fields']['評議中心收文日期'] is None

def test_operator_registered_complaint_not_applicant_submission():
 text='民國114年12月16日，相對人表示於114年12月17日申訴立案。'
 r=resolve_dates('R05',[event('complaint_received','114年12月17日')],[chunk(text)])
 # 新政策不把立案當作收受。原始Gold不修改，僅修正程式回歸斷言。
 assert r['fields']['金融服務業收受申訴日期'] is None
 assert 'DATE_EVENT_ROLE_MISMATCH:complaint_received' in r['errors']
 bad=resolve_dates('R05',[event('complaint_received','114年12月17日')],[chunk('民國114年12月17日向相對人提出申訴。')])
 assert bad['fields']['金融服務業收受申訴日期'] is None

def test_phone_delivery_adopted_by_center_is_receipt_but_contact_is_not():
 text='本中心於民國115年3月9日收受評議申請。相對人表示已於115年1月5日下午以電話回覆申請人申訴處理結果。申請人至遲須於接獲前開申訴處理結果後60日內提出評議。'
 es=[event('reply_received','115年1月5日'),event('center_received','115年3月9日')]
 r=resolve_dates('R05',es,[chunk(text)],start_type='收受申訴處理結果')
 assert r['fields']['申請人收受處理結果日期']=='2026-01-05' and r['fields']['可確認相隔日數']==63
 assert not observed_events([chunk('民國115年1月5日以電話詢問申請人是否已收受處理結果。')],'reply_received')

def test_r03_named_complaint_and_opponent_denial_triggers_conflict_not_autofill():
 text='申請人曾於評議前向A○○銀行提出申訴，此有電子郵件在卷，惟相對人表示未有申請人之申訴紀錄。'
 p,cs=proposal('R03',{'先行申訴缺失類型':'無本案先行申訴紀錄'},text)
 fields,_,flags=validate_proposal('R03',p,cs)
 assert fields['先行申訴缺失類型']=='無本案先行申訴紀錄'
 assert 'COMPLAINT_SUBTYPE_CONFLICT:先行申訴缺失類型' in flags

def test_r03_no_actual_complaint_does_not_trigger_conflict():
 p,cs=proposal('R03',{'先行申訴缺失類型':'無本案先行申訴紀錄'},'僅有向A○○銀行申請理賠之通知，並無先行申訴紀錄。')
 assert 'COMPLAINT_SUBTYPE_CONFLICT:先行申訴缺失類型' not in validate_proposal('R03',p,cs)[2]

@pytest.mark.parametrize('text,should_review',[
 ('前案事實及請求標的與本件相同，前案未回覆接受而評議不成立。',True),
 ('細繹前案與本件之請求標的、事實及理由並無二致。',False)])
def test_same_event_is_not_itself_no_difference_but_explicit_comparison_can_be(text,should_review):
 p,cs=proposal('R07',{'前案終結情形':'無法判斷','同一事件判斷基礎':'核心事實／交易事件相同','本案新增／差異事項':'無重要差異'},text)
 flags=validate_proposal('R07',p,cs)[2]
 assert ('DIFFERENCE_NOT_ESTABLISHED:本案新增／差異事項' in flags)==should_review
 assert 'SUMMARY_SUPPORT_REVIEW:本案新增／差異事項' not in flags

def test_auxiliary_same_product_needs_explicit_support():
 p,cs=proposal('R07',{'前案終結情形':'無法判斷','同一事件判斷基礎':'金融商品或服務／法律關係相同;核心事實／交易事件相同','本案新增／差異事項':'無法判斷'},'當事人、案件背景事實及請求標的均相同。')
 assert 'SAME_EVENT_BASIS_SUPPORT_REVIEW:同一事件判斷基礎' in validate_proposal('R07',p,cs)[2]

def test_prior_result_field_cannot_borrow_another_fields_anchor():
 a='依法律一般規定，評議不成立者不得再申請。';b='本案前案未回覆表示接受而評議不成立。'
 p={'fields':{'前案終結情形':'未表示接受而不成立','同一事件判斷基礎':None,'本案新增／差異事項':'無法判斷'},'evidence':[{'snippet_id':'p1-0','fields':['前案終結情形']},{'snippet_id':'p2-0','fields':['本案新增／差異事項']}],'missing':[]}
 assert 'PRIOR_RESULT_FIELD_EVIDENCE_REVIEW:前案終結情形' in validate_proposal('R07',p,[chunk(a),chunk(b,page=2)])[2]


def test_prompt_rules_remove_example_columns_as_well_as_case_rows():
 from foi_details.provider import rule_rows
 rows=[{'source_row':3,'cells':['R03-D01','定義','正式值','一般定義','通用判斷','單選','某個案人工答案','該案檢核資訊']}]
 assert rule_rows(rows)[0]['cells']==rows[0]['cells'][:6]

def test_text_retry_keeps_checked_prior_result_and_reports_assembly(monkeypatch):
 import json
 from foi_details.provider import OllamaProvider
 text='前案未回覆表示接受而評議不成立。前案事實及請求標的與本件相同。'
 first={'fields':{'前案終結情形':'未表示接受而不成立','同一事件判斷基礎':'核心事實／交易事件相同','本案新增／差異事項':'無重要差異'},'evidence':[{'snippet_id':'p1-0','fields':list(FIELDS['R07'])}],'missing':[]}
 second={'fields':{'前案終結情形':None,'同一事件判斷基礎':None,'本案新增／差異事項':'無法判斷'},'evidence':[{'snippet_id':'p1-0','fields':['本案新增／差異事項']}],'missing':[]}
 sent=[]
 class Reply:
  def __init__(self,p):self.p=p
  def __enter__(self):return self
  def __exit__(self,*args):pass
  def read(self,*args):return json.dumps(self.p).encode()
 def fake(req,timeout):
  if isinstance(req,str):return Reply({'models':[]})
  sent.append(json.loads(req.data));return Reply({'done':True,'message':{'content':json.dumps([first,second][len(sent)-1])}})
 monkeypatch.setattr('foi_details.provider.urlopen',fake)
 result=OllamaProvider()('R07',[chunk(text)],{'title':'規則','rows':[]})
 assert result.proposal['fields']['前案終結情形']=='未表示接受而不成立'
 assert result.proposal['fields']['本案新增／差異事項']=='無法判斷'
 assert result.attempts[1]['assembly']['retained_fields']==['前案終結情形','同一事件判斷基礎']
 assert json.loads(result.attempts[1]['raw_content'])['fields']['前案終結情形'] is None
 assert 'DIFFERENCE_NOT_ESTABLISHED' in json.dumps(json.loads(sent[1]['messages'][-1]['content'])['repair'])

def test_http_failure_has_safe_observable_reason(monkeypatch):
 from urllib.error import HTTPError
 from foi_details.provider import OllamaProvider
 def fail(*args,**kwargs):raise HTTPError('http://127.0.0.1/api/chat',503,'unavailable',{},None)
 monkeypatch.setattr('foi_details.provider.urlopen',fail)
 result=OllamaProvider()('R03',[chunk('本案無先行申訴紀錄。')],{'title':'規則','rows':[]})
 assert result.attempts[0]['error_type']=='HTTPError'
 assert result.attempts[0]['http_status']==503


def test_text_retry_never_locks_invalid_multivalue():
 from foi_details.guards import text_repair_context,assemble_text_patch
 p,cs=proposal('R07',{'前案終結情形':'無法判斷','同一事件判斷基礎':'核心事實／交易事件相同;','本案新增／差異事項':'無法判斷'},'前案之事實及請求標的與本件相同。')
 errors=validate_proposal('R07',p,cs)[2];repair=text_repair_context('R07',p,cs,errors)
 fixed={**p,'fields':{**p['fields'],'同一事件判斷基礎':'核心事實／交易事件相同'}}
 merged,_=assemble_text_patch(p,fixed,repair)
 assert merged['fields']['同一事件判斷基礎']=='核心事實／交易事件相同'
 assert '同一事件判斷基礎' in repair['repair_fields']

@pytest.mark.parametrize('text',[
 '本中心詢問申請人是否於民國115年1月5日收受處理結果。',
 '申請人於民國115年1月5日尚未收受處理結果。',
 '民國115年1月5日電話回覆申請人申訴處理結果，惟申請人否認當日接獲通知，中心尚無法確認收受日期。申請人應於接獲前開申訴處理結果後60日內提出評議。'])
def test_question_negation_or_disputed_phone_date_not_valid_receipt(text):
 r=resolve_dates('R05',[event('reply_received','115年1月5日')],[chunk(text)])
 assert r['fields']['申請人收受處理結果日期'] is None

def test_prior_result_feedback_points_to_actual_case_fact_snippet():
 from foi_details.guards import text_repair_context
 a='法律規定不成立者不得再次申請。';b='前案未回覆接受而評議不成立。'
 p={'fields':{'前案終結情形':'未表示接受而不成立','同一事件判斷基礎':None,'本案新增／差異事項':'無法判斷'},'evidence':[{'snippet_id':'p1-0','fields':['前案終結情形']},{'snippet_id':'p2-0','fields':['本案新增／差異事項']}],'missing':[]}
 cs=[chunk(a),chunk(b,page=2)];errors=validate_proposal('R07',p,cs)[2];repair=text_repair_context('R07',p,cs,errors)
 clues=next(e['source_candidates'] for e in repair['errors'] if e['error'].startswith('PRIOR_RESULT_FIELD'))
 assert [c['snippet_id'] for c in clues]==['p2-0']

def test_r03_factual_checks_are_not_allowed_to_contradict_label():
 p,cs=proposal('R03',{'先行申訴缺失類型':'無本案先行申訴紀錄'},'本件評議前已向其他金融服務業提出同件爭議申訴。')
 p['complaint_checks']={'prior_complaint':'YES','before_evaluation':'YES','covers_case':'YES','target':'其他金融服務業','opponent_received':'NO','source_snippet_ids':['p1-0']}
 fields,_,flags=validate_proposal('R03',p,cs)
 assert fields['先行申訴缺失類型']=='無本案先行申訴紀錄'
 assert 'COMPLAINT_CHECKS_CONFLICT:先行申訴缺失類型' in flags
 p['fields']['先行申訴缺失類型']='先行申訴對象非本案相對人'
 assert 'COMPLAINT_CHECKS_CONFLICT:先行申訴缺失類型' not in validate_proposal('R03',p,cs)[2]


def test_r03_can_read_original_header_identity_without_invented_metadata():
 from foi_details.pipeline import snippets
 header='相對人 ○○人壽保險股份有限公司。';reasons='申請人向A○銀行申訴，惟相對人無紀錄。'
 sections={'sections':[{'kind':'header','spans':[{'page':1,'start':0,'end':len(header),'text':header}]},{'kind':'reasons','spans':[{'page':1,'start':100,'end':100+len(reasons),'text':reasons}]}]}
 assert [c['text'] for c in snippets(sections,include_header=True)]==[header,reasons]
 assert [c['text'] for c in snippets(sections)]==[reasons]

def test_r03_scope_subtype_needs_actual_scope_difference_not_merely_different_party():
 p,cs=proposal('R03',{'先行申訴缺失類型':'既有申訴未涵蓋本 Case'},'本件評議前向A○銀行申訴，惟相對人人壽公司無紀錄。')
 assert 'COMPLAINT_SCOPE_NOT_ESTABLISHED:先行申訴缺失類型' in validate_proposal('R03',p,cs)[2]
 p,cs=proposal('R03',{'先行申訴缺失類型':'既有申訴未涵蓋本 Case'},'先前申訴僅涉及交易A，本次新增交易B請求未包含於申訴範圍。')
 assert 'COMPLAINT_SCOPE_NOT_ESTABLISHED:先行申訴缺失類型' not in validate_proposal('R03',p,cs)[2]



def test_r03_prompt_separates_actual_recipient_from_case_subject(monkeypatch):
 import json
 from foi_details.provider import OllamaProvider
 sent=[]
 class Reply:
  def __init__(self,p):self.p=p
  def __enter__(self):return self
  def __exit__(self,*args):pass
  def read(self,*args):return json.dumps(self.p).encode()
 def fake(req,timeout):
  if isinstance(req,str):return Reply({'models':[]})
  body=json.loads(req.data);sent.append(body)
  p={'fields':{'先行申訴缺失類型':None},'evidence':[],'missing':['先行申訴缺失類型'],'complaint_checks':{'target':'UNCLEAR','prior_complaint':'UNCLEAR','before_evaluation':'UNCLEAR','covers_case':'UNCLEAR','opponent_received':'UNCLEAR','source_snippet_ids':['p1-0']}}
  return Reply({'done':True,'message':{'content':json.dumps(p)}})
 monkeypatch.setattr('foi_details.provider.urlopen',fake)
 OllamaProvider()('R03',[chunk('申請人向甲銀行申訴，相對人乙保險公司未有申訴紀錄。')],{'title':'規則','rows':[]})
 request=sent[0];instructions=request['messages'][0]['content']
 assert '首頁相對人不是該句的預設受詞' in instructions
 assert '對象不同不代表內容不同' in instructions
 assert '五項均成立' in instructions
 assert 'missing不是分類結果清單' in instructions
 assert '只有類型C須五項均成立' in instructions
 assert '115-1148' not in instructions and 'A○○' not in instructions
 properties=request['format']['properties']['complaint_checks']['properties']
 assert next(iter(properties))=='target'
 payload=json.loads(request['messages'][1]['content'])
 assert payload['snippets'][0]['text']=='申請人向甲銀行申訴，相對人乙保險公司未有申訴紀錄。'
