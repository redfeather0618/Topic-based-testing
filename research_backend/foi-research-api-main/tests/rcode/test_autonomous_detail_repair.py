"""原文句型與模型契約回歸；不增加程序情境或代替人工簽核。"""
import re
import pytest
from foi_details.procedures import PATTERNS,r01_fact_view,scenario_witness_ids


def chunks(text):
    return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]


def test_executable_request_is_not_court_enforcement_dispute():
    assert not scenario_witness_ids(chunks('申請人未提出具體、明確且適於強制執行之請求標的。'),'法院強制執行程序或結果爭議')
    assert scenario_witness_ids(chunks('申請人不服法院強制執行之結果，請求撤回執行聲請。'),'法院強制執行程序或結果爭議')


def test_consumer_card_authorization_claim_is_not_procedural_agency_defect():
    text='申請人請求標的記載：「業者未提供授權文件，且未取得本人同意書。」惟其請求標的不明確，本中心通知補正。'
    assert not re.search(PATTERNS['欠缺代理或授權文件'],r01_fact_view(text))
    assert not re.search(PATTERNS['欠缺必要同意文件'],r01_fact_view(text))


def test_quoted_procedural_document_title_keeps_explicit_defect():
    text='申請人未提出「評議申請書」，本中心通知補正後仍未補正。'
    assert re.search(PATTERNS['欠缺評議申請書'],r01_fact_view(text))


def test_explicit_internal_matter_and_lack_of_claim_right_are_existing_categories():
    assert scenario_witness_ids(chunks('經查，風險評估分數調配實屬相對人依相關法規所辦理之內部事項，非屬金融消費爭議。'),'內部行政、經營管理或人事事項')
    assert scenario_witness_ids(chunks('從而，申請人已不具有養子女身分，非屬適格之請求權人。'),'申請人不是該項請求的權利主體')


def test_center_adopted_quoted_category_is_retrievable_but_bare_claim_is_not():
    label='債務協商程序範圍'
    assert scenario_witness_ids(chunks('經查，本件核其性質，實屬前揭評議程序辦法所稱之「債務協商」。'),label)
    assert not scenario_witness_ids(chunks('申請人主張本件實屬「債務協商」，本中心尚未調查其主張。'),label)


def test_r07_model_result_is_limited_to_formal_enum():
    from foi_details.provider import OllamaProvider
    import foi_details.provider as module
    from unittest.mock import patch
    from contextlib import contextmanager
    import json
    requests=[]
    @contextmanager
    def fake(req,**kw):
        class Response:
            def read(self,*a):return b'{"models":[]}' if isinstance(req,str) else b'{"message":{"content":"{}"},"done":true}'
        if not isinstance(req,str):requests.append(json.loads(req.data))
        yield Response()
    with patch.object(module,'urlopen',fake):OllamaProvider(max_attempts=1)('R07',chunks('前案嗣因申請人表示不同意而評議不成立。'),{'rows':[],'title':'R07'})
    spec=requests[0]['format']['properties']['fields']['properties']['前案終結情形']
    assert '明示拒絕而不成立' in spec.get('enum',[])
    assert '未表示接受而不成立' in spec.get('enum',[])


def test_missing_summary_can_use_only_current_unambiguous_literal_request():
    from foi_cases.policy import summary_options,current_summary_options
    cs=chunks('本件申請人主張向相對人申請學生保險失能保險金，認符合第3級，相對人僅按7級理賠。')
    opts=current_summary_options(cs)
    assert len(opts)==1 and '申請學生保險失能保險金' in opts[0]['text']
    assert opts[0]['text'] in cs[0]['text']
    assert not current_summary_options(chunks('前案申請人請求返還保費，業已和解。本案尚無具體請求資料。'))


def test_long_claim_is_not_truncated_into_a_summary():
    from foi_cases.policy import summary_options
    cs=chunks('本件申請人主張向相對人申請保險金'+('相關背景說明'*70)+'。')
    assert not [o for o in summary_options(cs) if o['kind']=='claim_summary']


def test_no_procedural_defect_witness_does_not_enable_guessing_all_defects():
    from foi_details.procedures import model_contract
    schema,_=model_contract('R01',chunks('本件依第24條第2項第1款不受理，未載具體程序經過。'))
    assert schema['properties']['initial_defects']['maxItems']==0
    assert schema['properties']['remaining_defects']['maxItems']==0


def test_notice_then_party_commercial_claim_is_masked():
    text='本中心通知補正後，申請人主張：「業者未提供授權文件，未取得同意書。」'
    assert not re.search(PATTERNS['欠缺代理或授權文件'],r01_fact_view(text))
    assert not re.search(PATTERNS['欠缺必要同意文件'],r01_fact_view(text))


@pytest.mark.parametrize('name,label',[('授權書','欠缺代理或授權文件'),('同意書','欠缺必要同意文件')])
def test_missing_procedural_document_title_remains_available(name,label):
    assert re.search(PATTERNS[label],r01_fact_view('申請人未提出「'+name+'」，本中心通知補正後仍未補正。'))


def test_party_statement_of_legal_category_is_not_center_adoption():
    for subject in ('申請人','相對人'):
        assert not scenario_witness_ids(chunks(subject+'表示本件實屬「債務協商」。'),'債務協商程序範圍')


def test_claim_summary_excludes_judgment_and_incomplete_tail():
    from foi_cases.policy import current_summary_options
    opts=current_summary_options(chunks('本件申請人主張相對人應給付保險金，惟本中心認其非屬金融消費者。'))
    assert opts and all('非屬金融消費者' not in o['text'] for o in opts)
    assert not current_summary_options(chunks('本件申請人主張投保後申請理賠，於事故發生後'))


@pytest.mark.parametrize('text',[
    '本件申請人提出評議申請，本中心無從確認其請求內容。',
    '申請人主張其投保「甲人壽防癌終身健康保險附約」，未具體說明請求。',
    '申請人主張因「雙側乳房腫瘤」而有爭議，未載明具體請求。',
    '申請人主張其有關於保險契約紅利給付之爭議，然未提出具體請求標的，無從得知申請人請求事項及其範圍。',
    '申請人主張其借貸合約因不法集團綁架等不可抗力、非歸責己之事由而未給付。',
])
def test_fallback_summary_requires_actual_relief_not_title_or_missing_scope(text):
    from foi_cases.policy import current_summary_options
    assert not current_summary_options(chunks(text))


@pytest.mark.parametrize('text',[
    '本件申請人主張尚未向相對人申請保險金。',
    '本件申請人主張並未申請理賠。',
    '本件申請人主張曾向相對人申請保險金，且已獲全額理賠。',
    '本件申請人主張有保險金給付爭議，但其請求內容仍不明確。',
    '本件申請人主張保險金給付請求權之時效為二年。',
])
def test_negated_completed_or_legal_background_does_not_become_relief(text):
    from foi_cases.policy import current_summary_options
    assert not current_summary_options(chunks(text))
