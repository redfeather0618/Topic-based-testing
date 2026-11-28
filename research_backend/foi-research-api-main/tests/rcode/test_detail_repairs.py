"""五碼首批轉開發回歸：不硬編案號答案，檢查通用句型與摘要支持。"""
import pytest
from foi_details.pipeline import validate_proposal
from foi_details.dates import resolve_dates
from foi_api.annotations_import import FIELDS

def chunks(text):return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text}]
def event(role,raw):return {'event_type':role,'raw_date':raw,'snippet_id':'p1-0'}
def proposal(code):return {'fields':dict.fromkeys(FIELDS[code]),'evidence':[],'missing':[]}

def test_complaint_registration_date_is_not_followup_phone_date():
    text='本件於民國114年2月4日提出評議。本中心於114年2月5日及114年2月6日致電相對人，經相對人表示本案於114年1月10日申訴立案，該案尚在處理中。'
    r=resolve_dates('R04',[event('evaluation_submitted','114年2月4日')],chunks(text))
    assert 'DATE_EVENT_MISSING:complaint_registered' in r['errors']
    good=resolve_dates('R04',[event('evaluation_submitted','114年2月4日'),event('complaint_registered','114年1月10日')],chunks(text))
    assert good['errors']==[] and good['fields']['相隔日數'] is None and good['fields']['申訴日期'] is None
    wrong=resolve_dates('R04',[event('complaint_received','114年2月5日')],chunks(text))
    assert 'DATE_EVENT_ROLE_MISMATCH:complaint_received' in wrong['errors']

def test_bare_reply_with_business_subject_is_reported_when_omitted():
    text='本案民國114年2月14日申訴立案。相對人則係於114年3月20日回覆。'
    r=resolve_dates('R05',[],chunks(text))
    assert 'DATE_EVENT_MISSING:business_reply' in r['errors']
    good=resolve_dates('R05',[event('business_reply','114年3月20日')],chunks(text))
    assert good['fields']['相對人回覆日期']=='2025-03-20'
    assert good['fields']['申請人收受處理結果日期'] is None

def test_normalized_present_date_not_falsely_reported_missing():
    text='本中心於民國114年9月4日收受評議申請。'
    p=proposal('R05');p['fields']['60日期限起算類型']='無法判斷';p['evidence']=[{'snippet_id':'p1-0','fields':['60日期限起算類型']}]
    p['date_events']=[event('center_received','114年9月4日')];p['missing']=['評議中心收文日期']
    _,_,flags=validate_proposal('R05',p,chunks(text))
    assert 'MODEL_UNRESOLVED:評議中心收文日期' not in flags

@pytest.mark.parametrize('code,field,wrong,text',[
 ('R07','本案新增／差異事項','新增前案證據不完整主張及相關救濟請求。','前案逾期未回覆而評議不成立。本案請求豁免保費，前案請求退還已收保費。'),
 ('R08','既有程序處理內容','地方法院及高等法院判決駁回上訴。','地方法院判決駁回申請人之訴。高等法院判決駁回上訴且不得上訴，判決確定。')])
def test_summary_cannot_be_supported_by_merely_real_snippet(code,field,wrong,text):
    p=proposal(code);p['fields'][field]=wrong;p['evidence']=[{'snippet_id':'p1-0','fields':[field]}]
    _,_,flags=validate_proposal(code,p,chunks(text))
    assert 'SUMMARY_SUPPORT_REVIEW:'+field in flags

def test_extractively_supported_summary_stays_valid():
    text='本件為保險金給付爭議。地方法院判決駁回申請人之訴。高等法院判決駁回上訴且不得上訴，判決確定。'
    from foi_details.summaries import summary_candidates
    p=proposal('R08');p['fields']={'既有程序類型':'法院判決確定','既有程序處理內容':None};p['summary_selection']=[c['candidate_id'] for c in summary_candidates(chunks(text))];p['evidence']=[{'snippet_id':'p1-0','fields':list(p['fields'])}]
    assert validate_proposal('R08',p,chunks(text))[2]==[]

def test_rule_examples_are_not_passed_as_current_case_facts():
    from foi_details.provider import rule_rows
    rows=[{'source_row':1,'cells':['R07-F04','欄位','依原文']},{'source_row':2,'cells':['R07-G09A','前案與同一性','其他案例事實']},{'source_row':3,'cells':['R07-X03','邊界','正式邊界規則']}]
    assert rule_rows(rows)==[rows[0],rows[2]]


def test_invented_calendar_prefix_feedback_shows_literal_source_candidates():
    from foi_details.dates import repair_context
    text='本件民國（下同）113年3月4日收受評議申請，相對人於112年12月14日函覆處理結果。'
    p=proposal('R05');p['date_events']=[event('business_reply','民國112年12月14日')]
    repair=repair_context('R05',p,chunks(text),['DATE_RAW_NOT_IN_SOURCE:business_reply'])
    message=repair['errors'][0]
    assert message['source_candidates'][0]['raw_date']=='112年12月14日'
    assert '不得自行加' in message['explanation']


def test_date_candidate_schema_uses_only_literal_source_dates():
    from foi_details.provider import date_candidates
    text='本中心於民國（下同）113年3月4日收文，相對人於112年12月14日函覆處理結果。'
    candidates=date_candidates(chunks(text))
    assert {'raw_date':'112年12月14日','snippet_id':'p1-0'} in candidates
    assert all(c['raw_date']!='民國112年12月14日' for c in candidates)
    assert date_candidates(chunks('本文未載日期。'))==[]


def test_date_roles_are_limited_to_each_detail_table():
    from foi_details.provider import date_roles
    assert date_roles('R04')==('complaint','complaint_registered','evaluation_submitted','center_received')
    assert date_roles('R05')==('complaint_received','business_reply','reply_received','center_received')


def test_unrelated_contract_date_does_not_force_procedural_event(monkeypatch):
    import json
    from foi_details.provider import OllamaProvider
    text='民國114年1月1日契約生效。本件無法確認申訴處理結果收受日期及期間起算類型。'
    p=proposal('R05');p['fields']['60日期限起算類型']='無法判斷';p['date_events']=[]
    p['evidence']=[{'snippet_id':'p1-0','fields':['60日期限起算類型']}]
    sent=[]
    class Reply:
        def __init__(self,payload):self.payload=payload
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,*args):return json.dumps(self.payload).encode()
    def fake(req,timeout):
        if isinstance(req,str):return Reply({'models':[]})
        sent.append(json.loads(req.data));return Reply({'done':True,'message':{'content':json.dumps(p)}})
    monkeypatch.setattr('foi_details.provider.urlopen',fake)
    out=OllamaProvider()('R05',chunks(text),{'title':'合成規則','rows':[]})
    assert sent[0]['format']['properties']['date_events'].get('minItems',0)==0
    assert out.proposal['date_events']==[] and out.attempts[0]['validation_errors']==[]
