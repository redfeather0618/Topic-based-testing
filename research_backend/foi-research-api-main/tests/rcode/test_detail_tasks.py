"""任務拆分不改既有細表驗證或人工資料。"""
import copy
import pytest

def test_nine_code_task_ownership_is_complete():
    from foi_details.tasks import tasks_for
    from foi_details.contract import FIELDS
    for code,fields in FIELDS.items():
        tasks=tasks_for(code)
        owned=[f for t in tasks for f in t.fields]
        expected=set(fields)-{'相隔日數','可確認相隔日數'}
        assert set(owned)==expected and len({t.task_id for t in tasks})==len(tasks)
    assert len(tasks_for('R03'))>=4 and len(tasks_for('R05'))==5

def test_existing_provider_can_prepare_without_network(monkeypatch):
    from foi_details.provider import OllamaProvider
    import foi_details.provider as module
    monkeypatch.setattr(module,'urlopen',lambda *a,**k:pytest.fail('prepare不可連線'))
    schema,instructions,payload=OllamaProvider().prepare('R04',[{'snippet_id':'p1-0','page':1,'start':0,'end':12,'text':'無公開日期資料。'}],{'rows':[],'title':'規則'})
    assert 'date_events' in schema['properties'] and payload['code']=='R04'

def test_partial_merge_cannot_touch_another_field():
    from foi_details.tasks import tasks_for,empty_proposal,apply_answer
    old=empty_proposal('R07');old['fields']['前案終結情形']='無法判斷';before=copy.deepcopy(old)
    task=tasks_for('R07')[1]
    with pytest.raises(ValueError):apply_answer('R07',old,task,{'fields':{'前案終結情形':'撤回'},'evidence':{}})
    assert old==before

def test_date_tasks_do_not_overwrite_another_role():
    from foi_details.tasks import tasks_for,empty_proposal,apply_answer
    old=empty_proposal('R05');event={'event_type':'reply_received','raw_date':'112年1月2日','snippet_id':'p1-0'};old['date_events']=[event]
    task=next(t for t in tasks_for('R05') if t.date_roles==('business_reply',))
    result=apply_answer('R05',old,task,{'date_events':[]})
    assert result['date_events']==[event] and old['date_events']==[event]

def test_schema_rejects_invalid_ref_and_bool_as_number():
    from foi_details.tasks import schema_errors
    assert schema_errors(['made-up'],{'type':'array','items':{'type':'string','enum':['p1-0']}})
    assert schema_errors(True,{'type':'integer'})

def scenario_fixture():
    from foi_details.contract import FIELDS
    text='經查，本件爭議屬相對人內部行政事項，非屬金融消費爭議。'
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]
    raw={'fields':dict.fromkeys(FIELDS['R02']),'evidence':{f:[] for f in FIELDS['R02']},'scenario_selection':[],'scenario_support':[],'field_selections':{'本次請求範圍':['p1-0'],'判斷理由':['p1-0'],'適用條件':[]}}
    return cs,raw,{'title':'規則','rows':[]}

def test_only_failed_task_retries_and_roundtrip_is_from_raw():
    import json
    from foi_details.task_provider import TaskOllamaProvider
    from foi_details.harness import replay_candidate
    from foi_details.pipeline import validate_proposal
    cs,raw,rules=scenario_fixture();before=copy.deepcopy(raw);calls=[]
    def exchange(body):
        task=json.loads(body['messages'][1]['content'])['task']['task_id'];calls.append(task)
        label='內部行政、經營管理或人事事項'
        from tests.rcode.test_scenario_decision_task import scenario_answer
        answer=scenario_answer('R02',[label] if len(calls)>1 else [],{label:['p1-0']})
        return {'message':{'content':json.dumps(answer,ensure_ascii=False)}}
    candidate=TaskOllamaProvider(transport=exchange)('R02',cs,rules,repair_candidate=raw)
    assert raw==before and calls==['scenario','scenario'] and not candidate.task_errors
    assert replay_candidate('R02',candidate.attempts)==candidate.proposal
    assert not validate_proposal('R02',candidate.proposal,cs)[2]
    assert {t['task_id'] for t in candidate.task_results if t['status']=='reused'}=={'request','reason','condition'}

