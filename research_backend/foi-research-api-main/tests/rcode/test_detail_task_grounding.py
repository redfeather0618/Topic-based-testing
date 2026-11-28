"""任務輸入必須允許保留合法來源，並阻止錯誤日期配對。"""
import copy
import pytest
from foi_details.tasks import task_schema,tasks_for,schema_errors
from foi_details.provider import OllamaProvider
from foi_details.guards import silent_nonacceptance
from foi_details.dates import resolve_dates
from foi_details.task_provider import TaskOllamaProvider
from foi_details.contract import FIELDS
import json

def chunks(text):
    return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]

def test_date_schema_rejects_cross_role_date_and_snippet_pair():
    cs=chunks('申請人於民國114年1月2日提出申訴，於114年1月8日提出評議。')
    schema,_,_=OllamaProvider().prepare('R04',cs,{'title':'規則','rows':[]})
    spec=task_schema('R04',tasks_for('R04')[0],schema,cs)
    good={'date_events':[{'event_type':'complaint','raw_date':'民國114年1月2日','snippet_id':'p1-0'}]}
    assert not schema_errors(good,spec)
    bad=copy.deepcopy(good);bad['date_events'][0]['raw_date']='114年1月8日'
    assert schema_errors(bad,spec)

@pytest.mark.parametrize('text',[
 '申請人未於評議決定書送達之次日起十個工作日內回覆本中心表明接受評議決定之意思而評議不成立。',
 '嗣因申請人未於期間內以書面表示同意故評議不成立。',
])
def test_timed_silence_equivalents(text):
    assert silent_nonacceptance(text)

def test_absence_of_acceptance_alone_does_not_invent_timed_silence():
    assert not silent_nonacceptance('嗣雙方未接受評議決定而評議不成立。')
    assert not silent_nonacceptance('申請人已明示拒絕接受評議決定而不成立。')

def test_angle_downsame_calendar_is_not_lost():
    cs=chunks('申請人於民國<下同>114年1月2日提出申訴，於114年1月8日提出評議。')
    result=resolve_dates('R04',[
      {'event_type':'complaint','raw_date':'民國<下同>114年1月2日','snippet_id':'p1-0'},
      {'event_type':'evaluation_submitted','raw_date':'114年1月8日','snippet_id':'p1-0'},
    ],cs)
    assert not result['errors']
    assert result['fields']['申訴日期']=='2025-01-02'

def test_repair_schema_accepts_retained_valid_multi_source_support():
    text='無非係請求金管會予以懲處，然事涉相對人內部行政及人事事項，非屬金融消費爭議。'
    cs=chunks(text)+[{**chunks(text)[0],'snippet_id':'p2-0','page':2}]
    kept='內部行政、經營管理或人事事項';added='要求主管機關行政監督或裁罰'
    raw={'fields':dict.fromkeys(FIELDS['R02']),'evidence':{f:[] for f in FIELDS['R02']},'scenario_selection':[kept],'scenario_support':[{'scenario':kept,'snippet_ids':['p1-0','p2-0']}],'field_selections':{'本次請求範圍':['p1-0'],'判斷理由':['p1-0'],'適用條件':[]}}
    calls=[]
    def exchange(body):
        answer={'fields':{'程序情境類型':None},'evidence':{'程序情境類型':[]},'scenario_selection':[kept,added],'scenario_support':raw['scenario_support']+[{'scenario':added,'snippet_ids':['p1-0']}]}
        from tests.rcode.test_scenario_decision_task import scenario_answer
        answer=scenario_answer('R02',[kept,added],{kept:['p1-0','p2-0'],added:['p1-0']})
        calls.append(schema_errors(answer,body['format']))
        return {'message':{'content':json.dumps(answer,ensure_ascii=False)}}
    result=TaskOllamaProvider(transport=exchange)('R02',cs,{'title':'規則','rows':[]},repair_candidate=raw)
    assert calls==[[]]
    assert not result.task_errors

