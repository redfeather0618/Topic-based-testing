"""日期契約回歸：日期、角色及優先順位分開，不把案號寫入規則。"""
import pytest
from foi_details.dates import resolve_dates

TEXT='本件申請人於民國（下同）112年11月6日向本中心提出評議申請書（本中心於112年11月7日收文），惟查，申請人係於112年11月5日向相對人提出申訴，該申訴尚未逾30日且未收受回覆。'

def chunks(text=TEXT):return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text}]
def event(role,raw,snippet='p1-0'):return {'event_type':role,'raw_date':raw,'snippet_id':snippet}
def run(events,text=TEXT):return resolve_dates('R04',events,chunks(text))

def test_submission_wins_over_center_receipt():
    r=run([event('complaint','112年11月5日'),event('evaluation_submitted','112年11月6日'),event('center_received','112年11月7日')])
    assert r['fields']=={'申訴日期':'2023-11-05','評議日期':'2023-11-06','相隔日數':1}
    assert r['errors']==[]
    assert next(e for e in r['events'] if e['event_type']=='center_received')['normalized_date']=='2023-11-07'

@pytest.mark.parametrize('raw,text',[('112/11/5','民國112/11/5提出申訴。'),('112-11-05','民國112-11-05提出申訴。'),('112 年 11 月 5 日','民國112 年 11 月 5 日提出申訴。'),('2023/11/05','2023/11/05提出申訴。')])
def test_source_format_normalization(raw,text):
    r=run([event('complaint',raw)],text)
    assert r['fields']['申訴日期']=='2023-11-05'

def test_receipt_used_only_when_no_submission_in_source():
    text='民國112年11月5日向相對人提出申訴，本中心於112年11月7日收受評議申請，尚未逾30日。'
    r=run([event('complaint','112年11月5日'),event('center_received','112年11月7日')],text)
    assert r['fields']['評議日期']=='2023-11-07' and r['selection']['評議日期']=='center_received'

def test_omitted_submission_does_not_allow_receipt_fallback():
    r=run([event('complaint','112年11月5日'),event('center_received','112年11月7日')])
    assert r['fields']['評議日期'] is None
    assert 'DATE_EVENT_MISSING:evaluation_submitted' in r['errors']

def test_wrong_event_role_rejected():
    r=run([event('evaluation_submitted','112年11月7日')])
    assert r['fields']['評議日期'] is None
    assert 'DATE_EVENT_ROLE_MISMATCH:evaluation_submitted' in r['errors']

def test_incomplete_date_not_invented():
    r=run([event('complaint','112年11月')],'民國112年11月提出申訴。')
    assert r['fields']['申訴日期'] is None and 'DATE_INCOMPLETE:complaint' in r['errors']

def test_unknown_calendar_not_inferred_from_year_number():
    r=run([event('complaint','112年11月5日')],'112年11月5日提出申訴。')
    assert r['fields']['申訴日期'] is None and 'DATE_CALENDAR_UNKNOWN:complaint' in r['errors']

def test_calendar_context_before_page_break_is_preserved():
    a='本件日期均以民國表示（下同）。';b='申請人於112年11月5日提出申訴。'
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(a),'text':a},{'snippet_id':'p2-0','page':2,'start':0,'end':len(b),'text':b}]
    r=resolve_dates('R04',[event('complaint','112年11月5日','p2-0')],cs)
    assert r['fields']['申訴日期']=='2023-11-05' and r['events'][0]['calendar_evidence']

def test_multiple_submission_dates_not_forced():
    text='民國112年11月6日提出評議；另於112年11月8日提出評議。'
    r=run([event('evaluation_submitted','112年11月6日'),event('evaluation_submitted','112年11月8日')],text)
    assert r['fields']['評議日期'] is None and 'DATE_EVENT_AMBIGUOUS:evaluation_submitted' in r['errors']

def test_date_not_in_evidence_rejected():
    r=run([event('complaint','112年12月5日')])
    assert 'DATE_RAW_NOT_IN_SOURCE:complaint' in r['errors']

def test_r05_keeps_reply_and_receipt_separate():
    text='民國114年9月11日函覆處理結果，申請人於114年9月12日收受處理結果，本中心於114年11月17日收受評議申請。'
    es=[event('business_reply','114年9月11日'),event('reply_received','114年9月12日'),event('center_received','114年11月17日')]
    r=resolve_dates('R05',es,chunks(text),start_type='收受申訴處理結果')
    assert r['fields']['相對人回覆日期']=='2025-09-11' and r['fields']['申請人收受處理結果日期']=='2025-09-12'
    assert r['fields']['可確認相隔日數']==66

def new_proposal():
    return {'fields':{'申訴日期':None,'評議日期':None,'相隔日數':None},'date_events':[event('complaint','112年11月5日'),event('evaluation_submitted','112年11月6日'),event('center_received','112年11月7日')],'evidence':[{'snippet_id':'p1-0','fields':['申訴日期','評議日期']}],'missing':[]}

