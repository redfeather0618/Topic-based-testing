"""保留檢核也應回饋給同一失敗任務，而非等整張結束才放棄。"""
import json
from foi_details.contract import FIELDS
from foi_details.pipeline import validate_proposal
from foi_details.task_provider import TaskOllamaProvider

def test_dropped_supported_scenario_is_rejected_then_retried_locally():
    text='另就洩漏個資部分，無非係請求金管會予以懲處，然因此事涉相對人內部行政及人事事項，非屬金融消費爭議。'
    chunks=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]
    kept='內部行政、經營管理或人事事項';added='要求主管機關行政監督或裁罰'
    raw={'fields':dict.fromkeys(FIELDS['R02']),'evidence':{f:[] for f in FIELDS['R02']},'scenario_selection':[kept],'scenario_support':[{'scenario':kept,'snippet_ids':['p1-0']}],'field_selections':{'本次請求範圍':['p1-0'],'判斷理由':['p1-0'],'適用條件':[]}}
    calls=[]
    def exchange(body):
        context=json.loads(body['messages'][1]['content']);calls.append(context['task'])
        labels=[added] if len(calls)==1 else [kept,added]
        from tests.rcode.test_scenario_decision_task import scenario_answer
        answer=scenario_answer('R02',labels,{label:['p1-0'] for label in labels})
        return {'message':{'content':json.dumps(answer,ensure_ascii=False)}}
    result=TaskOllamaProvider(transport=exchange)('R02',chunks,{'title':'規則','rows':[]},repair_candidate=raw)
    assert [c['task_id'] for c in calls]==['scenario','scenario']
    assert any(e.startswith(('REPAIR_DROPPED_SUPPORTED_SCENARIO','TASK_SCHEMA_')) for e in calls[1]['validation_errors'])
    assert not result.task_errors and not validate_proposal('R02',result.proposal,chunks)[2]
    assert result.proposal['scenario_selection']==[kept,added]
    answers=[a for a in result.attempts if a.get('request_sent')]
    assert not answers[0]['accepted'] and answers[1]['accepted']