def test_unclear_request_equivalent_is_available_to_model():
    from foi_details.procedures import PATTERNS,r01_fact_view
    import re
    assert re.search(PATTERNS['請求標的不明確'],r01_fact_view('本中心無法確切得知本案申請人欲主張為何。'))

def test_refusal_to_correct_is_not_an_actual_correction():
    from foi_details.procedures import model_contract
    cs=chunks('本中心通知申請人補正具體請求標的，惟申請人表示已無補正意願，故未予受理。')
    schema,_=model_contract('R01',cs)
    # 補正結果的正式允許值必須包含原文支持的未補正。
    def enums(s):
        if isinstance(s,dict):
            return [s['enum']] if 'enum' in s else sum((enums(v) for v in s.values()),[])
        if isinstance(s,list):return sum((enums(v) for v in s),[])
        return []
    assert any('未補正' in e for e in enums(schema))

def test_summary_evidence_order_is_source_order_not_model_list_order():
    from foi_details.summaries import summary_candidates
    from foi_details.pipeline import validate_proposal
    a='三、申請人主張持有信用卡，';b='因遭盜刷，請求確認債權不存在。';c='四、經查，雙方已就本件信用卡盜刷交易成立和解。'
    cs=[{'snippet_id':'a','page':1,'start':0,'end':len(a),'text':a},
        {'snippet_id':'b','page':1,'start':len(a),'end':len(a+b),'text':b},
        {'snippet_id':'c','page':2,'start':0,'end':len(c),'text':c}]
    candidates=summary_candidates(cs)
    raw={'fields':{'既有程序類型':'和解成立','既有程序處理內容':None},'missing':[],
        'evidence':{'既有程序類型':['c'],'既有程序處理內容':['a','c']},
        'summary_selection':[x['candidate_id'] for x in candidates]}
    flags=validate_proposal('R08',raw,cs)[2]
    assert 'SUMMARY_SUPPORT_REVIEW:既有程序處理內容' not in flags

def test_generated_extractive_task_has_only_one_evidence_channel():
    cs=chunks('本件請求調降保費，核屬定價政策範圍，不予受理。')
    schema,_,_=OllamaProvider().prepare('R09',cs,{'title':'規則','rows':[]})
    task=next(t for t in tasks_for('R09') if t.task_id=='request')
    spec=task_schema('R09',task,schema,cs)
    good={'source_snippet_ids':['p1-0']}
    assert not schema_errors(good,spec)
    bad=copy.deepcopy(good);bad['evidence']={'本次請求範圍':['p1-0']}
    assert schema_errors(bad,spec)

def test_line_wrapped_complaint_word_is_still_present():
    from foi_details.pipeline import validate_proposal
    text='申請人未向本案相對人先行申\n訴。'
    raw={'fields':{'先行申訴缺失類型':'無本案先行申訴紀錄'},'evidence':[{'snippet_id':'p1-0','fields':['先行申訴缺失類型']}],'missing':[]}
    assert 'COMPLAINT_EVIDENCE_REVIEW' not in validate_proposal('R03',raw,chunks(text))[2]

def test_contract_signature_is_not_an_evaluation_form_defect():
    from foi_details.procedures import PATTERNS,r01_fact_view
    import re
    text='申請人主張專業客戶申請書未經本人親簽，且印鑑非本人蓋用。惟本中心通知補正評議申請書之身分證影本。'
    assert not re.search(PATTERNS['欠缺簽名或蓋章'],r01_fact_view(text))
    assert re.search(PATTERNS['欠缺簽名或蓋章'],r01_fact_view('申請人未於評議申請書簽名，本中心通知其補正。'))

def test_heir_identity_documents_are_available_as_identity_defect():
    from foi_details.procedures import PATTERNS,r01_fact_view
    import re
    assert re.search(PATTERNS['欠缺身分證明文件'],r01_fact_view('申請人提出本件評議申請時並未檢附除戶戶籍謄本及相關繼承人戶籍資料。'))