def test_pipeline_projects_validated_raw_events():
    from foi_details.pipeline import validate_proposal
    values,evidence,errors=validate_proposal('R04',new_proposal(),chunks())
    assert values['申訴日期']=='2023-11-05' and values['評議日期']=='2023-11-06' and values['相隔日數']==1
    assert errors==[]

def test_legacy_slash_is_not_missing_date():
    from foi_details.pipeline import validate_proposal
    p={'fields':{'申訴日期':'2023/11/05','評議日期':'2023/11/06','相隔日數':None},'evidence':[{'snippet_id':'p1-0','fields':['申訴日期','評議日期']}],'missing':[]}
    values,_,errors=validate_proposal('R04',p,chunks())
    assert values['申訴日期']=='2023-11-05' and values['相隔日數']==1 and errors==[]

def test_legacy_receipt_must_not_override_explicit_submission():
    from foi_details.pipeline import validate_proposal
    p={'fields':{'申訴日期':'2023-11-05','評議日期':'2023-11-07','相隔日數':None},'evidence':[{'snippet_id':'p1-0','fields':['申訴日期','評議日期']}],'missing':[]}
    _,_,errors=validate_proposal('R04',p,chunks())
    assert 'DATE_EVENT_PRIORITY_CONFLICT:評議日期' in errors

def test_raw_events_cannot_be_replaced_by_model_normalized_fields():
    from foi_details.pipeline import validate_proposal
    p=new_proposal();p['fields']['評議日期']='2023-11-07'
    values,_,errors=validate_proposal('R04',p,chunks())
    assert values['評議日期']=='2023-11-06' and 'DATE_FIELD_MUST_USE_EVENT:評議日期' in errors

def test_request_schema_and_feedback_preserve_valid_event(monkeypatch):
    import json
    from foi_details.provider import OllamaProvider
    sent=[];a=new_proposal();a['date_events']=[event('complaint','112年11月5日'),event('evaluation_submitted','112年11月7日')]
    b=new_proposal();b['date_events']=[event('evaluation_submitted','112年11月6日')]
    responses=[a,b]
    class Reply:
        def __init__(self,payload):self.payload=payload
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def read(self,*a):return json.dumps(self.payload).encode()
    def fake(req,timeout):
        if isinstance(req,str):return Reply({'models':[]})
        sent.append(json.loads(req.data));return Reply({'done':True,'message':{'content':json.dumps(responses[len(sent)-1])}})
    monkeypatch.setattr('foi_details.provider.urlopen',fake)
    out=OllamaProvider()('R04',chunks(),{'title':'合成R04規則','rows':[]})
    assert 'date_events' in sent[0]['format']['properties']
    feedback=json.loads(sent[1]['messages'][-1]['content'])['repair']
    assert feedback['previous_candidate']==a and feedback['verified_events'][0]['event_type']=='complaint'
    assert 'evaluation_submitted' in feedback['repair_event_types'] and 'complaint' not in feedback['repair_event_types']
    from foi_details.pipeline import validate_proposal
    values,_,errors=validate_proposal('R04',out.proposal,chunks())
    assert values['相隔日數']==1 and errors==[]
    assert out.attempts[1]['assembly']['retained_from_previous_attempt']==1

def test_omitting_second_submission_cannot_force_unique_value():
    text='民國112年11月6日提出評議；另於112年11月8日提出評議。'
    r=run([event('evaluation_submitted','112年11月6日')],text)
    assert r['fields']['評議日期'] is None and 'DATE_EVENT_AMBIGUOUS:evaluation_submitted' in r['errors']

def test_negated_submission_not_used_as_actual_event():
    r=run([event('evaluation_submitted','112年11月6日')],'申請人未於民國112年11月6日提出評議。')
    assert r['fields']['評議日期'] is None

def test_raw_year_cannot_match_suffix_of_longer_year():
    r=run([event('complaint','112年11月5日')],'民國1112年11月5日提出申訴。')
    assert r['fields']['申訴日期'] is None and 'DATE_RAW_NOT_IN_SOURCE:complaint' in r['errors']

def test_malformed_event_returns_schema_error():
    r=run([{'event_type':'complaint','raw_date':'112年11月5日','snippet_id':{}}])
    assert 'DATE_EVENT_SCHEMA' in r['errors'] and r['fields']['申訴日期'] is None

def test_verified_date_events_are_evidence_even_without_duplicate_generic_anchor():
    from foi_details.pipeline import validate_proposal
    p=new_proposal();p['evidence']=[]
    fields,evidence,errors=validate_proposal('R04',p,chunks())
    assert fields['相隔日數']==1 and evidence and 'EVIDENCE_MISSING' not in errors

def test_incomplete_submission_synonym_cannot_use_receipt_fallback():
    text='民國112年11月5日提出申訴，申請人於11月6日申請評議，本中心於112年11月7日收受評議申請。'
    r=run([event('complaint','112年11月5日'),event('center_received','112年11月7日')],text)
    assert r['fields']['評議日期'] is None

