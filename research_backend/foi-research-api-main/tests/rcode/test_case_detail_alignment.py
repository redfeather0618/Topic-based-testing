"""Case後細表對齊；不重做人工檢核，也不讓待確認阻擋其他Case。"""
import copy
import pytest
from foi_case_details.planner import action
from foi_case_details.scope import scoped_sections,check_anchors
from foi_case_details.gate import ready


def case():
    return {'case_id':'115-1-C1','case_count':1,'case_content':'請求返還扣款','case_result':'不受理','r_code_results':{'R03':'YES'},'evidence':[]}

def prior(human=False):
    return {'case_id':'115-1-C1' if human else None,'result_source':'human_existing' if human else 'automatic_draft','existing_annotation_status':'已完成' if human else None,'existing_review_status':'已完成' if human else None,'fields':{'先行申訴缺失類型':'無本案先行申訴紀錄'},'evidence':[],'qc_flags':[]}

def test_reviewed_human_detail_is_preserved_even_if_new_automatic_check_disagrees():
    c=case();p=prior(True);before=copy.deepcopy(p)
    assert action(c,'R03',p,prior_valid=False,case_ready=True,document_number='115-1',human_case_source=True)=='preserve_human'
    assert p==before

def test_unchanged_single_case_and_valid_evidence_does_not_run_model():
    assert action(case(),'R03',prior(),prior_valid=True,case_ready=True,document_number='115-1')=='reuse_automatic'

def test_multicase_document_level_detail_is_not_copied_to_each_case():
    c=case();c['case_count']=2
    assert action(c,'R03',prior(),prior_valid=True,case_ready=True,document_number='115-1')=='rerun_scope_changed'

def test_wrong_evidence_only_reruns_affected_pair():
    assert action(case(),'R03',prior(),prior_valid=False,case_ready=True,document_number='115-1')=='rerun_evidence_mismatch'

def test_pending_case_and_date_priorities_are_held_without_model():
    assert action(case(),'R03',prior(),prior_valid=True,case_ready=False,document_number='115-1')=='hold_case'
    assert action(case(),'R04',prior(),prior_valid=False,case_ready=True,document_number='114-3251')=='rerun_evidence_mismatch'
    assert action(case(),'R05',prior(),prior_valid=False,case_ready=True,document_number='115-1617')=='rerun_evidence_mismatch'

def test_approved_human_scope_cannot_be_rebound_by_matching_case_id_alone():
    c=case();c['case_count']=2
    assert action(c,'R03',prior(True),prior_valid=True,case_ready=True,document_number='115-1',human_case_source=False)=='hold_human_scope'

