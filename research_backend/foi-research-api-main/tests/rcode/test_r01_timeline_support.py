"""去識別程序時序與對抗式回指、角色及來源連續性測試。"""
import importlib
import importlib.util

import pytest


def support(text, value, phase):
    assert importlib.util.find_spec('foi_details.r01_timeline_support') is not None
    return importlib.import_module('foi_details.r01_timeline_support').timeline_support(text, value, phase)


NOTICE = '本中心通知申請人於期限內補正評議申請書尾頁簽名及具體請求標的。'
REPLY = '申請人提出補充資料，惟申請人仍未提出前開文件。'


@pytest.mark.parametrize('value', ['欠缺簽名或蓋章', '請求標的不明確'])
def test_specific_notice_is_initial_and_explicit_reference_is_remaining(value):
    assert support(NOTICE + REPLY, value, 'initial')
    assert support(NOTICE + REPLY, value, 'remaining')


@pytest.mark.parametrize('text', [
    REPLY,
    '本中心通知申請人補正相關資料。' + REPLY,
    NOTICE + '本中心再通知申請人補正，申請人仍未提出前開文件。',
    NOTICE + '申請人承諾將提出補充資料，惟仍未提出前開文件。',
    NOTICE.replace('通知申請人', '通知相對人') + REPLY,
    NOTICE + REPLY.replace('申請人提出', '相對人提出', 1),
    NOTICE + REPLY.replace('申請人仍未', '相對人仍未'),
    NOTICE + '申請人未曾提出補充資料，仍未提出前開文件。',
    NOTICE + '申請人向保險公司提出補充資料，惟申請人仍未提出前開文件。',
    NOTICE + '申請人提出補充資料，本中心另請申請人提出診斷書，惟申請人仍未提出前開文件。',
    NOTICE + '申請人提出補充資料且已補正完備，惟仍未提出前開文件。',
    '申請人主張「' + NOTICE + REPLY + '」；本中心未採其說法。',
    '前案本中心通知申請人補正評議申請書尾頁簽名。' + REPLY,
])
def test_reference_requires_same_actor_real_reply_and_unambiguous_live_antecedent(text):
    assert not support(text, '欠缺簽名或蓋章', 'remaining')


def test_later_new_defect_cannot_be_backfilled_into_initial_notice():
    text = NOTICE + '申請人提出補充資料，惟仍未提供身分證影本。'
    assert not support(text, '欠缺身分證明文件', 'initial')
    assert not support(text, '欠缺身分證明文件', 'remaining')


def test_initial_notice_after_first_response_cannot_define_original_defect():
    text = '申請人提出補充資料。' + NOTICE
    assert not support(text, '欠缺簽名或蓋章', 'initial')


def test_commercial_quotation_does_not_establish_procedural_signature():
    text = '申請人主張「合意給付同意書非本人親簽」。本中心通知申請人補正具體請求標的。'
    assert not support(text, '欠缺簽名或蓋章', 'initial')
    assert not support(text, '欠缺必要同意文件', 'initial')


def test_missing_application_does_not_also_create_missing_signature():
    text = '本中心通知申請人補正評議申請書正本。' + REPLY
    assert support(text, '欠缺評議申請書', 'initial')
    assert not support(text, '欠缺簽名或蓋章', 'initial')


def test_explicit_submitted_documents_support_only_their_cure():
    text = ('本中心通知申請人補正有本人簽名之評議申請書、委任書及身分證正反面影本。'
            '申請人雖再行提出評議申請書、委任書及身分證正反面影本，惟評議申請書仍未有本人簽名。')
    assert support(text, '欠缺身分證明文件', 'cured')
    assert support(text, '欠缺代理或授權文件', 'cured')
    assert not support(text, '欠缺簽名或蓋章', 'cured')


@pytest.mark.parametrize('reply', [
    '申請人擬提出身分證影本。',
    '申請人未提出身分證影本。',
    '相對人提出身分證影本。',
    '申請人提出其他資料。',
    '申請人表示「已提出身分證影本」，本中心未確認。',
])
def test_no_cure_from_future_negative_wrong_actor_generic_or_self_report(reply):
    text = '本中心通知申請人補正身分證影本。' + reply
    assert not support(text, '欠缺身分證明文件', 'cured')


def test_silent_final_omission_is_not_cure_or_remaining_proof():
    text = ('本中心通知申請人補正具體請求標的及身分證影本。'
            '申請人提出補充資料，惟具體請求標的仍未明確。')
    assert not support(text, '欠缺身分證明文件', 'cured')
    assert not support(text, '欠缺身分證明文件', 'remaining')


