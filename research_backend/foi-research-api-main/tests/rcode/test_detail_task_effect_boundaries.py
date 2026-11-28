"""效果測試逐段自審發現的既有規則邊界，不增正式細分類別。"""
import pytest
from foi_details.guards import semantic_flags
from foi_details.contract import FIELDS
from foi_details.pipeline import validate_proposal

SILENT='申請人未於前開時限內表明接受或拒絕前開評議決定之意思，應視為拒絕接受而評議不成立。'
def prior_flags(kind,text):
    fields={'前案終結情形':kind,'同一事件判斷基礎':None,'本案新增／差異事項':'無法判斷'}
    return semantic_flags('R07',fields,[{'quote':text,'fields':['前案終結情形']}],[])

def test_silent_deemed_refusal_is_not_explicit_rejection():
    assert 'PRIOR_RESULT_NOT_EXPLICIT:前案終結情形' in prior_flags('明示拒絕而不成立',SILENT)

def test_equivalent_timed_silence_supports_original_t01():
    assert not prior_flags('未表示接受而不成立',SILENT)

def test_explicit_rejection_is_not_silence():
    assert 'PRIOR_RESULT_FIELD_EVIDENCE_REVIEW:前案終結情形' in prior_flags('未表示接受而不成立','申請人已回函明確表示拒絕接受評議決定，前案評議不成立。')
    assert not prior_flags('明示拒絕而不成立','申請人已回函明確表示拒絕接受評議決定，前案評議不成立。')

def test_quoted_general_silence_rule_is_not_current_case_fact():
    flags=prior_flags('未表示接受而不成立','按「申請人逾期未回覆表示接受，應視為拒絕而不成立。」本件申請人已明確回函拒絕。')
    assert 'PRIOR_RESULT_FIELD_EVIDENCE_REVIEW:前案終結情形' in flags

def test_r02_keeps_both_administrative_request_and_internal_scope():
    text='另就洩漏個資部分，無非係請求金管會予以懲處，然因此事涉相對人公司內部如何調查、是否處分相關業務員、內部人事及經營管理等行政事項，非屬金融消費爭議。'
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]
    label='內部行政、經營管理或人事事項'
    raw={'fields':dict.fromkeys(FIELDS['R02']),'evidence':{f:[] for f in FIELDS['R02']},'scenario_selection':[label],'scenario_support':[{'scenario':label,'snippet_ids':['p1-0']}],'field_selections':{'本次請求範圍':['p1-0'],'判斷理由':['p1-0'],'適用條件':[]}}
    assert 'AVAILABLE_SCENARIO_OMITTED:要求主管機關行政監督或裁罰' in validate_proposal('R02',raw,cs)[2]
    raw['scenario_selection'].append('要求主管機關行政監督或裁罰');raw['scenario_support'].append({'scenario':'要求主管機關行政監督或裁罰','snippet_ids':['p1-0']})
    assert not validate_proposal('R02',raw,cs)[2]

@pytest.mark.parametrize('text',[
 '本件請求保險公司理賠，並提到曾向金管會申訴；並無要求主管機關裁罰。',
 '按金融監督管理委員會相關規定，主管機關得予裁罰。本件只要求公司處分業務員，核屬內部人事事項。',
 '申請人要求金管會不要裁罰金融服務業，本案並無要求行政懲處。',
])
def test_generic_regulator_name_does_not_require_punishment_scenario(text):
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]
    label='內部行政、經營管理或人事事項'
    raw={'fields':dict.fromkeys(FIELDS['R02']),'evidence':{f:[] for f in FIELDS['R02']},'scenario_selection':[label],'scenario_support':[{'scenario':label,'snippet_ids':['p1-0']}],'field_selections':{'本次請求範圍':['p1-0'],'判斷理由':['p1-0'],'適用條件':[]}}
    assert 'AVAILABLE_SCENARIO_OMITTED:要求主管機關行政監督或裁罰' not in validate_proposal('R02',raw,cs)[2]
