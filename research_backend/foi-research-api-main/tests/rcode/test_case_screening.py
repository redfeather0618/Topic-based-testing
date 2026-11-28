"""Case拆分遵循原規則；合成測試不代表真實模型驗收。"""
import copy
import pytest
from foi_cases.core import validate,common_rules,human_reference


def chunks():
    return [
        {'snippet_id':'q1','page':1,'start':0,'end':14,'text':'申請人請求返還扣款及賠償損失。','kind':'reasons','context_role':'case_fact'},
        {'snippet_id':'a1','page':1,'start':14,'end':47,'text':'返還扣款部分未先申訴，依金保法第24條第2項第3款不予受理。','kind':'reasons','context_role':'case_fact'},
        {'snippet_id':'q2','page':1,'start':47,'end':63,'text':'另請求提供公司內部調查資料。','kind':'reasons','context_role':'case_fact'},
        {'snippet_id':'a2','page':1,'start':63,'end':94,'text':'內部調查資料非屬金融消費爭議，依金保法第24條第2項第2款不受理。','kind':'reasons','context_role':'case_fact'},
        {'snippet_id':'law','page':1,'start':94,'end':130,'text':'按金保法第24條第2項第1至9款，申請評議有各款情形應不受理。','kind':'reasons','context_role':'statute_template'},
    ]


def candidate():
    return {'cases':[
        {'request_quote':'請求返還扣款及賠償損失','request_refs':['q1'],'case_result':'不受理','result_refs':['a1'], 'codes':[{'r_code':'R03','refs':['a1']}],'condition_quote':None,'condition_refs':[]},
        {'request_quote':'請求提供公司內部調查資料','request_refs':['q2'],'case_result':'不受理','result_refs':['a2'], 'codes':[{'r_code':'R02','refs':['a2']}],'condition_quote':None,'condition_refs':[]},
    ],'issues':[]}


def test_separate_requests_keep_distinct_codes_and_derived_case_ids():
    out=validate(candidate(),chunks(),['115-1'],['R02','R03'],[])
    assert out['validation_errors']==[]
    assert [c['case_id'] for c in out['cases']]==['115-1-C1','115-1-C2']
    assert [c['final_r_codes'] for c in out['cases']]==[['R03'],['R02']]
    assert all(c['case_count']==2 and c['formal_case_mapping'] is False for c in out['cases'])


def test_multi_codes_do_not_force_multiple_cases():
    p=candidate();p['cases'][0]['codes']+=p['cases'][1]['codes'];p['cases'][0]['result_refs']+=['a2'];p['cases'][0]['request_refs']+=['q2'];p['cases'][0]['request_quote']='請求返還扣款及賠償損失';p['cases']=p['cases'][:1]
    out=validate(p,chunks(),['115-1'],['R02','R03'],[])
    assert len(out['cases'])==1 and out['cases'][0]['final_r_codes']==['R02','R03']


@pytest.mark.parametrize('mutation,error',[
    (lambda p:p['cases'][0].update(request_quote='請求退還不存在的保險費'),'REQUEST_NOT_IN_SOURCE'),
    (lambda p:p['cases'][0]['codes'][0].update(refs=['law']),'TEMPLATE_CODE_EVIDENCE'),
    (lambda p:p['cases'][0]['codes'][0].update(refs=['missing']),'INVALID_REFERENCE'),
    (lambda p:p['cases'][0].update(case_result='受理'),'RESULT_CONFLICT'),
    (lambda p:p['cases'][0].update(condition_quote='假設未曾申訴',condition_refs=['a1']),'CONDITION_NOT_IN_SOURCE'),
])
def test_invalid_case_evidence_is_not_promoted(mutation,error):
    p=candidate();mutation(p);out=validate(p,chunks(),['115-1'],['R02','R03'],[])
    assert any(error in flag for flag in out['validation_errors'])
    assert out['status']=='needs_review'


def test_combined_numbers_are_not_automatically_counted_or_given_fake_case_id():
    out=validate(candidate(),chunks(),['115-1','115-2','115-3'],['R02','R03'],[])
    assert len(out['cases'])==2
    assert all(c['case_id'] is None for c in out['cases'])
    assert 'COMBINED_DOCUMENT_IDENTIFIER' in out['validation_errors']


def test_document_code_omission_keeps_review_status():
    p=candidate();p['cases']=p['cases'][:1]
    out=validate(p,chunks(),['115-1'],['R02','R03'],[])
    assert 'DOCUMENT_CODE_NOT_COVERED:R02' in out['validation_errors']


def test_splitting_same_request_only_by_code_is_rejected():
    p=candidate();p['cases'][1]['request_quote']=p['cases'][0]['request_quote'];p['cases'][1]['request_refs']=['q1']
    assert 'DUPLICATE_REQUEST_SCOPE' in validate(p,chunks(),['115-1'],['R02','R03'],[])['validation_errors']


