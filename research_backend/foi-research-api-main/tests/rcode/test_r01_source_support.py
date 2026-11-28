"""去識別來源鏈正反例，不使用案號或正式輸出作為測試資料。"""
import pytest

from foi_details.r01_source_support import (
    supports_defect, correction_support, source_witness_chains, source_witness_ids,
)

D05 = '欠缺身分證明文件'
D07 = '欠缺代理或授權文件'
D08 = '欠缺其他必要佐證資料'
D09 = '其他程式缺失'


@pytest.mark.parametrize('label,text', [
    (D05, '本中心函請申請人於期限內補正具體請求標的、委任書及受任人身分證正反面影本，惟逾期仍未補正。'),
    (D05, '本中心曉諭申請人補正具體請求標的及身分證正反面影本。'),
    (D05, '本中心通知申請人補正原始全戶戶籍謄本及繼承系統表，申請人迄未補正。'),
    (D07, '本中心通知申請人補正委任書及受任人身分證正反面影本，嗣申請人未補正。'),
    (D07, '本件尚缺法定代理人關係證明文件，本中心通知申請人補正前開文件。'),
    (D08, '本中心通知申請人補正清算程序完結之相關佐證資料。嗣申請人提出補正資料，仍無聲報清算完結之法院文件，尚難判斷其法人格存續與否，故申請不合程式。'),
    (D09, '本件評議申請書之申請人欄記載母親，非以被保險人為申請人。本中心通知補正以被保險人為申請人之評議申請書，惟逾期仍未補正，故申請不合程式。'),
    (D09, '申請人已填具評議申請書。本中心請申請人補正以系爭保單受益人為評議之申請人及經申請人簽名或蓋章之評議申請書，申請人迄未補正，故申請評議不合程式。'),
    (D09, '本件評議申請書中申請人之欄位載有個人而非法人名義。本中心書函通知申請人於期限內確認本件申請人為何人，迄今仍未補正，故申請不合程式。'),
    (D09, '申請人前提出評議申請。本中心通知申請人補正全體繼承人為申請人，申請人迄未補正，故申請不合程式。'),
    (D09, '申請人已線上填具評議申請書。本中心電話聯繫申請人之受任人補正申請人欄位需填寫全體繼承人姓名，仍未提出全體繼承人之評議申請書，故申請不合程式。'),
    (D09, '申請人已提出評議申請書。本中心通知應由全體繼承人補正填具評議申請書為承受之聲明，迄今未收到補正資料，依金融消費者保護法第24條第2項第1款規定不予受理。'),
])
def test_supported_current_procedural_chain(label, text):
    assert supports_defect(label, text)


@pytest.mark.parametrize('label,text', [
    (D05, '本中心依申請人身分證所載地址再次寄函，惟仍未提出具體請求。'),
    (D05, '申請人主張保險公司要求身分證影本，並認為其申請不合程式。'),
    (D05, '前案本中心通知補正身分證，迄未補正。本件僅請求標的不明。'),
    (D05, '如有代理人，應提出委任書及身分證影本。'),
    (D07, '如需委任代理人，請提出委任書。'),
    (D07, '申請人主張銀行辦理交易時欠缺委任書。'),
    (D08, '本中心通知補正具體請求並提出相關佐證資料，逾期未補正，請求不明，故申請不合程式。'),
    (D08, '本中心通知補正病歷，未提出病歷證明住院必要性，故申請不合程式。'),
    (D09, '經查母親不是保險金權利人，故當事人不適格。'),
    (D09, '本中心通知補正身分證，未補正，故申請不合程式。'),
    (D09, '申請書未簽名，本中心通知補正，迄未補正，故申請不合程式。'),
    (D09, '本件申請人未提出評議申請書。本中心請補正以受益人為申請人之評議申請書，迄未補正，故申請不合程式。'),
    (D05, '本件未提出具體請求，但已提出身分證影本。'),
])
def test_no_support_from_address_merits_optional_or_other_code(label, text):
    assert not supports_defect(label, text)


