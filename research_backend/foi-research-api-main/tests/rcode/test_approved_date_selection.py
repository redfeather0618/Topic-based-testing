from foi_details.dates import resolve_dates,observed_events

def c(t):return dict(text=t,snippet_id='a',page=1,start=0,end=len(t))
def events(chunks,*roles):return [{**e,'condition_note':''} for role in roles for e in observed_events(chunks,role)]

def test_distinct_complaint_and_registration_kept_without_selecting():
    chunks=[c('申請人填載民國114年6月18日提出申訴。本中心電詢相對人確認民國114年6月19日申訴立案。')]
    result=resolve_dates('R04',events(chunks,'complaint','complaint_registered'),chunks)
    assert result['fields']['申訴日期'] is None
    assert result['null_reasons']['申訴日期']=='多筆事件未選定'
    assert not result['errors']
    assert {e['event_type'] for e in result['events']}=={'complaint','complaint_registered'}

def test_coordinated_complaint_dates_both_recognized():
    chunks=[c('經本中心電詢確認，申請人分別於民國115年2月27日透過銀行局民意信箱及於民國115年3月3日透過相對人官網向相對人提出申訴，民國115年3月4日申訴立案。')]
    assert {e['raw_date'] for e in observed_events(chunks,'complaint')}=={'民國115年2月27日','民國115年3月3日'}
    result=resolve_dates('R04',events(chunks,'complaint','complaint_registered'),chunks)
    assert result['fields']['申訴日期'] is None
    assert result['null_reasons']['申訴日期']=='多筆事件未選定'
    assert not result['errors']

def test_two_replies_are_not_receipt_or_conflict():
    chunks=[c('相對人於民國115年1月5日回覆申訴處理結果。經本中心電詢相對人，相對人於民國115年1月26日再次回覆申訴處理結果。')]
    result=resolve_dates('R05',events(chunks,'business_reply','reply_received'),chunks)
    assert result['fields']['相對人回覆日期'] is None
    assert result['null_reasons']['相對人回覆日期']=='多筆事件未選定'
    assert result['null_reasons']['申請人收受處理結果日期']=='原文未載'
    assert not result['errors']

def test_incomplete_extraction_not_cleared_by_policy():
    chunks=[c('相對人於民國115年1月5日回覆申訴處理結果，相對人於民國115年1月26日再次回覆申訴處理結果。')]
    result=resolve_dates('R05',events(chunks,'business_reply')[:1],chunks)
    assert any(e.startswith('DATE_EVENT_MISSING') for e in result['errors'])

def test_explicit_same_event_conflict_remains_review():
    chunks=[c('相對人於民國115年1月5日回覆申訴處理結果。該次回覆日期記載互相矛盾，相對人於民國115年1月6日回覆申訴處理結果。')]
    result=resolve_dates('R05',events(chunks,'business_reply'),chunks)
    assert result['null_reasons']['相對人回覆日期']=='同一事件日期衝突'
    assert any('CONFLICT' in e for e in result['errors'])

def test_center_explicitly_selected_event_is_not_forced_blank():
    chunks=[c('相對人於民國115年1月5日回覆申訴處理結果，又於民國115年1月26日再次回覆申訴處理結果。本中心明確認定應以民國115年1月26日為本案申訴回覆日期。')]
    result=resolve_dates('R05',events(chunks,'business_reply'),chunks)
    assert result['fields']['相對人回覆日期']=='2026-01-26'
    assert len(result['events'])==2

def test_hypothetical_receipt_date_is_retained_but_not_actual_receipt():
    chunks=[c('假設申請人於民國115年1月5日收受申訴處理結果，則應於六十日內申請。')]
    result=resolve_dates('R05',events(chunks,'reply_received'),chunks)
    assert result['fields']['申請人收受處理結果日期'] is None
    assert result['null_reasons']['申請人收受處理結果日期']=='僅條件式日期，未證實實際事件'
    assert result['events'][0]['conditional'] is True

def test_receipt_of_submitted_application_does_not_become_submission():
    chunks=[c('申請人於民國115年4月3日提出評議申請。經本中心於115年4月10日電詢相對人，相對人表示已回覆，惟本中心於115年4月7日始收受申請人提出之評議申請，顯已逾六十日。')]
    result=resolve_dates('R05',events(chunks,'center_received'),chunks)
    observations=result['policy']['application_submitted_observations']
    assert {e['normalized_date'] for e in observations}=={'2026-04-03'}
    received=next(e for e in result['events'] if e.get('normalized_date')=='2026-04-07')
    assert received['statement_source']=='決定書記載'

def test_explicit_complaint_choice_survives_registration():
    chunks=[c('申請人於民國115年3月3日提出申訴，民國115年3月4日申訴立案。本中心明確認定應以民國115年3月3日為本案申訴日期。')]
    result=resolve_dates('R04',events(chunks,'complaint','complaint_registered'),chunks)
    assert result['fields']['申訴日期']=='2026-03-03'
    assert '申訴日期' not in result['null_reasons']

def test_concessive_receipt_dates_are_never_actual_dates():
    for prefix in ('縱認','縱使','即使'):
        chunks=[c(prefix+'申請人於民國115年1月5日收受申訴處理結果，仍已逾六十日。')]
        result=resolve_dates('R05',events(chunks,'reply_received'),chunks)
        assert result['fields']['申請人收受處理結果日期'] is None
        assert result['events'][0]['conditional'] is True

def test_unclear_relationship_between_reply_dates_remains_pending():
    chunks=[c('相對人於民國115年1月5日回覆申訴結果。申請人稱相對人於民國115年1月6日回覆申訴結果。')]
    result=resolve_dates('R05',events(chunks,'business_reply'),chunks)
    assert 'DATE_EVENT_AMBIGUOUS:business_reply' in result['errors']
    assert result['null_reasons']['相對人回覆日期']=='同類事件日期關係未明'