def test_scoped_input_excludes_other_case_text():
    text='申請人請求返還扣款。未先申訴，應不受理。另請求金管會懲處，非金融消費爭議。'
    cut=text.index('另請求')
    sections={'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]}
    c=case();c['case_count']=2;c['evidence']=[{'field':'R03','page':1,'start':0,'end':cut,'quote':text[:cut]}]
    scoped=scoped_sections(sections,c,'R03')
    assert '金管會' not in str(scoped)
    assert all(s['end']-s['start']==len(s['text']) for sec in scoped['sections'] for s in sec['spans'])

def test_anchor_must_match_original_page_and_exact_position():
    assert check_anchors([{'page':1,'start':0,'end':2,'quote':'原文'}],{1:'原文內容'})==[]
    assert check_anchors([{'page':1,'start':1,'end':3,'quote':'原文'}],{1:'原文內容'})

def test_incomplete_case_batch_blocks_fine_model_stage(tmp_path):
    assert ready(tmp_path) is False
    (tmp_path/'full-progress.json').write_text('{"remaining":1}',encoding='utf8')
    assert ready(tmp_path) is False


def test_gate_requires_zero_remaining_and_source_checks(tmp_path):
    import json
    progress={'remaining':0,'status_counts':{'needs_review':1}}
    report={'state':'completed_with_review_required','progress':progress,
            'original_classification_unchanged':True,'human_source_unchanged':True,
            'formal_detail_database_unchanged':True,'formal_case_mapping_changes':0}
    (tmp_path/'full-progress.json').write_text(json.dumps(progress),encoding='utf8')
    (tmp_path/'completed.json').write_text(json.dumps(report),encoding='utf8')
    assert ready(tmp_path)
    report['human_source_unchanged']=False
    (tmp_path/'completed.json').write_text(json.dumps(report),encoding='utf8')
    assert not ready(tmp_path)


def test_model_is_never_called_before_completion_gate(tmp_path):
    from foi_case_details.runner import run
    def forbidden(*a,**kw):raise AssertionError('must not call model')
    with pytest.raises(ValueError,match='CASE_BATCH_NOT_COMPLETE'):
        run(tmp_path,tmp_path,tmp_path,tmp_path/'out',provider=forbidden)
    assert not (tmp_path/'out').exists()


def test_reused_item_is_immutable_and_does_not_call_model():
    from foi_case_details.runner import process_pair
    c=case();p=prior();before=copy.deepcopy(p)
    def forbidden(*a,**kw):raise AssertionError('must not rerun confirmed item')
    value=process_pair({'case_numbers':['115-1']},{},c,'R03',p,
        prior_valid=True,case_ready=True,human_case_source=False,source=None,provider=forbidden)
    assert value['action']=='reuse_automatic' and value['new_model_calls']==0
    assert value['item']==p==before and value['item'] is not p
    assert value['formal_case_mapping'] is False


def test_changed_scope_uses_only_local_text_and_no_human_answers():
    from foi_case_details.runner import process_pair
    from foi_details.source import RuleSource
    from foi_details.provider import Candidate
    from foi_details.contract import FIELDS
    c=case();c['case_count']=2
    text='請求返還扣款，未先申訴。'
    c['evidence']=[{'field':'R03','page':1,'start':0,'end':len(text),'quote':text}]
    sections={'document_id':'doc-abc','pdf_sha256':'abc','sections':[{'kind':'reasons','spans':[
        {'page':1,'start':0,'end':len(text),'text':text},
        {'page':1,'start':len(text),'end':len(text)+6,'text':'其他人金管會'}]}]}
    source=RuleSource('fp',{}, {'R03':{'title':'規則','rows':[]}}, [{'SECRET':'human-answer'}], {})
    seen=[]
    def provider(code,chunks,rules):
        seen.append(chunks)
        return Candidate({'fields':dict.fromkeys(FIELDS[code]),'evidence':[],'missing':[]},[{'raw_content':'{}'}])
    result=process_pair({'document_id':'doc-abc','pdf_sha256':'abc','version':'v', 'case_numbers':['115-1']},
        sections,c,'R03',prior(),prior_valid=True,case_ready=True,human_case_source=False,source=source,provider=provider)
    assert result['action']=='rerun_scope_changed'
    assert result['new_model_calls']==1
    assert '其他人金管會' not in str(seen) and 'human-answer' not in str(seen)
    assert source.cases==[{'SECRET':'human-answer'}]
    assert result['item']['human_review_status']=='not_performed'
    assert result['item']['case_id'] is None


def test_shared_reason_cannot_be_silently_used_for_two_cases():
    from foi_case_details.runner import shared_code_scope
    a=case();a['evidence']=[{'field':'R03','page':1,'start':0,'end':10}]
    b=copy.deepcopy(a);b['case_id']='115-1-C2';b['evidence'][0]['field']='R02'
    assert shared_code_scope(a,[a,b],'R03')


def test_export_links_only_eligible_case_rows_and_preserves_originals():
    from foi_case_details.export import dataset
    from foi_rcode.csv_export import HEADERS
    doc='doc-'+'a'*64
    row=['115-1','115年評字第1號','不受理決定書','其他','','','','',
         *['NO','YES','YES','NO','NO','NO','NO','NO','NO'],'R02; R03',
         '','','','','','',doc,'classified',2,'pdfs/roc115/不受理決定書/a.pdf']
    original={'sheets':[
        {'name':'主表_全量','headers':HEADERS+['PDF文件ID','機器分類狀態','本工作簿細表列數','原檔相對路徑'],'rows':[row]},
        {'name':'標註總覽','headers':['項目','數量','說明'],'rows':[]},
        {'name':'待確認清單','headers':['類別','ID','案號','碼','原因','處理','意見'],'rows':[['主表',doc,'115-1',None,'原矛盾','保留',None]]},
        {'name':'原文依據','headers':['證據編號','草稿列ID','案號','碼','欄','頁','起','迄','原文','路徑'],'rows':[]},
        {'name':'R03_細表','headers':['草稿列ID','PDF首頁案號','Case ID（僅既有人工參考）','先行申訴缺失類型','來源類別','內容與引文檢核','待確認原因'],'rows':[['old','115-1',None,'既有值','自動草稿','待確認','舊提示']]},
        {'name':'既有人工資料','headers':['原人工值'],'rows':[['原值不動']]}]}
    c=case();c.update(draft_scope_id='S01',final_r_codes=['R03'],validation_errors=[])
    c['r_code_results']={f'R{i:02}':'YES' if i==3 else 'NO' for i in range(1,10)}
    outcome={'document_id':doc,'status':'validated_draft','cases':[c],'validation_errors':[]}
    base={'document_id':doc,'procedure_rule_version':'test'}
    record={'baseline':base,'r_code':'R03','detail_id':'new','scope':c,'action':'reuse_automatic',
            'case_audit_errors':[],'new_model_calls':0,'item':prior()}
    before=copy.deepcopy(original)
    data=dataset(original,{doc:outcome},[record])
    assert original==before
    sheets={s['name']:s for s in data['sheets']}
    assert sheets['R03_原文件細表']['rows']==before['sheets'][4]['rows']
    assert sheets['既有人工資料']==before['sheets'][5]
    assert sheets['R03_細表']['rows'][0][2]=='115-1-C1'
    assert sheets['待確認清單']['rows'][0][4]=='原矛盾'
    held=copy.deepcopy(record);held['action']='hold_case'
    held_data=dataset(original,{doc:outcome},[held])
    assert next(s for s in held_data['sheets'] if s['name']=='R03_細表')['rows']==[]
    held['case_audit_errors']=['PDF_ANCHOR_MISMATCH:0']
    rejected=dataset(original,{doc:outcome},[held])
    main=next(s for s in rejected['sheets'] if s['name']=='主表_全量')
    assert main['rows'][0][5]==''
    assert 'validated_draft' not in main['rows'][0][main['headers'].index('機器分類狀態')]
    assert next(s for s in rejected['sheets'] if s['name']=='Case待確認候選')['rows'][0][1]=='115-1-C1'


def test_runner_resume_does_not_repeat_model_or_overwrite_sealed_results(tmp_path,monkeypatch):
    import json,hashlib
    from types import SimpleNamespace
    import foi_case_details.runner as runner
    root=tmp_path/'root';prior_dir=tmp_path/'prior';prior_dir.mkdir();out=tmp_path/'out'
    source=SimpleNamespace(fingerprint='fp')
    monkeypatch.setattr(runner,'ready',lambda p:True)
    monkeypatch.setattr(runner,'load_source',lambda:source)
    monkeypatch.setattr(runner,'pdf_bytes',lambda *a:b'pdf')
    monkeypatch.setattr(runner,'PdfReader',lambda *a:SimpleNamespace(pages=[SimpleNamespace(extract_text=lambda:'原文')]))
    monkeypatch.setattr(runner,'audit',lambda *a:[])
    monkeypatch.setattr(runner,'prior_check',lambda *a:(True,[]))
    c=case();c['draft_scope_id']='S01'
    def load_current(root,classification):
        return {'status':'validated_draft','cases':[c]}
    monkeypatch.setattr(runner,'load_current',load_current)
    doc='doc-'+hashlib.sha256(b'pdf').hexdigest()
    cp=root/'api/rcode/rcode-full-reasons-10'/f'{doc}.json';cp.parent.mkdir(parents=True)
    cp.write_text(json.dumps({'document_id':doc,'version':'rcode-full-reasons-10','case_numbers':['115-1'],'r_codes':['R03']}),encoding='utf8')
    sp=root/'api/sections/sections-v2'/f'{doc}.json';sp.parent.mkdir(parents=True)
    sp.write_text('{"sections":[]}',encoding='utf8')
    pp=prior_dir/f'{doc}-R03.json'
    pp.write_text(json.dumps({'document_id':doc,'r_code':'R03','classification_sha256':hashlib.sha256(cp.read_bytes()).hexdigest(),
        'sections_sha256':hashlib.sha256(sp.read_bytes()).hexdigest(),'rule_source_fingerprint':'fp','items':[prior()]}),encoding='utf8')
    pp.with_suffix('.sha256').write_text(hashlib.sha256(pp.read_bytes()).hexdigest(),encoding='ascii')
    def forbidden(*a,**kw):raise AssertionError('reused result must not call model')
    _,records=runner.run(root,tmp_path,prior_dir,out,provider=forbidden)
    assert records[0]['action']=='reuse_automatic'
    target=next((out/'results').glob('*.json'));before=target.read_bytes()
    _,again=runner.run(root,tmp_path,prior_dir,out,provider=forbidden)
    assert again==records and target.read_bytes()==before
    target.with_suffix('.sha256').unlink()
    _,orphan=runner.run(root,tmp_path,prior_dir,out,provider=forbidden)
    assert orphan[0]['action']=='hold_unsealed_output'
    assert orphan[0]['unobserved_model_calls']=='unknown'
    assert target.read_bytes()==before
    target.with_suffix('.sha256').write_text(hashlib.sha256(before).hexdigest(),encoding='ascii')
    cached=json.loads(before);cached['item']['qc_flags']=['MODEL_UNAVAILABLE_OR_INVALID']
    target.write_text(json.dumps(cached),encoding='utf8')
    target.with_suffix('.sha256').write_text(hashlib.sha256(target.read_bytes()).hexdigest(),encoding='ascii')
    failed_bytes=target.read_bytes()
    calls=[]
    def retry_pair(*a,**kw):
        calls.append(True)
        value=copy.deepcopy(cached);value.update(action='rerun_evidence_mismatch',new_model_calls=1)
        value['item']['qc_flags']=[]
        return value
    monkeypatch.setattr(runner,'process_pair',retry_pair)
    runner.run(root,tmp_path,prior_dir,out,provider=forbidden)
    assert calls==[]
    _,retried=runner.run(root,tmp_path,prior_dir,out,provider=forbidden,retry_failed=True)
    assert len(calls)==1 and len(retried[0]['previous_versions'])==1
    assert target.read_bytes()==failed_bytes and len(list((out/'results').glob('*.json')))==2
    runner.run(root,tmp_path,prior_dir,out,provider=forbidden,retry_failed=True)
    assert len(calls)==1
    target.with_suffix('.sha256').unlink()
    retry_path=next((out/'results').glob('*-r1.json'));retry_before=retry_path.read_bytes()
    runner.run(root,tmp_path,prior_dir,out,provider=forbidden,retry_failed=True)
    runner.run(root,tmp_path,prior_dir,out,provider=forbidden,retry_failed=True)
    assert len(calls)==1 and retry_path.read_bytes()==retry_before
    target.with_suffix('.sha256').write_text(hashlib.sha256(failed_bytes).hexdigest(),encoding='ascii')
    target.write_bytes(before+b' ')
    with pytest.raises(ValueError,match='PRIOR_DETAIL_HASH_MISMATCH'):
        runner.run(root,tmp_path,prior_dir,out,provider=forbidden)
