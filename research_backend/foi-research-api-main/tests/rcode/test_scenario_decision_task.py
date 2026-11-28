"""逐情境判斷不再依靠空投影欄位；保留多標籤、未知及原始回放。"""
from foi_details.tasks import task_schema,tasks_for,empty_proposal,apply_answer,schema_errors
from foi_details.procedures import model_contract
from foi_details.pipeline import validate_proposal
from tests.rcode.test_detail_reason_boundaries import chunks

def decision(kind,refs=None):return {'decision':kind,'snippet_ids':refs or [],'reason':'依本案原文核對此情境。'}

def scenario_answer(code,selected,refs):
    from foi_details.contract import SCENARIOS
    return {'scenario_decisions':{label:decision('YES',refs[label]) if label in selected else decision('NO') for label in SCENARIOS[code]}}

def test_scenario_schema_asks_each_rule_and_does_not_ask_null_projection():
    from foi_details.contract import SCENARIOS
    cs=chunks('經查，本件為內部行政事項，非屬金融消費爭議。');s,_=model_contract('R02',cs)
    spec=task_schema('R02',tasks_for('R02')[0],s,cs)
    assert set(spec['properties'])=={'scenario_decisions'}
    answer={'scenario_decisions':{label:decision('NO') for label in SCENARIOS['R02']}}
    assert not schema_errors(answer,spec)
    answer['scenario_decisions'][SCENARIOS['R02'][0]]=decision('YES')
    assert schema_errors(answer,spec)

def test_decisions_are_projected_without_guessing_and_unknown_is_not_pass():
    from foi_details.contract import SCENARIOS
    cs=chunks('經查，本件爭議為內部行政事項，且要求主管機關裁罰。');sid=cs[0]['snippet_id'];raw=empty_proposal('R02')
    choices={label:decision('NO') for label in SCENARIOS['R02']};choices[SCENARIOS['R02'][0]]=decision('YES',[sid]);choices[SCENARIOS['R02'][1]]=decision('UNCLEAR',[sid])
    updated=apply_answer('R02',raw,tasks_for('R02')[0],{'scenario_decisions':choices})
    assert updated['scenario_selection']==[SCENARIOS['R02'][0]]
    assert any(e.startswith('SCENARIO_DECISION_UNCLEAR:') for e in validate_proposal('R02',updated,cs)[2])
    updated['scenario_selection']=[]
    assert 'SCENARIO_DECISION_PROJECTION_MISMATCH' in validate_proposal('R02',updated,cs)[2]

def test_each_yes_is_collected_and_no_rule_can_be_omitted():
    from foi_details.contract import SCENARIOS
    cs=chunks('經查，本案請求係內部行政事項，另涉及主管機關行政裁罰。');s,_=model_contract('R02',cs);sid=cs[0]['snippet_id']
    spec=task_schema('R02',tasks_for('R02')[0],s,cs);labels=SCENARIOS['R02'];choices={label:decision('NO') for label in labels}
    for label in labels[:2]:choices[label]=decision('YES',[sid])
    updated=apply_answer('R02',empty_proposal('R02'),tasks_for('R02')[0],{'scenario_decisions':choices})
    assert updated['scenario_selection']==list(labels[:2])
    choices.pop(labels[-1]);assert schema_errors({'scenario_decisions':choices},spec)

def test_one_retrieved_label_cannot_hide_another_yes_supported_only_by_quoted_claim():
    from foi_details.contract import SCENARIOS
    cs=chunks('申請人主張「內部人事事項」。經查，相對人與申請人間尚無商品或服務關係，非屬金融消費爭議。');sid=cs[0]['snippet_id']
    selected=['內部行政、經營管理或人事事項','與本案相對人間無金融商品或服務關係']
    raw=apply_answer('R02',empty_proposal('R02'),tasks_for('R02')[0],scenario_answer('R02',selected,{label:[sid] for label in selected}))
    assert 'SCENARIO_DECISION_SCHEMA_INVALID' in validate_proposal('R02',raw,cs)[2]

def test_extractive_task_only_asks_source_ids_not_null_fields():
    cs=chunks('經查，本件屬內部行政事項，非屬金融消費爭議。');s,_=model_contract('R02',cs)
    task=next(t for t in tasks_for('R02') if t.task_id=='reason');spec=task_schema('R02',task,s,cs)
    assert set(spec['properties'])=={'source_snippet_ids'}
    answer={'source_snippet_ids':[cs[0]['snippet_id']]}
    assert not schema_errors(answer,spec)
    raw=apply_answer('R02',empty_proposal('R02'),task,answer)
    assert raw['field_selections']['判斷理由']==answer['source_snippet_ids']
    assert raw['fields']['判斷理由'] is None
    assert schema_errors({'source_snippet_ids':['made-up']},spec)

def test_invalid_yes_can_be_withdrawn_while_other_supported_label_is_preserved():
    import json
    from foi_details.task_provider import TaskOllamaProvider
    cs=chunks('申請人主張「內部人事事項」。經查，相對人與申請人間尚無商品或服務關係，非屬金融消費爭議。');sid=cs[0]['snippet_id']
    bad='內部行政、經營管理或人事事項';kept='與本案相對人間無金融商品或服務關係'
    raw=apply_answer('R02',empty_proposal('R02'),tasks_for('R02')[0],scenario_answer('R02',[bad,kept],{bad:[sid],kept:[sid]}))
    for field in ('本次請求範圍','判斷理由'):raw['field_selections'][field]=[sid]
    calls=[]
    def exchange(body):
        answer=scenario_answer('R02',[kept],{kept:[sid]});calls.append(schema_errors(answer,body['format']))
        return {'message':{'content':json.dumps(answer,ensure_ascii=False)}}
    result=TaskOllamaProvider(transport=exchange)('R02',cs,{'title':'規則','rows':[]},repair_candidate=raw)
    assert calls==[[]]
    assert not result.task_errors and result.proposal['scenario_selection']==[kept]

def test_no_verifiable_candidate_stops_repeating_a_valid_empty_answer():
    import json
    from foi_details.task_provider import TaskOllamaProvider
    cs=chunks('本案資料尚待依正式細表定義釐清。');sid=cs[0]['snippet_id'];raw=empty_proposal('R02')
    for field in ('本次請求範圍','判斷理由'):raw['field_selections'][field]=[sid]
    calls=[]
    def exchange(body):
        calls.append(json.loads(body['messages'][1]['content'])['task']['task_id'])
        return {'message':{'content':json.dumps(scenario_answer('R02',[],{}),ensure_ascii=False)}}
    result=TaskOllamaProvider(transport=exchange)('R02',cs,{'title':'規則','rows':[]},repair_candidate=raw)
    assert calls==['scenario']
    assert result.task_errors and not result.proposal['scenario_selection']

def test_unknown_empty_source_is_fillable_but_existing_nonempty_source_is_protected():
    import copy
    from foi_case_details.repair import repair_preservation_errors
    before=empty_proposal('R02');before['field_selections']['判斷理由']=['known']
    after=copy.deepcopy(before);after['field_selections']['本次請求範圍']=['new']
    assert not repair_preservation_errors('R02',before,after,['FIELD_UNRESOLVED:程序情境類型'])
    after['field_selections']['判斷理由']=['new']
    assert 'REPAIR_CHANGED_VALID_FIELD:判斷理由' in repair_preservation_errors('R02',before,after,['FIELD_UNRESOLVED:程序情境類型'])
