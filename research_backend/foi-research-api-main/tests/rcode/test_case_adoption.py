"""原草稿只在新規則重驗及欄位／引文完全相同時承接。"""
import copy,json,hashlib
from foi_cases.core import validate
from foi_cases.adoption import adopt_existing,_previous

def previous(tmp_path,bad=False):
    _previous.cache_clear();doc='doc-'+'a'*64
    texts=['申請人請求退還扣款。','因未先申訴，依金保法第24條第2項第3款應不受理。']
    if bad:texts[0]='本中心通知補正請求標的、申請人身分證影本及相關佐證資料。'
    cs=[{'snippet_id':f's{i}','page':1,'start':0,'end':len(t),'text':t,'context_role':'case_fact','kind':'reasons'} for i,t in enumerate(texts)]
    q='請求標的、申請人身分證影本及相關佐證資料' if bad else '請求退還扣款'
    p={'cases':[{'request_quote':q,'request_refs':['s0'],'case_result':'不受理','result_refs':['s1'],'codes':[{'r_code':'R03','refs':['s1']}],'condition_quote':None,'condition_refs':[]}],'issues':[]}
    source={'document_id':doc,'classification_version':'v-test','classification_sha256':'b'*64,'section_sha256':'c'*64,'rule_snapshot_sha256':'d'*64,'model':'synthetic','contract_version':'case-screening-v4'}
    old=validate(p,cs,['115-1'],['R03'],[]);old.update(document_id=doc,source={**source,'contract_version':'case-screening-v3'},status='validated_draft',contract_version='case-screening-v3',semantic_judge={'supported':True},job_id='cj-'+'e'*64,attempts=[{'assembled_candidate':p}])
    file=tmp_path/'api/cases/case-screening-v3'/('cj-'+'e'*64+'.json');file.parent.mkdir(parents=True);file.write_text(json.dumps(old),encoding='utf8');raw=file.read_bytes();job=tmp_path/'api/cases/jobs'/(old['job_id']+'.json');job.parent.mkdir(parents=True);job.write_text(json.dumps({'result_path':file.relative_to(tmp_path).as_posix(),'result_sha256':hashlib.sha256(raw).hexdigest()}),encoding='utf8')
    return source,cs,file,raw

def test_valid_existing_case_is_revalidated_without_changing_original(tmp_path):
    source,cs,file,raw=previous(tmp_path);out=adopt_existing(tmp_path,source,cs,['115-1'],['R03'],[])
    assert out['new_model_calls']==0 and out['adopted_from']['fields_and_evidence_unchanged']
    assert file.read_bytes()==raw

def test_old_false_pass_for_correction_notice_is_not_adopted(tmp_path):
    source,cs,file,raw=previous(tmp_path,bad=True)
    assert adopt_existing(tmp_path,source,cs,['115-1'],['R03'],[]) is None
    assert file.read_bytes()==raw
