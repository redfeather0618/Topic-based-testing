"""日期角色僅在可證明的跨頁接續與同一評議收文重述下消歧。"""
import copy

import pytest

from foi_details.dates import incomplete_events, observed_events, resolve_dates


def chunk(text, page=1, start=0):
    return dict(snippet_id=f'p{page}-{start}', page=page, start=start,
                end=start + len(text), text=text)


FURNITURE = '\n申  請  人 ○○○ 住詳卷\n相  對  人 ○○○金融股份有限公\n司\n設詳卷\n法定代理人 ○○○ 住同上\n'
INTRO = '本件申請人於民國（下同）112年10月6日向本中心提出評議申請書（本中心於10月7日收文）。'
TAIL = '又縱認申請人於112年6月間曾以電話向相對人申訴，惟本中心於112年10月7日始收受申請人提'


def source(furniture=FURNITURE, page_header='2\n', next_start=0, next_page=2):
    return [chunk(INTRO + TAIL + furniture),
            chunk(page_header + '出之評議申請，已逾法定期限。', next_page, next_start)]


def event():
    return dict(event_type='center_received', raw_date='112年10月7日', snippet_id='p1-0')


def test_center_receipt_crosses_only_verified_furniture_without_changing_source():
    cs = source()
    before = copy.deepcopy(cs)
    result = resolve_dates('R05', [event()], cs)
    assert result['fields']['評議中心收文日期'] == '2023-10-07'
    assert result['errors'] == []
    assert cs == before
    span = result['events'][0]['source']
    assert cs[0]['text'][span['start']:span['end']] == span['quote'] == '112年10月7日'
    assert result['fields']['金融服務業收受申訴日期'] is None
    assert result['fields']['可確認相隔日數'] is None
    assert any(e['raw_date'] == '112年6月' for e in incomplete_events(cs))
    assert observed_events(cs, 'center_received') == [event()]


@pytest.mark.parametrize('change', [
    {'furniture': ''},
    {'furniture': '\n不明缺漏\n'},
    {'page_header': ''},
    {'page_header': '3\n'},
    {'next_start': 20},
    {'next_page': 3},
])
def test_unknown_page_gaps_cannot_create_receipt_role(change):
    result = resolve_dates('R05', [event()], source(**change))
    assert result['fields']['評議中心收文日期'] is None
    assert 'DATE_EVENT_ROLE_MISMATCH:center_received' in result['errors']


def test_full_restatement_resolves_parenthetical_year_omission():
    cs = [chunk(INTRO + '經查，本中心於112年10月7日始收受申請人提出之評議申請。')]
    result = resolve_dates('R05', [event()], cs)
    assert result['fields']['評議中心收文日期'] == '2023-10-07'
    assert result['errors'] == []


@pytest.mark.parametrize('restatement', [
    '經查，本中心於113年10月7日始收受申請人提出之評議申請。',
    '另案本中心於112年10月7日始收受申請人提出之評議申請。',
    '經查，申請人於112年10月7日收受申訴處理結果。',
    '另次申請，本中心於112年10月7日始收受申請人提出之評議申請。',
])
def test_month_day_match_does_not_prove_same_receipt_event(restatement):
    cs = [chunk(INTRO + restatement)]
    assert any(e['event_type'] == 'center_received' and e['raw_date'] == '10月7日'
               for e in incomplete_events(cs))


def test_restatement_across_unobserved_same_page_gap_does_not_resolve_year():
    cs = [chunk(INTRO), chunk('本中心於112年10月7日始收受申請人提出之評議申請。', start=len(INTRO) + 1)]
    assert any(e['event_type'] == 'center_received' for e in incomplete_events(cs))


def test_party_block_before_known_same_page_gap_is_not_a_page_boundary():
    cs = source()
    cs.append(chunk('另一段未連接的實體內容。', start=cs[0]['end'] + 10))
    result = resolve_dates('R05', [event()], cs)
    assert result['fields']['評議中心收文日期'] is None
    assert 'DATE_EVENT_ROLE_MISMATCH:center_received' in result['errors']


def test_case_number_and_month_never_supply_a_day_or_calendar_year():
    cs = [chunk('112年評字第000001號。本中心於10月7日收文；申請人於112年6月提出申訴。')]
    assert {e['raw_date'] for e in incomplete_events(cs)} == {'10月7日', '112年6月'}
