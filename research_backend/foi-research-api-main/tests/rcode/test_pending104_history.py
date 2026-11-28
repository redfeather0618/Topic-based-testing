import json
from foi_details.tasks import empty_proposal,apply_answer,tasks_for,fingerprint,replay_tasks
from foi_details.scenario_task import schema
from foi_details.contract import SCENARIOS

def test_v27_history_keeps_the_already_expanded_rule_set():
    base=empty_proposal('R02');task=tasks_for('R02')[0]
    answer={'scenario_decisions':{label:{'decision':'NO','snippet_ids':[],'reason':'歷史回答'} for label in SCENARIOS['R02']}}
    spec=schema('R02',[]);request={'format':spec};expected=apply_answer('R02',base,task,answer)
    attempts=[{'status':'task_baseline','task_version':'detail-field-tasks-v27','origin':'empty_contract','code':'R02','baseline':base,'baseline_json':json.dumps(base),'baseline_sha256':fingerprint(base)},
              {'accepted':True,'task_id':'scenario','raw_content':json.dumps(answer),'request':request,'task_schema':spec,'request_sha256':fingerprint(request)},
              {'status':'task_final','assembled_candidate':expected}]
    assert replay_tasks('R02',attempts)==expected
