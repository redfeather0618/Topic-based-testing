"""新十份所揭露的通用句型；不是人工Gold或案號特例。"""
from foi_details.dates import roles_at,DATE_RE,compact,resolve_dates
from foi_details.pipeline import validate_proposal

def chunk(t):return {'snippet_id':'p1-0','page':1,'start':0,'end':len(t),'text':t}
def roles(t,raw):
 t=compact(t);start=t.index(raw);return roles_at(t,start,start+len(raw))
def event(role,raw):return {'event_type':role,'raw_date':raw,'snippet_id':'p1-0'}

def test_submission_date_not_receipt_of_parenthetical_relative_date():
 t='申請人於民國115年3月17日提出評議申請（本中心於同年月18日收文）。'
 assert 'evaluation_submitted' in roles(t,'115年3月17日')
 assert 'center_received' not in roles(t,'115年3月17日')

def test_inquiry_date_not_later_reported_reply_date():
 t='本中心於民國115年4月10日電詢相對人，相對人亦表明於同年1月26日已再次回覆申訴處理結果。'
 assert 'business_reply' not in roles(t,'115年4月10日')

def test_correspondence_date_not_another_events_date():
 t='本件於民國114年11月17日提出評議申請（本中心於同日收文），相對人於114年5月28日以發文字號某字第181號函回覆處理結果。申請人於114年4月11日已向相對人送件申訴，倘相對人未於收受申訴之日起30日內處理，自得於期限屆滿後60日內申請評議。'
 r=resolve_dates('R05',[event('business_reply','114年5月28日')],[chunk(t)])
 assert r['fields']['相對人回覆日期']=='2025-05-28'
 assert 'DATE_EVENT_AMBIGUOUS:business_reply' not in r['errors']

def test_full_receipt_date_independently_corroborates_same_year_partial():
 t='申請人於民國115年4月3日提出評議申請（本中心於同年4月7日收文）。惟本中心於115年4月7日始收受申請人提出之評議申請。'
 r=resolve_dates('R05',[event('center_received','115年4月7日')],[chunk(t)])
 assert r['fields']['評議中心收文日期']=='2026-04-07'

def test_genuinely_different_reply_dates_are_not_forced_into_one():
 t='相對人於民國115年1月5日回覆申訴結果，又於115年1月26日再次回覆申訴結果。'
 r=resolve_dates('R05',[event('business_reply','115年1月5日'),event('business_reply','115年1月26日')],[chunk(t)])
 assert r['fields']['相對人回覆日期'] is None
 assert r['null_reasons']['相對人回覆日期']=='多筆事件未選定'
 assert 'DATE_EVENT_AMBIGUOUS:business_reply' not in r['errors']

def test_unanswered_is_not_explicit_rejection_even_if_deemed_refused():
 text='前案逾期未獲申請人回覆視為拒絕前案評議決定之意思，評議因而不成立。'
 p={'fields':{'前案終結情形':'明示拒絕而不成立','同一事件判斷基礎':None,'本案新增／差異事項':'無法判斷'},'evidence':[{'snippet_id':'p1-0','fields':['前案終結情形','本案新增／差異事項']}],'missing':[]}
 fields,_,flags=validate_proposal('R07',p,[chunk(text)])
 assert fields['前案終結情形']=='明示拒絕而不成立'
 assert 'PRIOR_RESULT_NOT_EXPLICIT:前案終結情形' in flags

def test_summary_candidates_are_original_clauses_with_exact_positions():
 from foi_details.summaries import summary_candidates
 text='經查，兩造已就本件住院理賠成立和解，申請人再為爭執。'
 candidates=summary_candidates([chunk(text)])
 assert candidates
 for c in candidates:
  assert text[c['start']:c['end']]==c['text']
 assert any('住院理賠' in c['text'] for c in candidates)


def test_summary_selection_projects_exact_source_without_changing_raw_candidate():
 from foi_details.summaries import summary_candidates
 import copy
 text='本件爭議為信用卡債務。兩造爭議業經法院判決確定。'
 cs=[chunk(text)];choices=summary_candidates(cs)
 p={'fields':{'既有程序類型':'法院判決確定','既有程序處理內容':None},'summary_selection':[c['candidate_id'] for c in choices],'evidence':[{'snippet_id':'p1-0','fields':['既有程序類型']}],'missing':[]}
 original=copy.deepcopy(p);fields,evidence,flags=validate_proposal('R08',p,cs)
 assert fields['既有程序處理內容']==';'.join(c['text'].strip() for c in choices)
 assert not flags and p==original
 assert any('既有程序處理內容' in e['fields'] for e in evidence)
 p['summary_selection']=['unknown']
 fields,_,flags=validate_proposal('R08',p,cs)
 assert fields['既有程序處理內容'] is None
 assert 'SUMMARY_SELECTION_INVALID:既有程序處理內容' in flags