def test_task_assembly_tampering_is_rejected():
    from foi_details.task_provider import TaskOllamaProvider
    from foi_details.harness import replay_candidate
    cs,raw,rules=scenario_fixture()
    candidate=TaskOllamaProvider(max_attempts=1,transport=lambda _: {'message':{'content':'{}'}})('R02',cs,rules,repair_candidate=raw)
    bad=copy.deepcopy(candidate.attempts);bad[-1]['assembled_candidate']['scenario_selection']=['任意答案']
    with pytest.raises(ValueError,match='TASK_ASSEMBLY_CHANGED'):replay_candidate('R02',bad)
    assert candidate.task_errors and all(t['status']!='validated' for t in candidate.task_results if t['task_id']=='scenario')

def test_dated_tasks_reassemble_without_model_calculation():
    import json
    from foi_details.task_provider import TaskOllamaProvider
    from foi_details.pipeline import validate_proposal
    from foi_details.harness import replay_candidate
    text='申請人於民國（下同）112年1月2日向相對人提出申訴，於112年1月5日提出評議，仍未逾三十日處理中。'
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text}];calls=[]
    def exchange(body):
        context=json.loads(body['messages'][1]['content']);role=context['task']['date_roles'][0];calls.append(role)
        value={'complaint':'112年1月2日','evaluation_submitted':'112年1月5日'}.get(role)
        answer={'date_events':[{'event_type':role,'raw_date':value,'snippet_id':'p1-0'}] if value else []}
        return {'message':{'content':json.dumps(answer,ensure_ascii=False)}}
    result=TaskOllamaProvider(transport=exchange)('R04',cs,{'title':'規則','rows':[]})
    fields,evidence,flags=validate_proposal('R04',result.proposal,cs)
    assert calls==['complaint','evaluation_submitted','center_received','complaint_registered'] and not flags
    assert result.proposal['fields']['相隔日數'] is None and fields['相隔日數']==3
    assert replay_candidate('R04',result.attempts)==result.proposal

def test_task_timeout_is_bounded_and_never_validated():
    from foi_details.task_provider import TaskOllamaProvider
    cs,raw,rules=scenario_fixture();calls=[]
    def fail(body):calls.append(1);raise TimeoutError()
    result=TaskOllamaProvider(transport=fail)('R02',cs,rules,repair_candidate=raw)
    assert len(calls)==2 and result.task_errors and result.proposal==raw
    assert next(t for t in result.task_results if t['task_id']=='scenario')['status']=='needs_review'

def test_complaint_evidence_flag_has_a_task_owner():
    from foi_details.tasks import task_errors,tasks_for
    tasks=tasks_for('R03')
    assert task_errors('R03',next(t for t in tasks if t.task_id=='complaint_type'),['COMPLAINT_EVIDENCE_REVIEW'])
    assert not task_errors('R03',tasks[0],['COMPLAINT_EVIDENCE_REVIEW'])

def test_r07_task_evidence_keeps_existing_minimum():
    from foi_details.tasks import task_schema,tasks_for,schema_errors
    from foi_details.provider import OllamaProvider
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':20,'text':'前案不成立，本次爭議相同。'}]
    schema,_,_=OllamaProvider().prepare('R07',cs,{'title':'規則','rows':[]})
    task=tasks_for('R07')[0];spec=task_schema('R07',task,schema,cs)
    assert schema_errors({'fields':{'前案終結情形':'無法判斷'},'evidence':{'前案終結情形':[]}},spec)

def test_pair_budget_and_model_identity_are_available():
    from foi_details.task_provider import TaskOllamaProvider
    p=TaskOllamaProvider(budget_seconds=10)
    assert p.model==p.template.model and p.workflow_version
    p.deadline=0;p.begin_pair();assert p.deadline>0