def test_conditional_agent_documents_do_not_create_actual_defect():
    text = '本中心通知申請人補正具體請求標的，如有代理人應檢附委任書。' + REPLY
    assert not support(text, '欠缺代理或授權文件', 'initial')


def test_submitted_signed_application_blocks_same_reference_for_signature():
    text = NOTICE + '申請人再行提出有本人簽名之評議申請書，惟仍未提出前開文件。'
    assert not support(text, '欠缺簽名或蓋章', 'remaining')


def test_unknown_phase_and_label_fail_closed():
    assert not support(NOTICE + REPLY, 'unknown', 'remaining')
    assert not support(NOTICE + REPLY, '欠缺簽名或蓋章', 'unknown')


def test_witness_ids_require_notice_reply_and_reference_across_chunks():
    module = importlib.import_module('foi_details.r01_timeline_support')
    chunks = [
        {'snippet_id': 'law', 'text': NOTICE, 'context_role': 'statute_template'},
        {'snippet_id': 'n', 'text': NOTICE, 'context_role': 'case_fact'},
        {'snippet_id': 'r', 'text': '申請人提出補充資料，', 'context_role': 'case_fact'},
        {'snippet_id': 'f', 'text': '惟申請人仍未提出前開文件。', 'context_role': 'case_fact'},
    ]
    offset = 0
    for c in chunks[1:]:
        c.update(page=1, start=offset, end=offset + len(c['text']))
        offset = c['end']
    assert module.timeline_witness_ids(chunks, '欠缺簽名或蓋章', 'remaining') == ['n', 'r', 'f']
    assert module.timeline_witness_ids(chunks[2:], '欠缺簽名或蓋章', 'remaining') == []
    assert module.timeline_witness_ids(chunks, '欠缺簽名或蓋章', 'initial') == ['n']


def test_evidence_spans_address_original_text_with_whitespace_and_page_furniture():
    module = importlib.import_module('foi_details.r01_timeline_support')
    text = NOTICE + '\n-第2頁，共2頁-\n' + '申請人提出補充資料，\n惟申請人仍未提出前開文件。'
    spans = module.timeline_evidence(text, '欠缺簽名或蓋章', 'remaining')
    assert len(spans) == 3
    assert text[spans[0][0]:spans[0][1]] == NOTICE[:-1]
    assert '申請人提出補充資料' in text[spans[1][0]:spans[1][1]]
    assert text[spans[2][0]:spans[2][1]] == '惟申請人仍未提出前開文件'


def test_intervening_distinct_document_prevents_stale_reference():
    text = NOTICE + '申請人提出補充資料，另提及委任書，惟申請人仍未提出前開文件。'
    assert not support(text, '欠缺簽名或蓋章', 'remaining')


def test_document_mentioned_outside_submission_is_not_cured():
    text = '本中心通知申請人補正委任書。申請人提出補充資料，另提及委任書應無必要。'
    assert not support(text, '欠缺代理或授權文件', 'cured')


@pytest.mark.parametrize('notice', [
    '本中心未通知申請人補正身分證影本。',
    '倘本中心通知申請人補正身分證影本。',
    '申請人主張本中心通知申請人補正身分證影本。',
    '相對人稱本中心通知申請人補正身分證影本。',
])
def test_notice_must_be_actual_center_procedural_act(notice):
    assert not support(notice + REPLY, '欠缺身分證明文件', 'initial')


@pytest.mark.parametrize('reply', [
    '申請人提出補充資料說明身分證影本無須提供。',
    '申請人提出補充資料中主張身分證影本無須提供。',
])
def test_mention_inside_supplementary_argument_does_not_cure(reply):
    text = '本中心通知申請人補正身分證影本。' + reply
    assert not support(text, '欠缺身分證明文件', 'cured')


@pytest.mark.parametrize('page,start', [(1, 999), (3, 0), (1, 0)])
def test_witness_ids_fail_closed_on_source_gap_or_reversed_offsets(page, start):
    module = importlib.import_module('foi_details.r01_timeline_support')
    chunks = [
        dict(snippet_id='n', text=NOTICE, page=1, start=0, end=len(NOTICE)),
        dict(snippet_id='r', text=REPLY, page=page, start=start, end=start + len(REPLY)),
    ]
    assert module.timeline_witness_ids(chunks, '欠缺簽名或蓋章', 'remaining') == []


