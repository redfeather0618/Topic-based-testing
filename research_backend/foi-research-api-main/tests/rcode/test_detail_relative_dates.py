"""明確同年指涉可回溯，不是推估缺失日期或選擇欄位順位。"""
from foi_details.dates import resolve_dates

def chunk(t,page=1,start=0):return {'snippet_id':f'p{page}-{start}','page':page,'start':start,'end':start+len(t),'text':t}
def event(raw):return {'event_type':'business_reply','raw_date':raw,'snippet_id':'p1-0'}

def test_same_year_has_literal_reference_and_original_source_spans():
 from foi_details.relative_dates import relative_events
 t='相對人於民國115年1月5日回覆結果，經本中心於115年4月10日電詢相對人，相對人表示於同年1月26日已再次回覆申訴處理結果。'
 rows=relative_events([chunk(t)])
 r=next(r for r in rows if r['event_type']=='business_reply')
 assert r['normalized_date']=='2026-01-26' and r['raw_date']=='同年1月26日'
 assert t[r['source']['start']:r['source']['end']]==r['source']['quote']
 assert r['year_reference']['raw_date']=='115年4月10日'
 for sp in r['year_reference']['source_spans']:assert t[sp['start']:sp['end']]==sp['quote']

def test_two_reply_dates_remain_ambiguous_after_explicit_reference_resolved():
 t='相對人於民國115年1月5日回覆申訴結果，經本中心於115年4月10日電詢相對人，相對人表示於同年1月26日已再次回覆申訴處理結果。'
 r=resolve_dates('R05',[event('115年1月5日'),event('同年1月26日')],[chunk(t)])
 assert r['fields']['相對人回覆日期'] is None
 assert r['null_reasons']['相對人回覆日期']=='多筆事件未選定'
 assert 'DATE_EVENT_AMBIGUOUS:business_reply' not in r['errors']
 assert not any(e.startswith(('DATE_INCOMPLETE','DATE_SOURCE_INCOMPLETE','DATE_RAW_NOT_IN_SOURCE')) for e in r['errors'])
 assert {e['normalized_date'] for e in r['events']}=={'2026-01-05','2026-01-26'}

def test_no_year_reference_does_not_create_a_year():
 r=resolve_dates('R05',[event('同年1月26日')],[chunk('相對人於同年1月26日回覆申訴處理結果。')])
 assert r['fields']['相對人回覆日期'] is None
 assert 'DATE_RELATIVE_REFERENCE_UNKNOWN:business_reply' in r['errors']

def test_reference_cannot_cross_unproven_source_page():
 cs=[chunk('民國115年4月10日。'),chunk('相對人於同年1月26日回覆申訴處理結果。',page=2)]
 e={'event_type':'business_reply','raw_date':'同年1月26日','snippet_id':'p2-0'}
 r=resolve_dates('R05',[e],cs)
 assert r['fields']['相對人回覆日期'] is None
 assert 'DATE_RELATIVE_REFERENCE_UNKNOWN:business_reply' in r['errors']

def test_manufactured_complete_date_is_not_literal_source():
 t='相對人於民國115年4月10日表示於同年1月26日已回覆申訴處理結果。'
 r=resolve_dates('R05',[event('115年1月26日')],[chunk(t)])
 assert r['fields']['相對人回覆日期'] is None
 assert 'DATE_RAW_NOT_IN_SOURCE:business_reply' in r['errors']


def test_known_relative_submission_cannot_fall_back_to_receipt_when_model_omits_it():
 t='申請人於民國115年1月1日向相對人提出申訴，於同年1月10日提出評議，本中心於115年1月12日收文。'
 es=[{'event_type':'complaint','raw_date':'115年1月1日','snippet_id':'p1-0'},{'event_type':'center_received','raw_date':'115年1月12日','snippet_id':'p1-0'}]
 r=resolve_dates('R04',es,[chunk(t)])
 assert r['fields']['評議日期'] is None
 assert 'DATE_EVENT_MISSING:evaluation_submitted' in r['errors']

def test_no_reference_across_gap_or_negated_reply():
 from foi_details.relative_dates import relative_events
 cs=[chunk('民國115年4月10日電詢。'),chunk('相對人於同年1月26日回覆結果。',start=100)]
 assert not any(r['validation_status']=='source_and_role_checked' for r in relative_events(cs))
 t='相對人於民國115年4月10日表示並未於同年1月26日回覆申訴處理結果。'
 r=resolve_dates('R05',[event('同年1月26日')],[chunk(t)])
 assert r['fields']['相對人回覆日期'] is None
 assert 'DATE_EVENT_ROLE_MISMATCH:business_reply' in r['errors']


def test_intervening_different_year_keeps_sameyear_reference_unknown():
 t='相對人於民國115年4月10日表示，114年之申訴已於同年1月26日回覆申訴處理結果。'
 r=resolve_dates('R05',[event('同年1月26日')],[chunk(t)])
 assert r['fields']['相對人回覆日期'] is None
 assert 'DATE_RELATIVE_REFERENCE_UNKNOWN:business_reply' in r['errors']