def test_task_connection_failures_are_retryable_but_not_missing_facts():
    from foi_case_details.runner import transient_failure
    assert transient_failure({'item':{'qc_flags':['TASK_RESPONSE_INVALID:scenario']}})
    assert transient_failure({'item':{'qc_flags':['TASK_BUDGET_EXHAUSTED:scenario']}})
    assert not transient_failure({'item':{'qc_flags':['FIELD_UNRESOLVED:程序情境類型']}})

def test_invalid_seed_evidence_cannot_be_reused_as_valid():
    import json
    from foi_details.task_provider import TaskOllamaProvider
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':20,'text':'前案不成立，本次爭議相同。'}]
    raw={'fields':{'前案終結情形':'無法判斷','同一事件判斷基礎':None,'本案新增／差異事項':'無法判斷'},'evidence':{'前案終結情形':[],'同一事件判斷基礎':[],'本案新增／差異事項':[]},'missing':[]};calls=[]
    def exchange(body):calls.append(json.loads(body['messages'][1]['content'])['task']['task_id']);return {'message':{'content':'{}'}}
    result=TaskOllamaProvider(transport=exchange,max_attempts=1)('R07',cs,{'title':'規則','rows':[]},repair_candidate=raw)
    assert 'prior_result' in calls and not any(t['status'] in ('reused','validated') for t in result.task_results)

def test_case_retry_uses_failed_tasks_and_resets_pair_budget():
    import json
    from foi_case_details.runner import process_pair
    from foi_details.source import RuleSource
    from foi_details.task_provider import TaskOllamaProvider
    cs,raw,rules=scenario_fixture();text=cs[0]['text'];doc='doc-'+'a'*64;calls=[]
    def exchange(body):
        payload=json.loads(body['messages'][1]['content']);calls.append(payload['task']['task_id']);assert 'HUMAN_SECRET' not in str(payload)
        label='內部行政、經營管理或人事事項'
        from tests.rcode.test_scenario_decision_task import scenario_answer
        return {'message':{'content':json.dumps(scenario_answer('R02',[label],{label:['p1-0']}),ensure_ascii=False)}}
    engine=TaskOllamaProvider(transport=exchange);engine.deadline=0
    item={'result_source':'automatic_draft','attempts':[{'raw_content':json.dumps(raw,ensure_ascii=False)}]}
    case={'case_id':'112-1-C1','case_count':1,'case_content':'申請人請求處理內部事項','case_result':'不受理'}
    sections={'document_id':doc,'pdf_sha256':doc[4:],'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]}
    source=RuleSource('fp',{}, {'R02':rules},[{'HUMAN_SECRET':'do not expose'}],{})
    value=process_pair({'document_id':doc,'pdf_sha256':doc[4:],'version':'v','case_numbers':['112-1']},sections,case,'R02',item,prior_valid=True,case_ready=True,human_case_source=False,source=source,provider=engine,repair_item=item)
    assert value['action']=='rerun_task_retry' and value['new_model_calls']==1 and calls==['scenario']
    assert value['item']['formal_case_mapping'] is False

def test_sorted_persistence_keeps_raw_baseline_order_for_evidence_replay():
    import json
    from foi_details.task_provider import TaskOllamaProvider
    from foi_details.harness import replay_candidate
    from foi_details.pipeline import validate_proposal
    cs,raw,rules=scenario_fixture();label='內部行政、經營管理或人事事項'
    raw['scenario_selection']=[label];raw['scenario_support']=[{'scenario':label,'snippet_ids':['p1-0']}]
    raw['evidence']['程序情境類型']=['p1-0']
    result=TaskOllamaProvider(transport=lambda _:pytest.fail('已通過不可重跑'))('R02',cs,rules,repair_candidate=raw)
    saved=json.loads(json.dumps(result.attempts,ensure_ascii=False,sort_keys=True))
    restored=replay_candidate('R02',saved)
    assert validate_proposal('R02',restored,cs)==validate_proposal('R02',result.proposal,cs)
