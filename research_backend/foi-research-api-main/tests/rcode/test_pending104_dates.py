"""四列真實版式去識別回歸；不依案號填答案。"""
from foi_details.dates import resolve_dates,observed_events

def chunk(text,start=0,ident='a'):
    return dict(text=text,start=start,end=start+len(text),page=1,snippet_id=ident)

def events(cs,*roles):return [e for r in roles for e in observed_events(cs,r)]

def test_explicit_header_calendar_and_sameyear_narrative_are_source_bound():
    h=chunk('經本中心民國115年5月8日會議決定如下。',ident='h')
    t='二、查本件相對人115年1月26日函回覆申訴決定，且於同年2月2日投遞成功。是申請人應於60日內即同年4月3日前申請評議。然申請人遲於同年4月17日始將評議申請書送達本中心。'
    cs=[h,chunk(t,200)]
    r=resolve_dates('R05',events(cs,'business_reply','reply_received','center_received'),cs,start_type='收受申訴處理結果')
    assert r['fields']['相對人回覆日期']=='2026-01-26'
    assert r['fields']['申請人收受處理結果日期']=='2026-02-02'
    assert r['fields']['評議中心收文日期']=='2026-04-17'
    assert not r['errors']
    relative=next(e for e in r['events'] if e['event_type']=='center_received')
    assert relative['year_reference']['calendar_source']['snippet_id']=='h'
    assert not r['policy']['application_submitted_observations']

def test_case_number_is_never_calendar_evidence():
    cs=[chunk('【115年評字第123號】',ident='h'),chunk('相對人於115年1月26日回覆申訴決定。',100)]
    r=resolve_dates('R05',events(cs,'business_reply'),cs)
    assert 'DATE_CALENDAR_UNKNOWN:business_reply' in r['errors']

def test_center_statement_is_not_complaint_reply_and_hypothesis_is_not_fact():
    cs=[chunk('本案民國112年7月12日送達本中心。經查，相對人於112年7月28日回覆陳述意見，相對人前於112年3月28日函覆申訴意見後，申請人未另提出申訴。又縱認卷附相對人112年4月28日之函覆為申訴處理結果，仍已逾期。')]
    assert all(e['raw_date']!='112年7月28日' for e in events(cs,'business_reply'))
    r=resolve_dates('R05',events(cs,'business_reply','center_received'),cs)
    assert r['fields']['相對人回覆日期']=='2023-03-28'
    assert next(e for e in r['events'] if e['raw_date']=='112年4月28日')['conditional'] is True
    assert not r['errors']

def test_prior_application_and_rejected_complaint_do_not_choose_current_dates():
    cs=[chunk('二、本件申請人於民國114年7月13日提出評議申請（本中心於114年7月15日收文）。申請人主張於114年5月19日向相對人提出申訴，然觀諸申請人提出之截圖均未載明訊息時間，未表明欲申訴之意思，主張其業已完成申訴程序，本中心難憑採。又申請人曾於114年7月3日向本中心提出評議申請，經聯繫同意先行移交申訴。')]
    r=resolve_dates('R04',events(cs,'complaint','evaluation_submitted','center_received'),cs)
    assert r['fields']['評議日期']=='2025-07-13'
    assert r['fields']['申訴日期'] is None
    assert r['null_reasons']['申訴日期']=='申訴主張未獲中心採認，實際日期未載'
    assert next(e for e in r['events'] if e['raw_date']=='114年7月3日')['event_scope']=='prior_application'
    assert not r['errors']

def test_missing_source_or_changed_year_blocks_cross_sentence_sameyear():
    cs=[chunk('民國115年1月26日回覆結果。另案於114年辦理。相對人於同年2月2日回覆申訴結果。')]
    r=resolve_dates('R05',events(cs,'business_reply'),cs)
    assert r['fields']['相對人回覆日期'] is None and r['errors']

def test_postal_delivery_receipt_requires_proven_reply_continuation():
    a=chunk('相對人於民國113年9月18日函回覆處',ident='a')
    b=chunk('-第2頁，共2頁-\n理結果予申請人，並於113年9月20日投遞成功。',ident='b');b['page']=2
    cs=[a,b];r=resolve_dates('R05',events(cs,'business_reply','reply_received'),cs)
    assert r['fields']['申請人收受處理結果日期']=='2024-09-20'
    assert next(e for e in r['events'] if e['event_type']=='reply_received')['context_snippet_ids']==['a','b']
    b['text']=b['text'].replace('第2頁','第8頁')
    assert not events(cs,'reply_received')

def test_two_dates_for_same_current_receipt_remain_source_conflict():
    cs=[chunk('本件申請人於民國113年12月31日提出評議申請（本中心於114年1月2日收文）。惟本中心於113年12月31日始收受申請人提出之評議申請，已逾期限。')]
    r=resolve_dates('R05',events(cs,'center_received'),cs)
    assert r['fields']['評議中心收文日期'] is None
    assert r['null_reasons']['評議中心收文日期']=='同一事件日期衝突'
    assert 'DATE_SAME_EVENT_CONFLICT:center_received' in r['errors']
