import json
from foi_details.procedures import has_explicit_no_correction,defect_source_supported

def test_no_willingness_to_correct_named_defect_is_explicit_but_negation_is_not():
    assert has_explicit_no_correction('本中心通知補正，後電話確認申請人目前無補正請求標的之意願。')
    assert not has_explicit_no_correction('本中心通知補正，申請人並非無補正請求標的之意願。')
    assert has_explicit_no_correction('本中心通知補正，確認申請人無補正-第2頁，共2頁-請求標的之意願。')

def test_explicit_refusal_and_no_receipt_synonyms_do_not_mean_partial_response():
    for statement in ['申請人表示不再補正。','申請人告知不會再補資料。','迄今仍未收訖申請人補正前揭文件。','經申請人表明不再提出前揭資料。']:
        assert has_explicit_no_correction('本中心已通知申請人補正具體請求及相關資料。'+statement)
    assert not has_explicit_no_correction('本中心通知補正，申請人並未表示不再補正。')

def test_unfilled_application_is_distinct_from_existing_form_with_missing_request():
    make=lambda t:[dict(text=t,snippet_id='a',page=1,start=0,end=len(t),context_role='case_fact')]
    assert defect_source_supported(make('因其未填載評議申請書，亦未提供身分證。'),'欠缺評議申請書','initial')
    assert not defect_source_supported(make('申請書已簽名，僅未填載請求標的。'),'欠缺評議申請書','initial')

def test_correction_only_retry_preserves_other_unresolved_tasks():
    from foi_details.task_provider import TaskOllamaProvider
    from foi_details.tasks import empty_proposal
    from foi_details.pipeline import validate_proposal
    text='本中心通知補正，申請人未為補正，尚未提出身分證明文件。'
    cs=[dict(text=text,snippet_id='a',page=1,start=0,end=len(text),context_role='case_fact')]
    raw=empty_proposal('R01');raw['remaining_defects']=['欠缺身分證明文件'];calls=[]
    def exchange(body):
        calls.append(json.loads(body['messages'][1]['content'])['task']['task_id'])
        return {'message':{'content':json.dumps({'fields':{'補正結果':'未補正'},'evidence':{'補正結果':['a']}},ensure_ascii=False)}}
    result=TaskOllamaProvider(transport=exchange,max_attempts=1)('R01',cs,{'title':'規則','rows':[]},repair_candidate=raw,repair_task_ids=['correction'])
    assert calls==['correction']
    assert result.proposal['initial_defects']==[]
    assert validate_proposal('R01',result.proposal,cs)[2]

def test_unknown_correction_is_retried_when_remaining_defects_were_repaired():
    from foi_details.task_provider import TaskOllamaProvider
    from foi_details.tasks import empty_proposal
    text='申請人最初未載明具體請求標的，本中心通知補正，申請人未為補正，仍未提出具體請求標的。'
    cs=[dict(text=text,snippet_id='a',page=1,start=0,end=len(text),context_role='case_fact')]
    raw=empty_proposal('R01');raw['initial_defects']=['請求標的不明確'];raw['remaining_defects']=['請求標的不明確','欠缺身分證明文件'];raw['fields']['補正結果']='無法判斷'
    raw['evidence']={f:['a'] for f in raw['fields']};calls=[]
    def exchange(body):
        ident=json.loads(body['messages'][1]['content'])['task']['task_id'];calls.append(ident)
        if ident=='correction':answer={'fields':{'補正結果':'未補正' if calls.count('correction')==2 else '無法判斷'},'evidence':{'補正結果':['a']}}
        else:answer={'fields':{'最終剩餘缺失':None},'remaining_defects':['請求標的不明確'],'evidence':{'最終剩餘缺失':['a']}}
        return {'message':{'content':json.dumps(answer,ensure_ascii=False)}}
    result=TaskOllamaProvider(transport=exchange)('R01',cs,{'title':'規則','rows':[]},repair_candidate=raw,repair_task_ids=['remaining','correction'])
    assert calls==['correction','remaining','correction']
    assert result.proposal['fields']['補正結果']=='未補正'

def test_explicit_refusal_proof_chain_keeps_cross_page_continuation():
    from foi_details.correction_phrases import no_correction_source_chains
    a='本中心通知補正，申請人無補正';b='-第2頁，共2頁-\n請求標的之意願。'
    cs=[dict(text=a,snippet_id='a',page=1,start=0,end=len(a),context_role='case_fact'),dict(text=b,snippet_id='b',page=2,start=0,end=len(b),context_role='case_fact')]
    assert no_correction_source_chains(cs)==[['a','b']]
    cs[1]['page']=3
    assert not no_correction_source_chains(cs)