def test_r07_silence_option_requires_source_observation():
    cs=chunks('本件前案雙方未接受評議決定而評議不成立，故再申請同一事件不予受理。')
    schema,_,_=OllamaProvider().prepare('R07',cs,{'title':'規則','rows':[]})
    spec=task_schema('R07',tasks_for('R07')[0],schema,cs)
    answer={'fields':{'前案終結情形':'未表示接受而不成立'},'evidence':{'前案終結情形':['p1-0']}}
    assert schema_errors(answer,spec)
    answer['fields']['前案終結情形']='無法判斷'
    assert not schema_errors(answer,spec)

def test_applicant_rhetorical_condition_does_not_become_adopted_condition():
    from foi_details.procedures import check_values
    text='申請人主張即使市場利率上升，保單宣告利率仍未調升，請求補發回饋金。惟查，本件爭執保單宣告利率，核屬定價政策範圍，應不予受理。'
    fields={'程序情境類型':'定價政策範圍','本次請求範圍':text,'判斷理由':text,'適用條件':None,'適用依據':'金融消費者保護法第24條第2項第9款'}
    evidence=[{**chunks(text)[0],'quote':text,'fields':list(fields)}]
    assert 'CONDITION_SCOPE_MISSING:適用條件' not in check_values('R09',fields,evidence,all_chunks=chunks(text))

def test_installment_settlement_has_concrete_scope_candidates():
    from foi_details.summaries import summary_candidates
    cs=chunks('三、申請人因課程契約爭議，請求相對人暫停收取分期款項及停止催收。\n四、經查，雙方已就本件分期付款契約達成和解，申請人不負繳納剩餘分期款項之義務。')
    candidates=summary_candidates(cs)
    assert any(c['scope_hint'] for c in candidates)
    assert any(c['current_request_hint'] for c in candidates)

def test_scenario_task_does_not_accept_parallel_legacy_evidence():
    cs=chunks('本件係爭執保費釐定，核屬定價政策範圍。')
    schema,_,_=OllamaProvider().prepare('R09',cs,{'title':'規則','rows':[]})
    spec=task_schema('R09',tasks_for('R09')[0],schema,cs)
    answer={'fields':{'程序情境類型':None},'evidence':{'程序情境類型':['p1-0']},'scenario_selection':['定價政策範圍'],'scenario_support':[{'scenario':'定價政策範圍','snippet_ids':['p1-0']}]}
    assert schema_errors(answer,spec)

def test_other_code_citation_does_not_discard_separate_adopted_reason():
    from foi_details.procedures import exclusive_other_code
    mixed='本件申請人爭執保費計算，應屬保險商品定價政策範疇。另要求監督商品屬行政權限，非屬民事爭議，依金融消費者保護法第24條第2項第2款不予受理。'
    assert not exclusive_other_code(mixed,'R09')
    pure='本件只請求監督商品。金融消費者保護法第24條第2項第2款所定非屬金融消費爭議，應不予受理。'
    assert exclusive_other_code(pure,'R09')

def test_conditional_obu_regulator_letter_is_available_as_own_reason():
    from foi_details.procedures import scenario_witness_ids
    text='是縱以該境外公司名義提起評議申請，依前揭金融監督管理委員會101年9月17日金管法字第1010070279號書函意旨，OBU與國內一般金融服務業尚有不同，應不適用金保法之規定，併予敘明。'
    assert scenario_witness_ids(chunks(text),'依主管機關函示認定本案不適用')==['p1-0']