def test_final_identity_not_inferred_from_initial_notice_after_response():
    text = '本中心通知補正具體請求及身分證影本。嗣申請人提出補充資料，僅補充事實，請求仍不明。'
    assert supports_defect(D05, text, stage='initial')
    assert not supports_defect(D05, text, stage='remaining')


def test_final_identity_explicitly_still_missing():
    text = '本中心通知補正身分證影本。嗣申請人提出補充資料，惟仍未提出身分證正反面影本。'
    assert supports_defect(D05, text, stage='remaining')


def test_no_response_propagates_noticed_identity_to_remaining():
    text = '本中心函請補正身分證正反面影本，惟逾期仍未補正。'
    assert supports_defect(D05, text, stage='remaining')


def test_post_application_death_not_initial_defect():
    text = '申請人已提出評議申請書，嗣於提起評議後死亡。本中心通知全體繼承人補正填具評議申請書為承受之聲明，迄未收到補正資料，故申請不合程式。'
    assert not supports_defect(D09, text, stage='initial')
    assert supports_defect(D09, text, stage='remaining')


@pytest.mark.parametrize('text,expected', [
    ('本中心通知補正，函文招領逾期退回，電話未獲接聽。', False),
    ('本中心通知補正，惟申請人逾期仍未補正。', True),
    ('本中心通知補正，申請人表示不再提供相關資料。', True),
    ('本中心通知補正，申請人提出補充資料後表示不再提供資料。', False),
    ('前案通知補正，逾期未補正。本件未記載補正經過。', False),
])
def test_correction_none_requires_explicit_current_no_substantive_reply(text, expected):
    assert correction_support(text)['explicit_no_correction'] is expected


def test_invalid_stage_rejected():
    with pytest.raises(ValueError):
        supports_defect(D05, '', stage='final_guess')


def chunk(sid, text, start=0, page=1, role='case_fact'):
    return dict(snippet_id=sid, text=text, page=page, start=start,
                end=start + len(text), context_role=role)


def test_full_selected_chain_required_across_split_notice():
    left = chunk('a', '本中心通知申請人補正委任書及受任人')
    right = chunk('b', '身分證正反面影本，惟逾期仍未補正。', left['end'])
    assert source_witness_chains([left, right], D05) == [('a', 'b')]
    assert source_witness_ids([left, right], D05) == ['a', 'b']
    assert not source_witness_chains([left], D05)
    assert not source_witness_chains([right], D05)


@pytest.mark.parametrize('boundary', ['gap', 'template', 'page_gap'])
def test_discontinuous_source_is_not_a_chain(boundary):
    left = chunk('a', '本中心通知申請人補正委任書及受任人')
    right = chunk('b', '身分證正反面影本，惟逾期仍未補正。', left['end'])
    if boundary == 'gap':
        right['start'] += 10
    elif boundary == 'page_gap':
        right.update(page=3, start=0)
    middle = [chunk('legal', '法條', left['end'], role='statute_template')] if boundary == 'template' else []
    assert not source_witness_chains([left, *middle, right], D05)


def test_final_named_party_chain_keeps_initial_requirement_after_response():
    left = chunk('a', '本件申請人已提出評議申請書。本中心通知補正以被保險人為申請人之評議申請書。')
    right = chunk('b', '嗣申請人提出補正資料，惟仍未提出以被保險人為申請人之評議申請書，故申請不合程式。', left['end'])
    assert source_witness_chains([left, right], D09, stage='remaining') == [('a', 'b')]


def test_unrelated_final_response_does_not_establish_named_party_residual():
    text = '本件申請人提出評議申請書。本中心通知補正以受益人為申請人之評議申請書。嗣申請人提出補正資料，惟仍未補正具體請求，故申請不合程式。'
    assert not supports_defect(D09, text, stage='remaining')


def test_stage_chain_cannot_discard_new_death_boundary():
    a = chunk('a', '申請人已提出評議申請書，嗣於提起評議後死亡。')
    b = chunk('b', '本件申請人之家屬經本中心通知全體繼承人補正填具評議申請書為承受之聲明，迄未收到補正資料，故申請不合程式。', a['end'])
    assert not source_witness_chains([a, b], D09, stage='initial')
    assert source_witness_chains([a, b], D09, stage='remaining') == [('a', 'b')]
