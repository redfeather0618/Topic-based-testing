"""局部修補保留合法分支及原已正確欄位。"""
from foi_case_details.repair import constrain_repair
from foi_details.procedures import model_contract


def test_r01_oneof_contract_is_preserved_and_each_branch_is_constrained():
    text='申請人未檢附評議申請書，經通知逾期仍未補正。'
    chunks=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]
    schema,_=model_contract('R01',chunks)
    previous={'fields':{'補正結果':'未補正'},'initial_defects':['欠缺評議申請書'],'remaining_defects':['欠缺評議申請書']}
    result=constrain_repair(schema,'R01',previous,['FIELD_EVIDENCE_MISSING:最終剩餘缺失'])
    assert 'oneOf' in result
    assert all(p['properties']['initial_defects']['enum']==[['欠缺評議申請書']] for p in result['oneOf'])


def test_valid_unaffected_scope_selection_is_fixed():
    schema={'properties':{'field_selections':{'properties':{'本次請求範圍':{'type':'array'},'判斷理由':{'type':'array'}}},'scenario_selection':{'type':'array'}}}
    previous={'field_selections':{'本次請求範圍':['source1'],'判斷理由':['source2']},'scenario_selection':[]}
    result=constrain_repair(schema,'R02',previous,['FIELD_UNRESOLVED:程序情境類型'])
    assert result['properties']['field_selections']['properties']['本次請求範圍']['enum']==[['source1']]
    assert 'enum' not in result['properties']['scenario_selection']


def test_missing_scenario_error_does_not_allow_dropping_correct_label():
    from foi_case_details.repair import repair_preservation_errors,affected_fields
    errors=['AVAILABLE_SCENARIO_OMITTED:繼承／遺囑執行或遺產管理爭議']
    old={'scenario_selection':['內部行政、經營管理或人事事項'],'scenario_support':[{'scenario':'內部行政、經營管理或人事事項','snippet_ids':['fact1']}]}
    assert affected_fields('R02',errors)=={'程序情境類型'}
    assert 'REPAIR_DROPPED_SUPPORTED_SCENARIO' in repair_preservation_errors('R02',old,{'scenario_selection':['繼承／遺囑執行或遺產管理爭議'],'scenario_support':[]},errors)


def test_unmapped_repair_flag_cannot_unlock_entire_form():
    import pytest
    with pytest.raises(ValueError,match='REPAIR_FLAG_SCOPE_UNMAPPED'):
        constrain_repair({'properties':{}},'R02',{},['SOMETHING_UNKNOWN'])


def test_oneof_repair_filters_incompatible_branch_without_overwriting_its_enum():
    import copy
    a={'properties':{'initial_defects':{'type':'array','enum':[['欠缺評議申請書']]},'remaining_defects':{'type':'array','enum':[['欠缺評議申請書']]}}}
    b=copy.deepcopy(a);b['properties']['initial_defects']['enum']=[['欠缺評議申請書','欠缺簽名或蓋章']]
    result=constrain_repair({'oneOf':[a,b]},'R01',{'initial_defects':['欠缺評議申請書'],'remaining_defects':['欠缺評議申請書']},['SOURCE_OBSERVATION_UNAVAILABLE:補正結果'])
    assert len(result['oneOf'])==1
    assert b['properties']['initial_defects']['enum']==[['欠缺評議申請書','欠缺簽名或蓋章']]


def test_repair_failure_flags_reach_final_item_instead_of_disappearing():
    from foi_details.pipeline import build
    from foi_details.source import RuleSource
    from foi_details.provider import Candidate
    text='申請人未檢附評議申請書，經通知逾期仍未補正。'
    section={'document_id':'doc-test','pdf_sha256':'test','sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]}
    source=RuleSource('fp',{}, {'R01':{'title':'規則','rows':[]}},[],{})
    proposal={'fields':{'初始程式缺失':None,'最終剩餘缺失':None,'補正結果':'未補正'},
        'initial_defects':['欠缺評議申請書'],'remaining_defects':['欠缺評議申請書'],
        'evidence':{f:['p1-0'] for f in ('初始程式缺失','最終剩餘缺失','補正結果')},'missing':[]}
    provider=lambda *a:Candidate(proposal,[{'validation_errors':['REPAIR_DROPPED_SUPPORTED_SCENARIO']}])
    result=build({'document_id':'doc-test','pdf_sha256':'test','version':'test','r_codes':['R01'],'case_numbers':[]},section,source,provider)
    assert 'REPAIR_DROPPED_SUPPORTED_SCENARIO' in result['items'][0]['qc_flags']
