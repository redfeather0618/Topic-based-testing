"""維護者同意的學生團保程序與既有定義等義句。"""
import pytest
from foi_details.contract import SCENARIOS,PROJECT_RULES
from foi_details.procedures import scenario_witness_ids

LABEL='學生團保專屬爭議處理程序'
def chunks(text):return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]

def test_approved_student_rule_has_version_and_source():
    r=next(r for r in PROJECT_RULES['rules'] if r['name']==LABEL)
    assert r['rule_id']=='R02-S17' and r['approval_source']=='maintainer_conversation_20261125'
    assert LABEL in SCENARIOS['R02']

@pytest.mark.parametrize('text',[
    '本件確屬依學保條例第21條第1項規定應由學保爭議處理辦法處理之學生團體保險爭議，非屬應以金融消費者保護法處理之金融消費爭議。',
    '經查，本件爭議應透過學保爭議處理辦法處理，非屬應以金融消費者保護法處理之金融消費爭議。',
])
def test_current_adopted_student_procedure(text):assert scenario_witness_ids(chunks(text),LABEL)

@pytest.mark.parametrize('text',[
    '申請人投保學生團體保險並請求理賠。',
    '申請人主張本件應依學保爭議處理辦法處理，非屬應以金融消費者保護法處理之金融消費爭議。',
    '本件並非應由學保爭議處理辦法處理之爭議。',
    '按學保條例規定，應由學保爭議處理辦法處理之學生保險爭議另循程序。',
])
def test_student_name_claim_or_general_rule_is_not_case_adoption(text):assert not scenario_witness_ids(chunks(text),LABEL)

def test_existing_no_service_equivalent():
    assert scenario_witness_ids(chunks('是就系爭保單之契約關係及給付，申請人與相對人間並未存有金融商品或服務關係，不符合金融消費者保護法第5條所稱之金融消費爭議。'),'與本案相對人間無金融商品或服務關係')

def test_existing_internal_flow_with_full_legal_description():
    assert scenario_witness_ids(chunks('其屬相對人辦理系爭保單變更之作業流程，核其性質與前揭規定所稱之金融消費者與金融服務業間因金融商品或服務所生之民事爭議有間。'),'內部行政、經營管理或人事事項')

def test_review_api_validator_also_rejects_student_party_claim():
    from foi_details.procedures import check_values
    text='申請人主張本件爭議應透過學保爭議處理辦法處理，非屬應以金融消費者保護法處理之金融消費爭議。'
    fields={'程序情境類型':LABEL,'本次請求範圍':text,'判斷理由':text,'適用條件':None}
    evidence=[{'quote':text,'fields':list(fields),'page':1,'start':0,'end':len(text),'context_role':'case_fact'}]
    assert 'SCENARIO_EVIDENCE_REVIEW:程序情境類型:'+LABEL in check_values('R02',fields,evidence)
