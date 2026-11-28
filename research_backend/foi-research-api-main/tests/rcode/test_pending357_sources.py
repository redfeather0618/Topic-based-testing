"""等義句型回歸：維持原分類與來源檢核，不硬編案件答案。"""
import re
import pytest
from foi_details.procedures import has_correction_response,r01_fact_view,PATTERNS,scenario_witness_ids,model_contract

def chunks(text):return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]

@pytest.mark.parametrize('text',[
    '本中心通知補正。申請人復於112年2月12日補正請求標的，惟仍未具體明確。',
    '本中心通知補正，經申請人於時限內補正（本中心於112年4月7日收文），仍有缺失。',
])
def test_explicit_submitted_correction_is_observed(text):assert has_correction_response(r01_fact_view(text))

@pytest.mark.parametrize('text',[
    '本中心通知申請人於10日內補正請求標的。',
    '本中心通知補正，惟申請人仍未提出具體請求標的。',
    '申請人於112年2月12日仍未補正請求標的。',
])
def test_notice_or_remaining_defect_is_not_observed_submission(text):assert not has_correction_response(r01_fact_view(text))

def test_signed_application_missing_is_signature_defect():
    assert re.search(PATTERNS['欠缺簽名或蓋章'],r01_fact_view('本件申請人未提出經簽署之評議申請書，本中心通知補正。'))

def test_current_relief_not_identifiable_is_existing_defect():
    assert re.search(PATTERNS['請求標的不明確'],r01_fact_view('尚無從據以認定本案申請人所欲主張保單內容、請求給付項目、具體之法律關係抑或事實為何。'))

def test_unconfirmed_dispute_equivalent_does_not_assert_no_relationship():
    cs=chunks('經本中心細繹申請人之主張，尚無從確認兩造間確有因商品或服務而生之民事爭議存在，實無從認定確屬金融消費爭議。')
    assert scenario_witness_ids(cs,'無法確認具體金融消費爭議')
    assert not scenario_witness_ids(cs,'與本案相對人間無金融商品或服務關係')

def test_named_multiple_individual_opponents_are_not_missed():
    cs=chunks('經查，甲○○、乙○○及丁○○並非銀行業、證券業及其他經主管機關公告之金融服務業，上述人員均核無為評議事件相對人之適格。')
    assert scenario_witness_ids(cs,'相對人為個人、非金融服務業之爭議')
    assert scenario_witness_ids(cs,'相對人不是該項爭議的適格對象')

def test_r09_contract_binds_each_scenario_to_its_actual_source():
    cs=chunks('經查，本件請求係爭執費率釐定，核屬定價政策範疇，應不予受理。')
    cs += [{'snippet_id':'p1-100','page':1,'start':100,'end':110,'text':'本段沒有本案理由。','context_role':'case_fact'}]
    schema,_=model_contract('R09',cs)
    variants=schema['properties']['scenario_support']['items'].get('oneOf',[])
    assert variants
    price=next(v for v in variants if v['properties']['scenario']['enum']==['定價政策範圍'])
    assert price['properties']['snippet_ids']['enum']==[['p1-0']]

def test_r07_repair_cannot_change_already_supported_other_fields():
    from foi_case_details.repair import constrain_repair,repair_preservation_errors
    old={'fields':{'前案終結情形':'未表示接受而不成立','同一事件判斷基礎':'核心事實／交易事件相同','本案新增／差異事項':'無法判斷'},'evidence':{'前案終結情形':['p1-0'],'同一事件判斷基礎':['p1-0'],'本案新增／差異事項':['p1-0']},'missing':[]}
    schema={'properties':{'fields':{'properties':{f:{'type':['string','null']} for f in old['fields']}},'evidence':{'properties':{f:{'type':'array'} for f in old['fields']}}}}
    errors=['PRIOR_RESULT_FIELD_EVIDENCE_REVIEW:前案終結情形'];fixed=constrain_repair(schema,'R07',old,errors)
    assert fixed['properties']['fields']['properties']['同一事件判斷基礎']['enum']==['核心事實／交易事件相同']
    new={**old,'fields':{**old['fields'],'同一事件判斷基礎':'當事人／相對人相同'}}
    assert 'REPAIR_CHANGED_VALID_FIELD:同一事件判斷基礎' in repair_preservation_errors('R07',old,new,errors)

@pytest.mark.parametrize('text',[
    '申請人聲明已充分了解契約，將不要求貴行就交易風險造成之投資損失負擔任何責任。',
    '本中心認為其請求難謂已具體、明確、適於強制執行。',
    '相對人理專要求申請人之父代為簽名，並無本次具體請求。',
    '法院指出原審認為請求，均不應准許，因而駁回其上訴。',
])
def test_summary_does_not_take_disclaimer_judgment_or_other_actor(text):
    from foi_cases.policy import current_summary_options
    assert not current_summary_options(chunks(text))

@pytest.mark.parametrize('text',[
    '本中心通知補正，限申請人於112年2月12日補正請求標的，惟申請人逾期未補正。',
    '申請人復於112年2月12日補正請求標的之期限屆滿前，仍未補正。',
])
def test_correction_deadline_does_not_prove_submission(text):assert not has_correction_response(r01_fact_view(text))

@pytest.mark.parametrize('text',[
    '申請人主張本案屬定價政策，請求受理。',
    '本中心認為本案非屬定價政策。',
])
def test_r09_source_must_be_center_adopted_and_not_negated(text):
    assert not scenario_witness_ids(chunks(text),'定價政策範圍')
    from foi_details.procedures import validate
    from foi_details.contract import FIELDS,EXTRACTIVE
    p={'fields':dict.fromkeys(FIELDS['R09']),'evidence':{f:[] for f in FIELDS['R09']},'field_selections':{f:['p1-0'] for f in EXTRACTIVE['R09']},'scenario_selection':['定價政策範圍'],'scenario_support':[{'scenario':'定價政策範圍','snippet_ids':['p1-0']}]}
    assert any(e.startswith('SCENARIO_ITEM_SUPPORT_REVIEW') for e in validate('R09',p,chunks(text))[2])