def test_summary_retry_preserves_selected_source_instead_of_injecting_projected_text():
 from foi_details.guards import text_repair_context,assemble_text_patch
 from foi_details.summaries import summary_candidates
 text='本件信用卡爭議業經法院判決確定。';cs=[chunk(text)]
 p={'fields':{'既有程序類型':'法院判決確定','既有程序處理內容':None},'summary_selection':[summary_candidates(cs)[0]['candidate_id']],'evidence':[],'missing':[]}
 repair=text_repair_context('R08',p,cs,['FIELD_EVIDENCE_MISSING:既有程序類型'])
 patch={'fields':{'既有程序類型':'法院判決確定','既有程序處理內容':None},'summary_selection':[],'evidence':[{'snippet_id':'p1-0','fields':['既有程序類型']}],'missing':[]}
 merged,_=assemble_text_patch(p,patch,repair)
 assert merged['fields']['既有程序處理內容'] is None
 assert merged['summary_selection']==p['summary_selection']
 assert not validate_proposal('R08',merged,cs)[2]


def test_applicants_letter_is_not_business_reply():
 text='申請人於民國115年1月5日函覆相對人，否認曾收到申訴處理結果。'
 r=resolve_dates('R05',[event('business_reply','115年1月5日')],[chunk(text)])
 assert r['fields']['相對人回覆日期'] is None
 assert 'DATE_EVENT_ROLE_MISMATCH:business_reply' in r['errors']

def test_r08_free_summary_cannot_bypass_selection_contract():
 text='本件信用卡債務爭議業經法院判決確定。'
 p={'fields':{'既有程序類型':'法院判決確定','既有程序處理內容':text},'evidence':[{'snippet_id':'p1-0','fields':['既有程序類型','既有程序處理內容']}],'missing':[]}
 assert 'SUMMARY_SELECTION_REQUIRED:既有程序處理內容' in validate_proposal('R08',p,[chunk(text)])[2]

def test_r08_generic_conclusion_does_not_replace_actual_dispute_scope():
 from foi_details.summaries import summary_candidates
 text='本件爭議為信用卡債務。兩造爭議業經法院判決確定。';cs=[chunk(text)]
 c=summary_candidates(cs)
 p={'fields':{'既有程序類型':'法院判決確定','既有程序處理內容':None},'summary_selection':[c[-1]['candidate_id']],'evidence':[{'snippet_id':'p1-0','fields':['既有程序類型']}],'missing':[]}
 assert 'SUMMARY_SCOPE_MISSING:既有程序處理內容' in validate_proposal('R08',p,cs)[2]

def test_bare_partial_without_explicit_sameyear_stays_unknown():
 text='申請人於民國115年4月3日提出評議申請（本中心於4月7日收文）。'
 r=resolve_dates('R05',[],[chunk(text)])
 assert r['fields']['評議中心收文日期'] is None
 assert 'DATE_SOURCE_INCOMPLETE:center_received' in r['errors']


def test_field_evidence_map_binds_each_declared_field_without_inventing_refs():
 text='前案逾期未回覆接受而評議不成立，本件與前案核心事實相同。'
 p={'fields':{'前案終結情形':'未表示接受而不成立','同一事件判斷基礎':'核心事實／交易事件相同','本案新增／差異事項':'無法判斷'},'evidence':{f:['p1-0'] for f in ['前案終結情形','同一事件判斷基礎','本案新增／差異事項']},'missing':[]}
 fields,evidence,flags=validate_proposal('R07',p,[chunk(text)])
 assert not flags
 assert {f for e in evidence for f in e['fields']}==set(p['fields'])
 p['evidence'].pop('本案新增／差異事項')
 assert 'INVALID_MODEL_SCHEMA' in validate_proposal('R07',p,[chunk(text)])[2]


def test_r08_wire_separates_required_type_choice_from_null_projected_summary(monkeypatch):
 import json
 from foi_details.provider import OllamaProvider
 from foi_api.annotations_import import ENUMS
 sent=[]
 class Reply:
  def __init__(self,v):self.v=v
  def __enter__(self):return self
  def __exit__(self,*a):pass
  def read(self,*a):return json.dumps(self.v).encode()
 def fake(req,timeout):
  if isinstance(req,str):return Reply({'models':[]})
  body=json.loads(req.data);sent.append(body)
  return Reply({'done':True,'message':{'content':json.dumps({'fields':{'既有程序類型':'法院判決確定','既有程序處理內容':None},'evidence':{'既有程序類型':['p1-0'],'既有程序處理內容':['p1-0']},'summary_selection':['s1'],'missing':[]})}})
 monkeypatch.setattr('foi_details.provider.urlopen',fake)
 OllamaProvider()('R08',[chunk('本件信用卡債務爭議業經法院判決確定。')],{'title':'規則','rows':[]})
 props=sent[0]['format']['properties']['fields']['properties']
 assert set(props['既有程序類型']['enum'])==ENUMS['R08']|{None}
 assert props['既有程序處理內容']=={'type':'null'}
