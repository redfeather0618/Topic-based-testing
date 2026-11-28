"""混合法條／個案段落、同義表述與補正時序的去識別化回歸。"""
import pytest
from foi_details.procedures import chunks_for,scenario_witness_ids,r01_initial_view,r01_remaining_view

def chunks(text):
    return chunks_for({'sections':[{'kind':'reasons','spans':[{'page':1,'start':10,'end':10+len(text),'text':text}]}]})

@pytest.mark.parametrize('fact',[
 '本件申請人提出評議申請，並提出補正資料。相對人實非保險契約之當事人，自無給付本件保險金之義務。',
 '三、本件申請人於民國某年提出評議申請，然請求標的仍不明確。',
 '經查，細繹本件請求標的，申請人係向相對人請求保險金。',
 '查甲○○君生前已指定遺囑執行人，申請人未以該代理人身分提出本件申請。',
])
def test_mixed_legal_paragraph_exposes_current_facts_with_original_coordinates(fact):
    law='二、次按「本法所稱保險人，指經營保險事業之各種組織。」保險法定有明文。'
    text=law+fact;cs=chunks(text)
    visible=''.join(c['text'] for c in cs if c['context_role']=='case_fact')
    assert visible==fact
    assert ''.join(c['text'] for c in cs)==text
    assert all(text[c['start']-10:c['end']-10]==c['text'] for c in cs)

def test_quoted_or_hypothetical_case_phrase_does_not_turn_law_into_facts():
    text='一、按「本件申請人提出評議申請」僅為法條說明之示例。如本件申請人未先申訴，應依規定辦理。'
    assert all(c['context_role']=='statute_template' for c in chunks(text))

@pytest.mark.parametrize('text',[
 '經查，相對人雖為金融服務業，然與申請人間尚無商品或服務關係，非屬金融消費爭議。',
 '經查，申請人與相對人就系爭保單無任何契約上關係，未接受相對人之商品或服務。',
])
def test_current_no_service_equivalent_wording_is_retrievable(text):
    assert scenario_witness_ids(chunks(text),'與本案相對人間無金融商品或服務關係')

def test_applicant_not_insured_is_not_the_opponent_role():
    cs=chunks('經查，申請人並非系爭保單之被保險人，是申請人提出本件評議申請，核有當事人不適格之情事。')
    assert scenario_witness_ids(cs,'申請人不是該項請求的權利主體')
    assert not scenario_witness_ids(cs,'相對人不是該項爭議的適格對象')

def test_initial_and_final_views_follow_actual_replies():
    initial='申請人未提出身分證明文件，本中心通知補正。'
    first='本中心於某月收受申請人之補正資料，仍欠身分證明。'
    last='嗣申請人於某日再次提出補充資料，惟請求標的仍不明確。'
    text=initial+first+last
    assert r01_initial_view(text)==initial
    assert r01_remaining_view(text)==last

def test_no_consumer_relationship_does_not_mean_opponent_is_not_financial_company():
    cs=chunks('經查，申請人並非受益人。申請人與相對人間之關係，即非屬金融消費者與金融服務業間因商品或服務所生之民事爭議。')
    assert not scenario_witness_ids(cs,'相對人不是該項爭議的適格對象')

@pytest.mark.parametrize('text',[
 '經查，相對人實非保險契約之當事人，自無於保險事故發生時給付保險金之義務。',
 '然查，相對人某租賃有限公司核非主管機關公告之金融服務業，自非金保法所稱之金融服務業。',
])
def test_opponent_qualification_requires_its_own_actual_finding(text):
    assert scenario_witness_ids(chunks(text),'相對人不是該項爭議的適格對象')

def test_promised_or_missing_reply_is_not_a_correction_event():
    for text in ('本中心通知申請人於某日提出補正資料，申請人尚未補正。','迄未經申請人提出補正資料。'):
        assert r01_initial_view(text)==text

@pytest.mark.parametrize('text',[
 '實難認申請人之請求標的屬明確一定、具體合法及適於強制執行。',
 '仍無從知悉申請人具體請求之事項為何。',
 '請求標的非具體明確，是本中心實難認其請求標的屬明確一定。',
])
def test_final_indefinite_request_is_observed_after_real_reply(text):
    import re
    from foi_details.procedures import PATTERNS
    assert re.search(PATTERNS['請求標的不明確'],text)

def test_closing_formula_alone_does_not_support_a_case_reason():
    from foi_details.pipeline import validate_proposal
    from foi_details.tasks import empty_proposal
    raw=empty_proposal('R02');cs=chunks('三、依金保法第24條第2項規定，決定如主文。');sid=cs[0]['snippet_id']
    raw['field_selections']['判斷理由']=[sid]
    assert 'CLOSING_ONLY_EVIDENCE:判斷理由' in validate_proposal('R02',raw,cs)[2]

@pytest.mark.parametrize('text',[
 '申請人主張本件為內部行政事項。經查，本件非屬內部行政事項。',
 '前案認定本件為內部行政事項。經查，本案並非內部行政事項。',
 '前案本中心認定本件為內部行政事項。經查，本案並非內部行政事項。',
 '前案理由記載：經查，本件為內部行政事項。經查，本案並非內部行政事項。',
])
def test_r02_claim_or_prior_plus_negative_finding_is_not_current_support(text):
    assert not scenario_witness_ids(chunks(text),'內部行政、經營管理或人事事項')

def test_r02_negative_other_scope_does_not_erase_current_positive_scope():
    cs=chunks('經查，甲部分非屬內部行政事項；另就乙部分，核其性質屬內部行政事項，非屬金融消費爭議。')
    assert scenario_witness_ids(cs,'內部行政、經營管理或人事事項')

def test_prior_calling_its_own_case_this_case_does_not_become_current_role():
    cs=chunks('前案認定本件申請人並非被保險人；經查，本案申請人已為受益人，得請求保險金。')
    assert not scenario_witness_ids(cs,'申請人不是該項請求的權利主體')

def test_center_evaluation_after_a_named_claim_scope_is_not_hidden_as_claim():
    cs=chunks('就申請人主張相對人未落實管理措施部分，此實涉相對人內部行政事項，非屬金融消費爭議。')
    assert scenario_witness_ids(cs,'內部行政、經營管理或人事事項')


def test_claim_scope_word_alone_does_not_end_a_unilateral_allegation():
    cs=chunks('申請人主張相對人管理措施部分，此實涉相對人內部行政事項。經查，本案並非內部行政事項。')
    assert not scenario_witness_ids(cs,'內部行政、經營管理或人事事項')
