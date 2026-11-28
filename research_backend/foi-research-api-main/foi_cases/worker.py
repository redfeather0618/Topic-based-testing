"""可續跑Case工作；另存版本，不覆寫文件分類、細表或人工資料。"""
import hashlib,json,os,tempfile,time,uuid
from pathlib import Path
import portalocker
from foi_storage.documents import read_pdf
from foi_rcode.integration import load_result
from foi_rcode.sections import VERSION as SECTION_VERSION
from foi_details.source import load_source,source_path
from .core import VERSION,common_rules,source_chunks,human_reference

def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(value):return json.dumps(value,ensure_ascii=False,sort_keys=True).encode()
def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);fd,name=tempfile.mkstemp(dir=path.parent,suffix='.tmp')
    try:
        with os.fdopen(fd,'wb') as f:f.write(encoded(value))
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


def legacy_current(root,source):
    """只沿用指紋與工作紀錄雜湊相符的舊版，不信任任意同名檔案。"""
    root=Path(root)
    for version in ('case-screening-v10','case-screening-v9'):
        old_source={**source,'contract_version':version};jid='cj-'+sha(encoded(old_source))
        jobpath=root/'api/cases/jobs'/(jid+'.json')
        if not jobpath.exists():continue
        job=json.loads(jobpath.read_text(encoding='utf8'))
        if job.get('source')!=old_source or not job.get('result_path'):continue
        path=(root/job['result_path']).resolve()
        if not path.is_relative_to((root/'api/cases'/version).resolve()):raise ValueError('CASE_RESULT_PATH_OUTSIDE_ROOT')
        raw=path.read_bytes()
        if sha(raw)!=job.get('result_sha256'):raise ValueError('CASE_OUTPUT_INTEGRITY_MISMATCH')
        previous=json.loads(raw)
        if previous.get('source')!=old_source or previous.get('document_id')!=source['document_id']:raise ValueError('CASE_OUTPUT_IDENTITY_MISMATCH')
        return previous
    return None


def policy_projection(root,classification,sections,source,human=None):
    from .policy import document_case
    previous=legacy_current(root,source)
    value=document_case(classification,sections,previous=previous,human=human)
    if value is None:return None
    return {**value,'document_id':classification['document_id'],'pdf_sha256':classification['pdf_sha256'],
            'source':source,'job_id':'cj-'+sha(encoded(source)),'contract_version':VERSION,
            'formal_case_mapping':False,'materialized':False}

def enqueue(root,result):
    if result.get('status')=='out_of_scope':return None
    root=Path(root).resolve();doc=result['document_id'];cp=root/'api/rcode'/result['version']/(doc+'.json');sp=root/'api/sections'/SECTION_VERSION/(doc+'.json')
    if not cp.exists() or not sp.exists():return None
    try:
        rule_digest=sha(source_path().read_bytes())
    except FileNotFoundError:
        return None
    source={'document_id':doc,'classification_version':result['version'],'classification_sha256':sha(cp.read_bytes()),'section_sha256':sha(sp.read_bytes()),'rule_snapshot_sha256':rule_digest,'contract_version':VERSION,'model':os.environ.get('FOI_DETAIL_MODEL','qwen3.5:9b')}
    jid='cj-'+sha(encoded(source));path=root/'api/cases/jobs'/(jid+'.json')
    lock=root/'locks/case-queue.lock';lock.parent.mkdir(parents=True,exist_ok=True)
    with portalocker.Lock(str(lock),timeout=10):
        if not path.exists():save(path,{'job_id':jid,'source':source,'status':'queued','created_at':time.time()})
    return jid

