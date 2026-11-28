"""獨立背景細表工作者：分類只排程，模型不阻塞爬蟲。"""
import hashlib,json,os,threading
from pathlib import Path
from foi_rcode.integration import load_result
from foi_rcode.sections import VERSION as SV
from .source import load_source
from .pipeline import build
from .task_provider import TaskOllamaProvider
from .store import DetailStore


class DetailQueueError(RuntimeError):
    pass


def fingerprint():
    from .contract import overlay_digest
    values={k:os.environ.get(k) for k in ('FOI_DETAIL_MODEL','FOI_DETAIL_OLLAMA_URL','FOI_DETAIL_TIMEOUT')}
    values['procedure_rules_sha256']=overlay_digest()
    from .procedures import R06_CONTRACT_VERSION
    values['r06_contract_version']=R06_CONTRACT_VERSION
    from .tasks import VERSION as TASK_VERSION
    values['task_workflow_version']=TASK_VERSION
    from .date_policy import policy_fingerprint
    values['date_policy_fingerprint']=policy_fingerprint()
    return hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()


def enqueue(root,result,*,retry_of=None):
    if 'r_codes' not in result and 'uncertain_codes' not in result:return None  # 舊純文件快取不是分類結果，不重分類。
    try:source=load_source();source_id=source.fingerprint if source else 'unavailable'
    except (OSError,ValueError,KeyError):source_id='unavailable'
    return DetailStore(root).enqueue(result,source_fingerprint=source_id,model_fingerprint=fingerprint(),retry_of=retry_of)


def run_one(root,*,provider=None,source_loader=load_source):
    store=DetailStore(root);job=store.claim()
    if job is None:return None
    src=job['source'];jid=job['job_id']
    def finish(result=None,error=None):return store.finish(jid,result,error,expected_started=job['started_at'])
    try:
        rp=Path(root)/'api/rcode'/src['classification_version']/(job['document_id']+'.json');raw=rp.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=src['classification_sha256']:return finish(error='CLASSIFICATION_SOURCE_CHANGED')
        result=load_result(root,job['document_id'],src['classification_version'],raw=raw)
        sp=Path(root)/'api/sections'/SV/rp.name;section=sp.read_bytes() if sp.exists() else None
        if (hashlib.sha256(section).hexdigest() if section else None)!=src['section_sha256']:return finish(error='SECTION_SOURCE_CHANGED')
        source=source_loader()
        if (source.fingerprint if source else 'unavailable')!=src['rule_source_version']:return finish(error='RULE_SOURCE_CHANGED')
        if src['model_fingerprint'] not in ('default',fingerprint()):return finish(error='MODEL_CONFIGURATION_CHANGED')
        sections=json.loads(section) if section else {'document_id':job['document_id'],'pdf_sha256':job['document_id'][4:],'sections':[]}
        # 延遲建provider，人工已完成資料完全不觸發模型／服務連線。
        if provider is not None:selected=provider
        else:
            engine=TaskOllamaProvider();prior={}
            if src.get('retry_of'):
                parent=store.get(src['retry_of'])
                if all(parent['source'].get(k)==src.get(k) for k in ('classification_sha256','section_sha256','rule_source_version')):
                    for item in (parent.get('result') or {}).get('items',[]):
                        if item['result_source']=='automatic_draft':prior[item['r_code']]=item
            def selected(code,chunks,rules):
                from .harness import replay_candidate
                previous=prior.get(code);raw=None
                if previous:
                    try:raw=replay_candidate(code,previous['attempts'])
                    except (ValueError,KeyError,TypeError):pass
                return engine(code,chunks,rules,repair_candidate=raw)
        outcome=build(result,sections,source,selected)
        outcome['source']=src
        return finish(outcome)
    except Exception:
        from foi_api.models import ApiError
        try:return finish(error='DETAIL_PROCESSING_FAILED')
        except ApiError:return store.get(jid)

class DetailWorker:
    def __init__(self,root):self.root=root;self.stop_event=threading.Event();self.thread=None
    def start(self):
        def loop():
            while not self.stop_event.is_set():
                try:
                    detail_job=run_one(self.root)
                    from foi_cases.worker import run_one as run_case
                    case_job=run_case(self.root)
                    if detail_job is not None or case_job is not None:continue
                except Exception:pass  # 工作保留於DB；來源故障不讓服務崩潰。
                self.stop_event.wait(1)
        self.thread=threading.Thread(target=loop,name='foi-detail-worker',daemon=True);self.thread.start();return self
    def close(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=2)
