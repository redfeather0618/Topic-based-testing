"""相對日期及補正收件不可冒充明確的評議日期。"""
from foi_details.dates import resolve_dates,observed_events,roles_at,compact,DATE_RE


def chunk(text):
    return {'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text}


def test_previous_week_anchor_is_not_exact_complaint_date():
    c=chunk('申請人於民國111年11月15日之前一週寄申訴函。')
    result=resolve_dates('R04',[{'event_type':'complaint','raw_date':'111年11月15日','snippet_id':'p1-0'}],[c])
    assert result['fields']['申訴日期'] is None
    assert 'DATE_RELATIVE_REFERENCE_UNKNOWN:complaint' in result['errors']
    assert not observed_events([c],'complaint')


def test_supplement_receipt_is_not_initial_application_receipt():
    text=compact('本中心於民國114年7月29日收受申請人提出之評議補正資料。')
    m=next(DATE_RE.finditer(text))
    assert 'center_received' not in roles_at(text,m.start(),m.end())


def test_actual_application_receipt_still_recognized():
    text=compact('本中心於民國114年7月8日收受申請人提出之評議申請書。')
    m=next(DATE_RE.finditer(text))
    assert 'center_received' in roles_at(text,m.start(),m.end())


def test_parenthesized_supplement_receipt_is_not_application_receipt():
    text=compact('雖申請人提出補正資料（本中心於114年7月29日收文），惟仍未明確。')
    m=next(DATE_RE.finditer(text))
    assert 'center_received' not in roles_at(text,m.start(),m.end())


def test_supplement_variants_are_not_application_receipts():
    for source in ('申請人提出補充資料（本中心於114年7月29日收文）', '經申請人補正（本中心於114年7月29日收文）'):
        text=compact(source);m=next(DATE_RE.finditer(text))
        assert 'center_received' not in roles_at(text,m.start(),m.end())


def test_other_relative_date_quantifiers_stay_unknown():
    for suffix in ('前約一週','前十日','之後約兩週','前大約兩個月','前半個月','之前'):
        c=chunk('申請人於民國111年11月15日'+suffix+'寄申訴函。')
        result=resolve_dates('R04',[{'event_type':'complaint','raw_date':'111年11月15日','snippet_id':'p1-0'}],[c])
        assert result['fields']['申訴日期'] is None
        assert 'DATE_RELATIVE_REFERENCE_UNKNOWN:complaint' in result['errors']
        assert not observed_events([c],'complaint')


def test_post_date_receipt_parenthesis_identifies_supplement():
    text=compact('本中心於114年7月29日收文（申請人提出補正資料）。');m=next(DATE_RE.finditer(text))
    assert 'center_received' not in roles_at(text,m.start(),m.end())


def test_center_explicitly_identifies_complaint_receipt_in_parenthesis():
    text=compact('相對人應於收受申訴之日（即民國112年12月1日）起30日內處理。');m=next(DATE_RE.finditer(text))
    assert 'complaint_received' in roles_at(text,m.start(),m.end())
