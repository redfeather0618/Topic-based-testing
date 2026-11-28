"""模型留空不能直接說成原文缺資料；人工完成紀錄不重做。"""
from foi_case_details.triage import classify


def test_empty_model_field_is_not_proof_of_missing_source():
    result=classify('R02',['FIELD_UNRESOLVED:程序情境類型'],'非屬金融消費爭議',action='reuse_automatic')
    assert result['category']=='程式或模型仍待處理'
    assert not result['needs_maintainer_decision']


def test_previously_reviewed_human_binding_warning_is_information_only():
    result=classify('R01',['HUMAN_REFERENCE_NOT_BOUND_TO_PDF_VERSION'],'',action='preserve_human')
    assert result['category']=='既有人工資料來源提示'
    assert not result['needs_maintainer_decision']


def test_private_autonomy_gap_requires_taxonomy_decision_only_before_approval(monkeypatch):
    import foi_details.contract as contract
    monkeypatch.setattr(contract,'PROJECT_RULES',{'rules':[]})
    result=classify('R02',['FIELD_UNRESOLVED:程序情境類型'],'是否與申請人協議，乃為相對人自由意思之行使，核屬私法自治範疇。',action='reuse_automatic',scenario_missing=True)
    assert result['needs_maintainer_decision']
    assert result['group']=='R02私法自治與協議意願'


def test_approved_five_groups_are_not_asked_again_when_model_field_is_empty():
    result=classify('R02',['FIELD_UNRESOLVED:程序情境類型'],'本案是否協議核屬私法自治',action='reuse_automatic',scenario_missing=True)
    assert not result['needs_maintainer_decision']
    assert result['category']=='程式或模型仍待處理'


def test_existing_date_hold_is_not_new_question():
    result=classify('R04',['DATE_EVENT_AMBIGUOUS:complaint'],'',action='hold_date_priority')
    assert not result['needs_maintainer_decision']