@pytest.mark.parametrize('text,label',[
    ('本件評議申請因屬定價政策範疇，應不予受理。','定價政策範圍'),
    ('本件爭執手續費，亦具前揭評議程序辦法規定定價政策之性質，故本中心不受理。','定價政策範圍'),
    ('又就申請人主張收益差額部分，無非係爭執分紅表現，惟此應屬投資表現範圍。','投資表現範圍'),
    ('細繹申請人主張及案關資料，核其事實及理由，性質應屬投資表現範圍。','投資表現範圍'),
    ('依卷附資料，申請人係設立於境外之公司，又依前開函示，OBU應不適用金保法，故本件不受理。','依主管機關函示認定本案不適用'),
])
def test_center_adopted_conclusion_variants_are_preserved(text,label):assert scenario_witness_ids(chunks(text),label)

@pytest.mark.parametrize('text',[
    '本中心認為申請人請求返還保費，欠缺法律依據。',
    '法院認為申請人請求返還保費無理由。',
    '申請人無意要求返還保費。',
])
def test_legal_conclusion_and_absent_intent_not_summary(text):
    from foi_cases.policy import current_summary_options
    assert not current_summary_options(chunks(text))

def test_organization_name_is_not_a_closing_dateline():
    from foi_rcode.sections import split_sections
    text='標題\n主文\n不受理。\n判斷理由\n一、規範列舉：\n中華民國期貨業商業同業公會規範。\n二、經查，本件申請人已提出專業投資人申請書。\n三、據上論結，不受理。\n中華民國112年5月8日\n金融消費評議中心'
    result=split_sections([text]);reasons=next(s for s in result['sections'] if s['kind']=='reasons')
    assert '本件申請人已提出' in ''.join(s['text'] for s in reasons['spans'])
    assert ''.join(s['text'] for s in result['sections'][-1]['spans']).startswith('中華民國112年')

def test_cached_wrong_closing_is_repaired_without_writing_or_moving_spans():
    from foi_rcode.sections import repair_legacy_closing
    import copy
    text='標題\n主文\n不受理。\n判斷理由\n一、法令列舉。\n中華民國期貨業公會規範。\n二、經查，本件有個案事實。\n中華民國112年5月8日'
    cut=text.index('中華民國期貨');start=text.index('判斷理由')
    span=lambda a,b:{'page':1,'start':a,'end':b,'text':text[a:b]}
    value={'version':'sections-v2','sections':[{'kind':'header','spans':[span(0,start)]},{'kind':'reasons','spans':[span(start,cut)]},{'kind':'closing','spans':[span(cut,len(text))]}]};before=copy.deepcopy(value)
    fixed=repair_legacy_closing(value)
    assert value==before and '本件有個案事實' in ''.join(sp['text'] for s in fixed['sections'] if s['kind']=='reasons' for sp in s['spans'])
    assert ''.join(sp['text'] for s in fixed['sections'] for sp in s['spans'])==text

@pytest.mark.parametrize('text',[
    '準此，因爭議之系爭保險契約當事人非申請人，本件當事人不適格。',
    '經查，申請人並非其所欲調閱資料所屬交易人之利害關係人或繼承人。',
    '申請人既非被繼承人之法定繼承人，就本件帳戶價值爭議自非得請求之人。',
])
def test_explicit_inverse_right_holder_findings_match_existing_scenario(text):
    assert scenario_witness_ids(chunks(text),'申請人不是該項請求的權利主體')

def test_partition_judgment_execution_is_not_executable_relief_template():
    assert scenario_witness_ids(chunks('經查，本件事涉分割判決所衍生之執行認定上糾紛，非屬金融消費爭議。'),'法院強制執行程序或結果爭議')
    assert not scenario_witness_ids(chunks('申請人未提出具體明確、適於強制執行之請求標的。'),'法院強制執行程序或結果爭議')

def test_background_request_and_contract_waiver_not_current_summary():
    from foi_cases.policy import current_summary_options
    assert not current_summary_options(chunks('申請人當初要求他協助找保本的產品投資。'))
    assert not current_summary_options(chunks('申請人聲明本人將不以對風險認知不足或其他理由，要求貴行承擔任何責任。'))

def test_generic_compensation_elements_are_not_a_current_request():
    from foi_cases.policy import current_summary_options
    assert not current_summary_options(chunks('按實務見解，請求損害賠償，必以申請人有實際損害及相當因果關係為斷。'))

def test_one_case_can_include_two_explicit_current_requests_in_same_source():
    from foi_cases.policy import document_case
    text='本件申請人請求相對人返還保費。另請求相對人給付遲延利息。'
    span=lambda value,start:{'page':1,'start':start,'end':start+len(value),'text':value}
    s={'document_id':'doc-x','pdf_sha256':'x','sections':[{'kind':'header','spans':[span('金融消費評議中心不受理決定書',0)]},{'kind':'disposition','spans':[span('申請不予受理。',20)]},{'kind':'reasons','spans':[span(text,50)]}]}
    c={'document_id':'doc-x','pdf_sha256':'x','case_numbers':['999-1'],'r_codes':['R01'],'uncertain_codes':[],'status':'classified'}
    out=document_case(c,s)
    assert out['cases'][0]['case_content']=='請求相對人返還保費；請求相對人給付遲延利息'