def test_inherited_roc_and_four_digit_year_conflict_not_added():
    r=run([event('complaint','2023/11/5')],'本件日期民國（下同）。申請人於2023/11/5提出申訴。')
    assert r['fields']['申訴日期'] is None and 'DATE_CALENDAR_CONFLICT:complaint' in r['errors']

def test_retry_cannot_delete_genuinely_incomplete_source_event():
    from foi_details.dates import repair_context,assemble_patch
    text='民國112年11月5日提出申訴；另於112年11月提出申訴。112年11月6日提出評議。'
    a=new_proposal();a['date_events']=[event('complaint','112年11月5日'),event('complaint','112年11月'),event('evaluation_submitted','112年11月6日')]
    before=resolve_dates('R04',a['date_events'],chunks(text))
    repair=repair_context('R04',a,chunks(text),before['errors'])
    b=new_proposal();b['date_events']=[event('complaint','112年11月5日')]
    merged,assembly=assemble_patch(a,b,repair)
    after=resolve_dates('R04',merged['date_events'],chunks(text))
    assert after['fields']['申訴日期'] is None and after['errors']
    assert assembly['retained_unresolved_events']>=1

def test_incomplete_source_not_silently_ignored_when_model_omits_it():
    text='民國112年11月5日提出申訴；另於112年11月提出申訴。112年11月6日提出評議。'
    r=run([event('complaint','112年11月5日'),event('evaluation_submitted','112年11月6日')],text)
    assert r['fields']['申訴日期'] is None and 'DATE_SOURCE_INCOMPLETE:complaint' in r['errors']


R05_TEXT='本中心於民國（下同）113年3月4日收受申請人之評議申請。相對人於112年12月14日以○○字第123號函回覆申請人申訴處理結果。本中心始收受評議申請，已逾法定期間。'

def r05_proposal():
    from foi_api.annotations_import import FIELDS
    return {'fields':dict.fromkeys(FIELDS['R05']),'evidence':[],'missing':[], 'date_events':[event('center_received','113年3月4日')]}

def test_r05_omitted_explicit_reply_requires_extraction_feedback():
    r=resolve_dates('R05',r05_proposal()['date_events'],chunks(R05_TEXT))
    assert r['fields']['相對人回覆日期'] is None
    assert 'DATE_EVENT_MISSING:business_reply' in r['errors']
    from foi_details.dates import repair_context
    repair=repair_context('R05',r05_proposal(),chunks(R05_TEXT),r['errors'])
    assert 'business_reply' in repair['repair_event_types']
    assert repair['errors'][0]['source_candidates'][0]['raw_date']=='112年12月14日'

def test_r05_reply_date_is_not_receipt_and_missing_receipt_is_legal():
    r=resolve_dates('R05',[event('center_received','113年3月4日'),event('business_reply','112年12月14日')],chunks(R05_TEXT),start_type='收受申訴處理結果')
    assert r['errors']==[] and r['fields']['相對人回覆日期']=='2023-12-14'
    assert r['fields']['申請人收受處理結果日期'] is None and r['fields']['可確認相隔日數'] is None

def test_r05_retry_preserves_supported_path_and_requests_missing_field(monkeypatch):
    import json
    from foi_details.provider import OllamaProvider
    a=r05_proposal();a['fields']['60日期限起算類型']='收受申訴處理結果'
    a['evidence']=[{'snippet_id':'p1-0','fields':['60日期限起算類型']}]
    b=r05_proposal();b['date_events']=[event('business_reply','112年12月14日')]
    sent=[]
    class Reply:
        def __init__(self,p):self.p=p
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,*args):return json.dumps(self.p).encode()
    def fake(req,timeout):
        if isinstance(req,str):return Reply({'models':[]})
        sent.append(json.loads(req.data));return Reply({'done':True,'message':{'content':json.dumps([a,b][len(sent)-1])}})
    monkeypatch.setattr('foi_details.provider.urlopen',fake)
    result=OllamaProvider()('R05',chunks(R05_TEXT),{'title':'合成規則','rows':[]})
    assert len(sent)==2
    repair=json.loads(sent[1]['messages'][-1]['content'])['repair']
    assert repair['verified_fields']['60日期限起算類型']=='收受申訴處理結果'
    assert result.proposal['fields']['60日期限起算類型']=='收受申訴處理結果'
    assert '30日處理期限屆滿' in sent[0]['format']['properties']['fields']['properties']['60日期限起算類型']['enum']
    from foi_details.pipeline import validate_proposal
    fields,_,flags=validate_proposal('R05',result.proposal,chunks(R05_TEXT))
    assert flags==[] and fields['相對人回覆日期']=='2023-12-14'

def test_r05_missing_path_feedback_explicitly_requests_the_field():
    from foi_details.dates import repair_context
    p=r05_proposal()
    repair=repair_context('R05',p,chunks(R05_TEXT),['FIELD_UNRESOLVED:60日期限起算類型'])
    assert '60日期限起算類型' in repair['repair_fields']
