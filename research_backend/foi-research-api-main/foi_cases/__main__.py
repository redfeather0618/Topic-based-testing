"""只排程現行已索引的不受理文件，批次可續跑；不恢復imports。"""
import argparse,json,time,hashlib
from pathlib import Path
from collections import Counter
from foi_storage import default_data_root
from foi_rcode.core import VERSION as CLASSIFICATION_VERSION
from foi_rcode.integration import load_result
from .worker import enqueue,run_one

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--data-root',type=Path,default=default_data_root());p.add_argument('--document-id',action='append');p.add_argument('--limit',type=int);p.add_argument('--enqueue-only',action='store_true');p.add_argument('--human-only',action='store_true',help='只承接已完整人工檢核的主表，不呼叫模型');p.add_argument('--retry-failed',action='store_true',help='明確重試失敗工作並保留前次紀錄');p.add_argument('--progress',type=Path);p.add_argument('--engine-manifest',type=Path,help='選用：固定批次程式雜湊，執行期間變更則停止')
    a=p.parse_args();root=a.data_root.resolve();files=sorted((root/'api/rcode'/CLASSIFICATION_VERSION).glob('doc-*.json'))
    if a.document_id:files=[f for f in files if f.stem in set(a.document_id)]
    if a.human_only:
        from foi_details.source import load_source
        from .core import human_reference
        source=load_source()
        if source is None:p.error('人工來源快照不存在')
        files=[f for f in files if human_reference(source.cases,load_result(root,f.stem)['case_numbers']) is not None]
    if a.limit is not None:
        if a.limit<1:p.error('--limit必須大於0')
        files=files[:a.limit]
    manifest=json.loads(a.engine_manifest.read_text(encoding='utf8')) if a.engine_manifest else {}
    def check_engine():
        for file,digest in manifest.items():
            if hashlib.sha256(Path(file).read_bytes()).hexdigest()!=digest:raise ValueError('CASE_ENGINE_CHANGED_DURING_BATCH:'+file)
    check_engine();jobs=[]
    for f in files:
        value=load_result(root,f.stem);jid=enqueue(root,value)
        if jid:jobs.append(jid)
    states={jid:json.loads((root/'api/cases/jobs'/(jid+'.json')).read_text(encoding='utf8'))['status'] for jid in jobs}
    def progress(current=None):
        counts=Counter(states.values())
        result={'total_documents':len(jobs),'status_counts':dict(counts),'remaining':counts['queued']+counts['running'],'current':current,'updated_at':time.time()}
        if a.progress:
            from .worker import save
            save(a.progress,result)
        print(json.dumps(result,ensure_ascii=False),flush=True)
        return result
    progress()
    if a.enqueue_only:return
    for jid in jobs:
        check_engine()
        while True:
            job=run_one(root,job_id=jid,retry_failed=a.retry_failed)
            current=json.loads((root/'api/cases/jobs'/(jid+'.json')).read_text(encoding='utf8'))
            states[jid]=current['status']
            if current['status'] not in ('queued','running'):break
            time.sleep(1)
        if job:progress({'document_id':job['source']['document_id'],'status':job['status']})
    progress()

if __name__=='__main__':main()