def run_one(root,*,provider=None,job_id=None,retry_failed=False):
    root=Path(root).resolve();folder=root/'api/cases/jobs';lock=root/'locks/case-worker.lock';lock.parent.mkdir(parents=True,exist_ok=True)
    try:guard=portalocker.Lock(str(lock),timeout=0);guard.acquire()
    except portalocker.LockException:return None
    try:
        files=[folder/(job_id+'.json')] if job_id else sorted(folder.glob('cj-*.json'),key=lambda p:p.stat().st_mtime)
        for path in files:
            if not path.exists():continue
            job=json.loads(path.read_text(encoding='utf8'))
            if job['status']=='running' or (job['status']=='failed' and retry_failed):
                # 已持有唯一worker鎖，先前running已沒有仍持鎖的owner。
                previous={k:v for k,v in job.items() if k!='previous_runs'}
                previous['recovered_at']=time.time()
                previous['unobserved_model_calls']='unknown' if job['status']=='running' else None
                previous['orphan_results']=[{'path':p.relative_to(root).as_posix(),'sha256':sha(p.read_bytes())} for p in (root/'api/cases'/VERSION).glob(job['job_id']+'*.json')]
                job.setdefault('previous_runs',[]).append(previous);job['status']='queued'
                for key in ('error','finished_at','result_path','result_sha256'):job.pop(key,None)
            if job['status']!='queued':continue
            src=job['source'];doc=src['document_id'];job.update(status='running',started_at=time.time());save(path,job)
            try:
                if src['contract_version']!=VERSION:raise ValueError('CASE_CONTRACT_CHANGED')
                if src['model']!=os.environ.get('FOI_DETAIL_MODEL','qwen3.5:9b'):raise ValueError('CASE_MODEL_CONFIGURATION_CHANGED')
                cp=root/'api/rcode'/src['classification_version']/(doc+'.json');sp=root/'api/sections'/SECTION_VERSION/(doc+'.json')
                if sha(cp.read_bytes())!=src['classification_sha256'] or sha(sp.read_bytes())!=src['section_sha256']:raise ValueError('CASE_SOURCE_CHANGED')
                raw=read_pdf(root,doc)
                if sha(raw)!=doc[4:]:raise ValueError('CASE_PDF_CHANGED')
                source=load_source();rules=common_rules(source)
                if source.fingerprint!=src['rule_snapshot_sha256']:raise ValueError('CASE_RULE_CHANGED')
                classification=load_result(root,doc,src['classification_version']);sections=json.loads(sp.read_text(encoding='utf8'));numbers=classification.get('analysis_case_numbers') or classification['case_numbers']
                outcome=human_reference(source.cases,numbers)
                policy=policy_projection(root,classification,sections,src,human=outcome)
                if policy is not None:
                    outcome={**policy,'materialized':True}
                elif outcome is None:
                    chunks=source_chunks(sections)
                    from .adoption import adopt_existing
                    outcome=adopt_existing(root,src,chunks,numbers,classification['r_codes'],classification.get('uncertain_codes',[]))
                    if outcome is None:
                        from .provider import CaseProvider
                        outcome=(provider or CaseProvider())(chunks,rules,numbers,classification['r_codes'],classification.get('uncertain_codes',[]))
                outcome.update(document_id=doc,pdf_sha256=doc[4:],source=src,job_id=job['job_id'],contract_version=VERSION,formal_case_mapping=False,processed_at=time.time())
                # 有任何來源在模型處理期間變動，不能發布成有效版本。
                if sha(cp.read_bytes())!=src['classification_sha256'] or sha(sp.read_bytes())!=src['section_sha256'] or sha(source_path().read_bytes())!=src['rule_snapshot_sha256']:raise ValueError('CASE_SOURCE_CHANGED_DURING_RUN')
                # 扁平內容識別檔名，避免Windows在較長資料根超過傳統路徑長度。
                dest=root/'api/cases'/VERSION/(job['job_id']+'-'+uuid.uuid4().hex[:8]+'.json');payload=encoded(outcome)
                if dest.exists() and dest.read_bytes()!=payload:raise ValueError('CASE_VERSION_ALREADY_EXISTS')
                save(dest,outcome);job.update(status=outcome['status'],result_path=dest.relative_to(root).as_posix(),result_sha256=sha(payload))
            except Exception as e:job.update(status='failed',error=str(e) if isinstance(e,ValueError) else type(e).__name__)
            job['finished_at']=time.time();save(path,job);return job
        return None
    finally:guard.release()

def load_current(root,classification):
    """只讀符合當前分類、章節、規則指紋的輸出，不在查詢時執行模型。"""
    root=Path(root);doc=classification['document_id'];cp=root/'api/rcode'/classification['version']/(doc+'.json');sp=root/'api/sections'/SECTION_VERSION/(doc+'.json')
    if not cp.exists() or not sp.exists():return None
    try:
        rule_digest=sha(source_path().read_bytes())
    except FileNotFoundError:
        return None
    source={'document_id':doc,'classification_version':classification['version'],'classification_sha256':sha(cp.read_bytes()),'section_sha256':sha(sp.read_bytes()),'rule_snapshot_sha256':rule_digest,'contract_version':VERSION,'model':os.environ.get('FOI_DETAIL_MODEL','qwen3.5:9b')}
    jid='cj-'+sha(encoded(source));jobfile=root/'api/cases/jobs'/(jid+'.json')
    if not jobfile.exists():
        # 唯讀的文件政策投影，不暗中入列、不呼叫模型、不寫正式資料。
        current=load_result(root,doc,classification['version'],raw=cp.read_bytes())
        rules=load_source()
        human=human_reference(rules.cases,current.get('analysis_case_numbers') or current['case_numbers']) if rules else None
        return policy_projection(root,current,json.loads(sp.read_text(encoding='utf8')),source,human=human)
    job=json.loads(jobfile.read_text(encoding='utf8'))
    if job['status'] not in ('validated_draft','human_reference','needs_review') or not job.get('result_path'):
        current=load_result(root,doc,classification['version'],raw=cp.read_bytes());rules=load_source()
        human=human_reference(rules.cases,current.get('analysis_case_numbers') or current['case_numbers']) if rules else None
        return policy_projection(root,current,json.loads(sp.read_text(encoding='utf8')),source,human=human)
    file=(root/job['result_path']).resolve()
    if not file.is_relative_to((root/'api/cases'/VERSION).resolve()):raise ValueError('CASE_RESULT_PATH_OUTSIDE_ROOT')
    raw=file.read_bytes()
    if sha(raw)!=job.get('result_sha256'):raise ValueError('CASE_OUTPUT_INTEGRITY_MISMATCH')
    value=json.loads(raw)
    if value['document_id']!=doc or value['pdf_sha256']!=doc[4:] or value['source']!=source or value['job_id']!=jid or value['formal_case_mapping'] is not False:raise ValueError('CASE_OUTPUT_IDENTITY_MISMATCH')
    return value
