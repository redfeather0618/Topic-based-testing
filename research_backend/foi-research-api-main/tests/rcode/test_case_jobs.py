"""Case工作可續跑、來源變動拒絕、結果遭改寫不得供主表使用。"""
import io,json,hashlib
from types import SimpleNamespace
import pytest
from pypdf import PdfWriter
from foi_storage.documents import register
from foi_rcode.core import VERSION
import foi_cases.worker as worker

@pytest.fixture
def env(tmp_path,monkeypatch):
    root=tmp_path/'data';pdf=root/'pdfs/roc115/不受理決定書/其他/test.pdf';pdf.parent.mkdir(parents=True)
    w=PdfWriter();w.add_blank_page(600,800);b=io.BytesIO();w.write(b);pdf.write_bytes(b.getvalue());doc=register(root,pdf)
    value={'version':VERSION,'document_id':doc,'pdf_sha256':doc[4:],'case_numbers':['999-1'],'r_codes':['R03'],'uncertain_codes':[],'status':'classified'}
    cp=root/'api/rcode'/VERSION/(doc+'.json');cp.parent.mkdir(parents=True);cp.write_text(json.dumps(value),encoding='utf8')
    sp=root/'api/sections/sections-v2'/(doc+'.json');sp.parent.mkdir(parents=True);sp.write_text(json.dumps({'sections':[]}),encoding='utf8')
    source=tmp_path/'snapshot.json';source.write_text('{}',encoding='utf8');monkeypatch.setattr(worker,'source_path',lambda:source)
    rules={'sheets':[{'title':'標註規則與欄位說明','values':[[f'G{i:02}','規則'] for i in range(1,12)]}]}
    monkeypatch.setattr(worker,'load_source',lambda:SimpleNamespace(snapshot=rules,fingerprint=hashlib.sha256(source.read_bytes()).hexdigest(),cases=[]))
    return root,value,cp,sp

def test_job_once_and_no_repeating_provider_for_finished_job(env):
    root,value,_,_=env;calls=[]
    def provider(*args):calls.append(args);return {'status':'needs_review','cases':[],'validation_errors':['SYNTHETIC_NO_REQUEST']}
    jid=worker.enqueue(root,value);assert jid==worker.enqueue(root,value)
    assert worker.run_one(root,provider=provider,job_id=jid)['status']=='needs_review'
    first=worker.load_current(root,value);assert first['cases']==[]
    assert worker.run_one(root,provider=provider,job_id=jid) is None and len(calls)==1

def test_changed_source_is_rejected_before_model(env):
    root,value,cp,_=env;jid=worker.enqueue(root,value);cp.write_text(cp.read_text()+' ',encoding='utf8')
    assert worker.run_one(root,provider=lambda *a:pytest.fail('來源變動不得呼叫模型'),job_id=jid)['error']=='CASE_SOURCE_CHANGED'

def test_modified_output_cannot_be_exported_as_valid(env):
    root,value,_,_=env;jid=worker.enqueue(root,value)
    job=worker.run_one(root,provider=lambda *a:{'status':'needs_review','cases':[],'validation_errors':['SYNTHETIC']},job_id=jid)
    p=root/job['result_path'];raw=json.loads(p.read_text(encoding='utf8'));raw['status']='validated_draft';p.write_text(json.dumps(raw),encoding='utf8')
    with pytest.raises(ValueError,match='CASE_OUTPUT_INTEGRITY_MISMATCH'):worker.load_current(root,value)

def test_interrupted_owner_is_recovered_under_worker_lock(env):
    root,value,_,_=env;jid=worker.enqueue(root,value)
    def interrupt(*args):raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):worker.run_one(root,provider=interrupt,job_id=jid)
    job=worker.run_one(root,provider=lambda *a:{'status':'needs_review','cases':[],'validation_errors':['SYNTHETIC']},job_id=jid)
    assert job['status']=='needs_review' and job['previous_runs'][0]['status']=='running'

def test_failed_job_requires_explicit_retry_and_keeps_old_failure(env):
    root,value,_,_=env;jid=worker.enqueue(root,value)
    def failure(*a):raise OSError('synthetic temporary failure')
    assert worker.run_one(root,provider=failure,job_id=jid)['status']=='failed'
    assert worker.run_one(root,provider=failure,job_id=jid) is None
    done=worker.run_one(root,provider=lambda *a:{'status':'needs_review','cases':[],'validation_errors':['SYNTHETIC']},job_id=jid,retry_failed=True)
    assert done['status']=='needs_review' and done['previous_runs'][0]['error']=='OSError'

def test_crash_after_output_before_job_commit_preserves_orphan_and_can_resume(env,monkeypatch):
    root,value,_,_=env;jid=worker.enqueue(root,value);original=worker.save
    def interrupted_save(path,outcome):
        if path.parent.name=='jobs' and outcome.get('result_path'):raise KeyboardInterrupt()
        return original(path,outcome)
    monkeypatch.setattr(worker,'save',interrupted_save)
    provider=lambda *a:{'status':'needs_review','cases':[],'validation_errors':['SYNTHETIC']}
    with pytest.raises(KeyboardInterrupt):worker.run_one(root,provider=provider,job_id=jid)
    monkeypatch.setattr(worker,'save',original)
    job=worker.run_one(root,provider=provider,job_id=jid)
    assert job['status']=='needs_review' and len(job['previous_runs'][0]['orphan_results'])==1
    assert worker.load_current(root,value)['status']=='needs_review'


def test_inadmissible_worker_does_not_invoke_case_model(env):
    from tests.rcode.test_inadmissible_one_case import packet
    root,value,cp,sp=env;c,s=packet();c.update(document_id=value['document_id'],pdf_sha256=value['pdf_sha256'],version=value['version'])
    s.update(document_id=value['document_id'],pdf_sha256=value['pdf_sha256'])
    cp.write_text(json.dumps(c),encoding='utf8');sp.write_text(json.dumps(s),encoding='utf8')
    jid=worker.enqueue(root,c)
    job=worker.run_one(root,provider=lambda *a:pytest.fail('不受理Case數不呼叫模型'),job_id=jid)
    assert job['status'] in ('validated_draft','needs_review')
    result=worker.load_current(root,c)
    assert len(result['cases'])==1 and result['cases'][0]['final_r_codes']==['R02','R03']
    assert result['new_model_calls']==0


def test_readonly_document_policy_projection_does_not_enqueue_or_write(env):
    from tests.rcode.test_inadmissible_one_case import packet
    root,value,cp,sp=env;c,s=packet();c.update(document_id=value['document_id'],pdf_sha256=value['pdf_sha256'],version=value['version'])
    s.update(document_id=value['document_id'],pdf_sha256=value['pdf_sha256'])
    cp.write_text(json.dumps(c),encoding='utf8');sp.write_text(json.dumps(s),encoding='utf8')
    before={str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()}
    result=worker.load_current(root,c)
    assert result['cases'][0]['case_count']==1 and result['materialized'] is False
    assert before=={str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()}
    worker.enqueue(root,c)
    assert worker.load_current(root,c)['cases'][0]['case_count']==1
