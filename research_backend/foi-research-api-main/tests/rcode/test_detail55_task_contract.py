"""任務修補保留舊版回放，未知起算類型仍需綁原文上下文。"""
import pytest
from foi_details.tasks import empty_proposal,replay_tasks,tasks_for,task_schema,schema_errors,fingerprint
from foi_details.provider import OllamaProvider


def test_v25_baseline_remains_replayable_after_version_upgrade():
    candidate=empty_proposal('R01')
    assert replay_tasks('R01',[{'status':'task_baseline','task_version':'detail-field-tasks-v25','origin':'empty_contract','baseline':candidate,'baseline_sha256':fingerprint(candidate),'code':'R01'}])==candidate


def test_unknown_r05_start_still_requires_actual_source_context():
    text='本件申請人僅稱曾於年中申訴，起算事件未能確認。'
    cs=[dict(snippet_id='p1-0',text=text,page=1,start=0,end=len(text))]
    schema,_,_=OllamaProvider().prepare('R05',cs,{'rows':[],'title':'測試規則結構'})
    task=tasks_for('R05')[0];spec=task_schema('R05',task,schema,cs)
    answer={'fields':{'60日期限起算類型':'無法判斷'},'evidence':{'60日期限起算類型':[]}}
    assert schema_errors(answer,spec)
    answer['evidence']['60日期限起算類型']=['p1-0']
    assert schema_errors(answer,spec)==[]