def test_witness_ids_include_intervening_source_even_without_matched_words():
    module = importlib.import_module('foi_details.r01_timeline_support')
    chunks, offset = [], 0
    for sid, text in [('n', NOTICE), ('middle', '該函經郵件送達。'), ('r', REPLY)]:
        chunks.append(dict(snippet_id=sid, text=text, page=1, start=offset, end=offset + len(text)))
        offset += len(text)
    assert module.timeline_witness_ids(chunks, '欠缺簽名或蓋章', 'remaining') == ['n', 'middle', 'r']


def test_specific_notice_carries_to_explicit_complete_nonresponse():
    text = '本中心通知申請人補正委任書。申請人逾期未向本中心補正資料，本中心致電未獲接聽。'
    assert support(text, '欠缺代理或授權文件', 'remaining')


@pytest.mark.parametrize('ending', [
    '本中心通知申請人補正資料。',
    '相對人逾期未向本中心補正資料。',
    '申請人提出補充資料，逾期未再補正。',
])
def test_no_complete_nonresponse_inference_from_notice_wrongactor_or_real_reply(ending):
    assert not support('本中心通知申請人補正委任書。' + ending, '欠缺代理或授權文件', 'remaining')


def test_phone_response_with_explicit_no_more_materials_retains_requested_materials():
    text = ('本中心通知申請人補正具體請求標的及相關佐證資料。'
            '經申請人於某日本中心致電通話過程表示請求事項仍為原說，無資料要再提出。')
    assert support(text, '欠缺其他必要佐證資料', 'remaining')


@pytest.mark.parametrize('text', [
    '本中心通知申請人補正具體請求標的。經申請人於某日本中心致電通話過程表示無資料要再提出。',
    '本中心通知申請人補正相關佐證資料。相對人致電表示無資料要再提出。',
    '本中心通知申請人補正相關佐證資料。本中心致電未接聽。',
])
def test_phone_material_reference_requires_notice_and_actual_applicant_response(text):
    assert not support(text, '欠缺其他必要佐證資料', 'remaining')


def test_repeat_supply_notice_and_same_signed_application_consent_link():
    text = ('評議申請書尾頁為本中心蒐集利用個資之重要文件，尚無法確切得知申請人是否同意本中心使用其個資。'
            '本中心通知申請人再行提供有申請人簽名之評議申請書、身分證影本。'
            '申請人再行提供補件資料，惟仍未提供有申請人簽名之評議申請書及身分證影本。')
    assert support(text, '欠缺身分證明文件', 'initial')
    assert support(text, '欠缺必要同意文件', 'remaining')
    assert not support(text.split('本中心通知')[1], '欠缺必要同意文件', 'remaining')


def test_specific_missing_material_after_actual_explanation_matches_initial_notice():
    text = ('本中心通知申請人補正說明爭議之保單、本件爭議之事實經過、緣由及請求依據等相關資料。'
            '申請人雖於某日補正說明，然關於本件爭議之事實，均未見申請人詳為陳述及提供相關佐證資料。')
    assert support(text, '欠缺其他必要佐證資料', 'initial')
    assert support(text, '欠缺其他必要佐證資料', 'remaining')


def test_older_reference_is_not_final_after_later_actual_submission():
    text = NOTICE + REPLY + '申請人再行提出有本人簽名之評議申請書。'
    assert not support(text, '欠缺簽名或蓋章', 'remaining')


def test_older_reference_does_not_prove_final_after_later_unspecified_reply():
    text = NOTICE + REPLY + '申請人再行提出補充資料。'
    assert not support(text, '欠缺簽名或蓋章', 'remaining')


def test_quoted_request_does_not_truncate_actual_phone_response():
    text = ('本中心通知申請人補正具體請求標的及相關佐證資料，復經申請人於某日本中心致電通話過程'
            '表示請求事項即為「給我交代」，無其他請求事項且無資料要再提出。')
    assert support(text, '欠缺其他必要佐證資料', 'remaining')


def test_related_corroboration_can_omit_material_noun():
    text = ('本中心通知申請人補正相關佐證資料。申請人雖於某日補正說明，'
            '然關於本件爭議事實，均未見申請人詳為陳述及提供相關佐證。')
    assert support(text, '欠缺其他必要佐證資料', 'remaining')


def test_consent_dependency_accepts_application_possessive_tail():
    text = ('評議申請書之尾頁為本中心蒐集利用個資之重要文件，故本中心尚無法確切得知申請人是否同意本中心使用其個資。'
            '本中心通知申請人再行提供有申請人簽名之評議申請書。'
            '申請人再行提供補件資料，惟仍未提供有申請人簽名之評議申請書。')
    assert support(text, '欠缺必要同意文件', 'remaining')
