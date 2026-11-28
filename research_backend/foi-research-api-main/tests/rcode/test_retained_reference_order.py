from foi_details.tasks import tasks_for,task_schema,schema_errors
from foi_details.provider import OllamaProvider

def test_reuse_reference_order_does_not_invalidate_same_verified_source_set():
    texts=['申請人為原投資人之繼承人。','申請人請求就系爭商品賠償。']
    chunks=[dict(text=t,snippet_id=str(i),page=i+1,start=0,end=len(t),context_role='case_fact') for i,t in enumerate(texts)]
    base,_,_=OllamaProvider().prepare('R06',chunks,{'title':'規則','rows':[]})
    task=next(t for t in tasks_for('R06') if t.task_id=='request')
    spec=task_schema('R06',task,base,chunks,reuse=True)
    answer={'fields':{'本次請求範圍':None},'evidence':{'本次請求範圍':[]},'field_selections':{'本次請求範圍':['1','0']}}
    assert not schema_errors(answer,spec)
    answer['field_selections']['本次請求範圍']=['1','missing']
    assert schema_errors(answer,spec)