def test_r07_silence_answer_requires_complete_causal_evidence():
    a='申請人未於送達之次日起十個工作日內回覆本中心表明接受評議決定之';b='意思而評議不成立。'
    cs=[{'snippet_id':'a','page':1,'start':0,'end':len(a),'text':a},
        {'snippet_id':'b','page':2,'start':0,'end':len(b),'text':b}]
    schema,_,_=OllamaProvider().prepare('R07',cs,{'title':'規則','rows':[]})
    spec=task_schema('R07',tasks_for('R07')[0],schema,cs)
    answer={'fields':{'前案終結情形':'未表示接受而不成立'},'evidence':{'前案終結情形':['b']}}
    assert schema_errors(answer,spec)
    answer['evidence']['前案終結情形']=['a','b']
    assert not schema_errors(answer,spec)

def test_complaint_type_evidence_cannot_only_select_closing_clause():
    cs=chunks('申請人未先向相對人申訴。')+[{'snippet_id':'end','page':2,'start':0,'end':7,'text':'決定如主文。'}]
    schema,_,_=OllamaProvider().prepare('R03',cs,{'title':'規則','rows':[]})
    spec=task_schema('R03',tasks_for('R03')[-1],schema,cs)
    assert spec['properties']['evidence']['properties']['先行申訴缺失類型']['enum']==[['p1-0']]
    answer={'fields':{'先行申訴缺失類型':'無本案先行申訴紀錄'},'evidence':{'先行申訴缺失類型':['end']}}
    assert schema_errors(answer,spec)

def test_supplementary_statement_and_materials_is_actual_response():
    from foi_details.procedures import has_correction_response,r01_fact_view,PATTERNS
    import re
    assert has_correction_response('本中心通知補正，嗣經申請人提出補充陳述及資料，本中心於115年5月22日收文。')
    assert not has_correction_response('本中心通知申請人提出補充陳述及資料，惟尚未提出。')
    assert not has_correction_response('申請人承諾將於期限內提出補充陳述及資料。')
    assert not re.search(PATTERNS['欠缺簽名或蓋章'],r01_fact_view('申請人主張見證人未於契約變更申請文件之見證欄位簽名，反而簽署於要保人欄位。'))

def test_conditional_reason_schema_requires_its_source():
    text='縱以該境外公司名義提起評議，依前揭金融監督管理委員會101年9月17日金管法字第1010070279號書函意旨，OBU與國內一般金融服務業尚有不同，應不適用金保法。'
    cs=chunks(text)
    schema,_,_=OllamaProvider().prepare('R09',cs,{'title':'規則','rows':[]})
    task=next(t for t in tasks_for('R09') if t.task_id=='condition')
    spec=task_schema('R09',task,schema,cs)
    answer={'source_snippet_ids':[]}
    assert schema_errors(answer,spec)
    answer['source_snippet_ids']=['p1-0']
    assert not schema_errors(answer,spec)

def test_final_request_and_guardian_consent_defects_have_source_patterns():
    from foi_details.procedures import PATTERNS
    import re
    assert re.search(PATTERNS['請求標的不明確'],'評議申請書所列請求實非均具體、明確、特定及適於強制執行。')
    assert re.search(PATTERNS['欠缺必要同意文件'],'亦無乙○○君同意並代理甲○○君提出評議申請之評議申請書。')

def test_later_defect_cannot_be_reported_as_observed_initial_defect():
    from foi_details.procedures import check_values
    text='本中心通知申請人補正具體請求標的，嗣經申請人提出補充陳述及資料，然仍未檢附身分證影本。'
    fields={'初始程式缺失':'欠缺身分證明文件','最終剩餘缺失':'欠缺身分證明文件','補正結果':'補正不足'}
    evidence=[{**chunks(text)[0],'quote':text,'fields':list(fields)}]
    assert 'INITIAL_DEFECT_NOT_OBSERVED:初始程式缺失:欠缺身分證明文件' in check_values('R01',fields,evidence,all_chunks=chunks(text))