def test_existing_reviewed_human_main_is_reused_without_provider():
    cases=[{'annotation_document_id':'115-1','case_id':'115-1-C1','case_content':'原人工請求','case_result':'不受理','annotation_status':'已完成','review_status':'已完成','supported_r_labels':{'R03':'YES'}}]
    before=copy.deepcopy(cases);result=human_reference(cases,['115-1'])
    assert result['cases'][0]['case_content']=='原人工請求'
    assert result['result_source']=='human_existing_reference' and result['human_review_status']=='not_performed'
    assert cases==before


def test_missing_rule_source_cannot_be_replaced_by_invented_rules():
    with pytest.raises(ValueError,match='CASE_RULE_SOURCE_UNAVAILABLE'):common_rules(None)


def test_judge_receives_server_derived_columns_and_actual_code_definitions():
    import json
    from types import SimpleNamespace
    from foi_cases.provider import judge_messages
    source=SimpleNamespace(snapshot={'sheets':[{'title':'標註規則與欄位說明','values':[[f'G{i:02}','規則'] for i in range(1,12)]+[['R09','其他主管機關規定之情形']]}]})
    rules=common_rules(source)
    assert any(r['cells'][0]=='R09' for r in rules)
    out=validate(candidate(),chunks(),['115-1'],['R02','R03'],[])
    payload=json.loads(judge_messages(out,candidate(),chunks(),rules)[1]['content'])
    assert payload['candidate_cases'][0]['case_id']=='115-1-C1'
    assert payload['candidate_cases'][0]['case_content']


def test_request_options_are_original_requests_not_decision_boilerplate():
    from foi_cases.requests import request_options,assemble
    cs=chunks();opts=request_options(cs)
    request=next(o for o in opts if '請求提供公司內部調查資料' in o['text'])
    p=candidate();first=p['cases'][0];first.pop('request_quote');first.pop('request_refs');first['request_selection']=[request['option_id']]
    assembled=assemble({'cases':[first],'issues':[]},opts)
    assert assembled['cases'][0]['request_quote']=='請求提供公司內部調查資料'
    assert assembled['cases'][0]['request_refs']==['q2']
    assert not any('應不受理' in o['text'] for o in opts)

def test_context_limit_does_not_silently_send_truncated_document(monkeypatch):
    import foi_cases.provider as mod
    provider=mod.CaseProvider.__new__(mod.CaseProvider);provider.model='synthetic';provider.digest='synthetic';provider.base='http://127.0.0.1:11434';provider.timeout=10
    monkeypatch.setattr(mod,'urlopen',lambda *a,**k:pytest.fail('超出容量不應呼叫模型'))
    _,record=provider.chat([{'role':'user','content':'原文'*30000}],{'type':'object'})
    assert record['error_type']=='CASE_CONTEXT_LIMIT' and record['http_requested'] is False

def test_correction_notice_document_list_is_not_applicant_request():
    from foi_cases.requests import request_options
    text='本中心通知申請人補正具體請求標的、申請人身分證影本及相關佐證資料。'
    cs=[{'snippet_id':'q1','page':1,'start':0,'end':len(text),'text':text,'kind':'reasons','context_role':'case_fact'},chunks()[1]]
    assert not any('身分證影本' in o['text'] for o in request_options(cs))
    p=candidate();p['cases']=p['cases'][:1];p['cases'][0]['request_quote']='請求標的、申請人身分證影本及相關佐證資料'
    assert 'CORRECTION_NOTICE_AS_REQUEST' in validate(p,cs,['115-1'],['R03'],[])['validation_errors']

def test_numbered_payment_and_refund_are_distinct_request_options_not_one_case_by_default():
    from foi_cases.requests import request_options
    t='申請人請求：1.請求相對人給付治療費35000元。2.就溢繳保費部分，請求返還全部保費。'
    q={'snippet_id':'q1','page':1,'start':0,'end':len(t),'text':t,'kind':'reasons','context_role':'case_fact'}
    opts=request_options([q]);assert any(o['text']=='請求相對人給付治療費35000元' for o in opts)
    refund='就溢繳保費部分，請求返還全部保費'
    assert any(o['text']==refund for o in opts)
    p=candidate();p['cases']=p['cases'][:1];p['cases'][0].update(request_quote='請求相對人給付治療費35000元；'+refund,request_parts=['請求相對人給付治療費35000元',refund])
    assert 'INDEPENDENT_REQUEST_ACTIONS_REQUIRE_SPLIT_REVIEW' in validate(p,[q,chunks()[1]],['115-1'],['R03'],[])['validation_errors']

def test_global_other_case_conclusion_cannot_add_code_to_financial_request():
    p=candidate();p['cases'][0]['codes'].append({'r_code':'R02','refs':['a2']})
    flags=validate(p,chunks(),['115-1'],['R02','R03'],[])['validation_errors']
    assert 'CASE_SPECIFIC_CODE_EVIDENCE_REQUIRED:R02:C1' in flags
    out=validate(p,chunks(),['115-1'],['R02','R03'],[])
    assert out['cases'][0]['r_code_results']['R03']=='YES'
    assert out['cases'][0]['r_code_results']['R02']=='UNCLEAR'
