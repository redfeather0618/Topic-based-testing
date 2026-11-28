"""已通過的完整證據不可因新生成的最短組合提示而被重做。"""
import copy
import pytest
from foi_details.contract import FIELDS
from foi_details.pipeline import validate_proposal
from foi_details.task_provider import TaskOllamaProvider

@pytest.mark.parametrize('code,label,text',[
 ('R06','必要共同權利人未全體申請','申請人未以全體繼承人為申請人提起評議申請，本件申請人當事人不適格。'),
 ('R09','定價政策範圍','本件申請人爭執費率釐定，核屬定價政策範圍，依第24條第2項第9款不予受理。'),
])
def test_valid_multi_snippet_support_is_reused_without_generation(code,label,text):
    chunks=[{'snippet_id':f'p{p}-0','page':p,'start':0,'end':len(text),'text':text,'context_role':'case_fact'} for p in (1,2)]
    raw={'fields':dict.fromkeys(FIELDS[code]),'evidence':{f:[] for f in FIELDS[code]},'scenario_selection':[label],'scenario_support':[{'scenario':label,'snippet_ids':['p1-0','p2-0']}],'field_selections':{f:([] if f=='適用條件' else ['p1-0']) for f in FIELDS[code] if f not in ('程序情境類型','不適格對象')}}
    if code=='R06':raw.update(party_selection='申請人',party_evidence=['p1-0'])
    assert not validate_proposal(code,raw,chunks)[2]
    before=copy.deepcopy(raw);calls=[]
    def forbidden(_):calls.append(1);raise AssertionError('已通過資料不應生成')
    result=TaskOllamaProvider(transport=forbidden)(code,chunks,{'title':'規則','rows':[]},repair_candidate=raw)
    assert not calls and result.proposal==before and not result.task_errors
    assert all(t['status'] in ('reused','validated') for t in result.task_results)

def test_invalid_support_is_not_granted_reuse():
    code='R09';text='申請人只有一般要求，尚無本件適用定價政策的判斷。'
    chunks=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]
    raw={'fields':dict.fromkeys(FIELDS[code]),'evidence':{f:[] for f in FIELDS[code]},'scenario_selection':['定價政策範圍'],'scenario_support':[{'scenario':'定價政策範圍','snippet_ids':['p1-0']}],'field_selections':{f:([] if f=='適用條件' else ['p1-0']) for f in FIELDS[code] if f!='程序情境類型'}}
    assert validate_proposal(code,raw,chunks)[2]
    calls=[]
    def invalid(_):calls.append(1);return {'message':{'content':'{}'}}
    result=TaskOllamaProvider(transport=invalid,max_attempts=1)(code,chunks,{'title':'規則','rows':[]},repair_candidate=raw)
    assert calls and next(t for t in result.task_results if t['task_id']=='scenario')['status']=='needs_review'