def test_projected_r01_schema_drops_impossible_branches_instead_of_allowing_empty():
    text='本中心通知申請人補正具體請求標的，嗣經申請人提出補充陳述及資料，然仍未檢附身分證影本。'
    cs=chunks(text);schema,_,_=OllamaProvider().prepare('R01',cs,{'title':'規則','rows':[]})
    spec=task_schema('R01',tasks_for('R01')[0],schema,cs)
    answer={'fields':{'初始程式缺失':None},'evidence':{'初始程式缺失':['p1-0']},'initial_defects':[]}
    assert schema_errors(answer,spec)
    answer['initial_defects']=['請求標的不明確']
    assert not schema_errors(answer,spec)

def test_wrong_correction_label_does_not_rewrite_supported_defect_lists():
    from foi_details.pipeline import validate_proposal
    text='本中心通知申請人補正具體請求標的及身分證正反面影本，嗣經申請人提出補正資料，惟仍未記載具體請求標的。'
    cs=chunks(text)
    raw={'fields':{'初始程式缺失':None,'最終剩餘缺失':None,'補正結果':'補正不足'},'initial_defects':['請求標的不明確','欠缺身分證明文件'],'remaining_defects':['請求標的不明確'],'missing':[],'evidence':{f:['p1-0'] for f in FIELDS['R01']}}
    assert validate_proposal('R01',raw,cs)[2]==['R01_CORRECTION_CONFLICT:補正結果']
    calls=[]
    def exchange(body):
        calls.append(json.loads(body['messages'][1]['content'])['task']['task_id'])
        return {'message':{'content':json.dumps({'fields':{'補正結果':'部分補正'},'evidence':{'補正結果':['p1-0']}},ensure_ascii=False)}}
    result=TaskOllamaProvider(transport=exchange)('R01',cs,{'title':'規則','rows':[]},repair_candidate=raw)
    assert calls==['correction']
    assert result.proposal['remaining_defects']==raw['remaining_defects']
    assert not result.task_errors

def test_initial_notice_alone_does_not_prove_defect_remained_after_response():
    from foi_details.procedures import check_values
    text='本中心通知補正具體請求標的及身分證正反面影本，嗣經申請人提出補正資料，惟仍未記載具體請求標的。'
    fields={'初始程式缺失':'請求標的不明確；欠缺身分證明文件','最終剩餘缺失':'請求標的不明確；欠缺身分證明文件','補正結果':'補正不足'}
    proof=[{**chunks(text)[0],'quote':text,'fields':list(fields)}]
    assert 'REMAINING_DEFECT_NOT_OBSERVED:最終剩餘缺失:欠缺身分證明文件' in check_values('R01',fields,proof,all_chunks=chunks(text))

def test_final_defects_cannot_omit_explicit_remaining_identity_document():
    from foi_details.procedures import check_values
    text='本中心通知申請人補正具體請求標的，嗣經申請人提出補充資料，惟請求標的仍不明確，亦未檢附身分證正反面影本。'
    fields={'初始程式缺失':'請求標的不明確','最終剩餘缺失':'請求標的不明確','補正結果':'補正不足'}
    proof=[{**chunks(text)[0],'quote':text,'fields':list(fields)}]
    assert 'R01_AVAILABLE_DEFECT_OMITTED:最終剩餘缺失:欠缺身分證明文件' in check_values('R01',fields,proof,all_chunks=chunks(text))

def test_remaining_task_schema_requires_all_observed_remaining_defects():
    text='本中心通知申請人補正具體請求標的，嗣經申請人提出補充資料，惟請求標的仍不明確，亦未檢附身分證正反面影本。'
    cs=chunks(text);schema,_,_=OllamaProvider().prepare('R01',cs,{'title':'規則','rows':[]})
    spec=task_schema('R01',tasks_for('R01')[-1],schema,cs)
    answer={'fields':{'最終剩餘缺失':None},'evidence':{'最終剩餘缺失':['p1-0']},'remaining_defects':['請求標的不明確']}
    assert schema_errors(answer,spec)
    answer['remaining_defects'].append('欠缺身分證明文件')
    assert not schema_errors(answer,spec)
