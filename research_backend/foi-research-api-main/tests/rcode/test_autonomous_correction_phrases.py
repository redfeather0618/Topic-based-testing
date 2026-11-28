"""去識別事件紅綠案例；不使用案件編號或正式資料答案。"""
import re

import pytest

from foi_details.correction_phrases import additional_response_matches


NOTICE = '本中心以書函通知申請人補正具體請求標的及相關文件。'


@pytest.mark.parametrize('event', [
    '本中心嗣於某日收受申請人所補正資料，然請求仍不明。',
    '本中心收受申請人補件資料，惟仍未載明金額。',
    '本中心於某日收受申請人之評議申請書及身分證明文件。',
    '本中心雖於某日收受以申請人名義提出之評議申請書。',
    '申請人分別於某日及次日向本中心補充資料。',
    '申請人雖有提出經其及代理人簽名之評議申請書及身分證影本。',
    '後經申請人補正(本中心於某日收文)，惟其內容仍不明。',
    '申請人雖於某日（本中心收文日）補正說明。',
    '嗣因申請人僅提出病歷資料而未敘明請求。',
    '後申請人再行提供補件資料，惟仍欠簽名。',
    '申請人僅提出欲匯款之帳戶資料與存證信函等補正資料。',
    '申請人於某日再出具公證機關出具之認證繕本影本。',
    '雖於某日補正資料中表明仍要求續保。',
    '經本中心細繹申請人於評議申請書及歷次補正資料中所提出之事實。',
    '後申請人於某日致電本中心，表示本件之請求標的仍是要求相對人提供規範。',
    '申請人於電話中表明不清楚具體請求標的為何。',
    '申請人於某日本中心致電通話過程表示請求事項即為返還損失，無其他請求事項。',
    '申請人於某日致電本中心，表明欲請求事項為手術理賠，惟不確定理賠金額。',
    '本中心復於某日致電申請人通知補正，經其表示略以：相對人應賠償損害，賠償金額請委員判斷。',
    '申請人固於期限內將補正文件寄回本中心。',
    '申請人提出回覆意見書，仍未具體敘明請求。',
    '申請人之代理人提出一紙說明，仍僅要求調查。',
])
def test_actual_response_event_returns_original_match(event):
    text = NOTICE + event
    matches = additional_response_matches(text)
    assert matches
    assert all(isinstance(m, re.Match) for m in matches)
    assert all(text[m.start():m.end()] == m.group() for m in matches)
    assert all(m.start() >= len(NOTICE) for m in matches)


@pytest.mark.parametrize('text', [
    '本中心收受申請人之評議申請書及身分證明文件，爰受理申請。',
    '申請人提出經其及代理人簽名之評議申請書，提出本件申請。',
    '本中心通知申請人提出回覆意見書及補件資料。',
    '本中心函請申請人於十日內補正說明。',
    '本中心要求申請人將補正文件寄回本中心。',
    NOTICE + '申請人將於某日向本中心補充資料。',
    NOTICE + '申請人承諾於某日提出補件資料。',
    NOTICE + '申請人未曾提出回覆意見書。',
    NOTICE + '本中心尚未收受申請人所補正資料。',
    NOTICE + '申請人表示不再補正任何資料。',
    NOTICE + '申請人致電本中心詢問補正事宜，並無具體回應。',
    NOTICE + '申請人致電本中心表示無補正意願，不再提出請求內容。',
    NOTICE + '申請人僅向保險公司提出病歷資料以申請理賠。',
    NOTICE + '申請人向相對人提供補件資料。',
    '前案本中心收受申請人所補正資料。本案尚未補正。',
    '前案通知補正。申請人於前案提出回覆意見書。本案未提供補正資料。',
    NOTICE + '若申請人提出補件資料，本中心將予審酌。',
    NOTICE + '相對人收受申請人補件資料後仍拒賠。',
    NOTICE + '申請人表示將提供補件資料，但尚未寄出。',
])
def test_notice_initial_application_insurer_future_and_negation_are_not_events(text):
    assert additional_response_matches(text) == []


def test_recovery_after_explicit_current_case_boundary():
    text = '前案申請人提出補正資料。惟本案本中心通知申請人補正文件。申請人向本中心補充資料。'
    assert additional_response_matches(text)


def test_refusal_does_not_erase_a_prior_real_submission():
    text = NOTICE + '申請人提供補件資料，後表示不再補正任何資料。'
    assert additional_response_matches(text)

@pytest.mark.parametrize('text', [
    '本中心通知申請人補正文件。申請人於某日再出具公證機關出具之「證明」影本，認證律師身分。',
    '本中心通知申請人再行提供有申請人簽名之評議申請書。後申請人再行提供補件資料。',
    '本中心電話聯繫申請人之受任人補正繼承系統表。雖於某日補正資料中表明仍要求續保。',
    NOTICE + '本中心收受申請人補正委任書、申請人及代理人之身分證正反面影本。',
    NOTICE + '本中心以電話向申請人說明補正事宜，惟申請人陳稱「不知如何聯結主張，同意以現有資料送評議，重點就是本金沒拿回來」等語。',
    NOTICE + '本中心接獲申請人來電詢問，經本中心於電話中說明補正事宜，然申請人略稱「請中心以電話錄音記載其請求標的為請求保險公司給付利息」。',
])
def test_other_observed_document_or_telephone_response_forms(text):
    assert additional_response_matches(text)


@pytest.mark.parametrize('text', [
    NOTICE + '申請人略稱「不願續行評議，亦不再補正任何資料」。',
    NOTICE + '申請人陳稱「無補正意願，請不要再打電話」。',
    NOTICE + '申請人於某日再出具理賠資料給相對人保險公司。',
    '本中心電話聯繫申請人之受任人補正繼承系統表，惟尚未補正。',
])
def test_new_forms_preserve_refusal_and_insurer_exclusions(text):
    assert additional_response_matches(text) == []

@pytest.mark.parametrize('event', [
    '申請人致電本中心，表示請求事項為不再補件，亦不願續行。',
    '申請人略稱「並非請中心以電話錄音記載其請求標的，而是不再補件」。',
])
def test_phone_claim_prefix_does_not_turn_explicit_refusal_into_response(event):
    assert additional_response_matches(NOTICE + event) == []
