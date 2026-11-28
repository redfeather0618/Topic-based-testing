"""新引擎重驗先前已通過的草稿，原始模型回答不改寫、不重跑。"""
import copy,json
from functools import lru_cache
from pathlib import Path
from .core import validate

@lru_cache(maxsize=4)
def _previous(root):
    values={}
    paths=[p for version in ('case-screening-v8','case-screening-v7','case-screening-v6','case-screening-v5','case-screening-v4','case-screening-v3') for p in (Path(root)/'api/cases'/version).rglob('cj-*.json')]
    for path in paths:
        value=json.loads(path.read_text(encoding='utf8'))
        if value.get('status')=='validated_draft' and value.get('semantic_judge',{}).get('supported') is True:
            values.setdefault(value['document_id'],[]).append((path,value))
    return values

def adopt_existing(root,source,chunks,numbers,codes,uncertain):
    from .worker import sha
    for path,old in _previous(str(Path(root).resolve())).get(source['document_id'],[]):
        if any(old['source'].get(k)!=source.get(k) for k in ('document_id','classification_version','classification_sha256','section_sha256','rule_snapshot_sha256','model')):continue
        jobpath=Path(root)/'api/cases/jobs'/(old['job_id']+'.json')
        if not jobpath.exists():continue
        job=json.loads(jobpath.read_text(encoding='utf8'))
        if job.get('result_sha256')!=sha(path.read_bytes()) or job.get('result_path')!=path.relative_to(root).as_posix():continue
        proposal=next((a['assembled_candidate'] for a in reversed(old.get('attempts',[])) if a.get('assembled_candidate')),None)
        if proposal is None:continue
        current=validate(proposal,chunks,numbers,codes,uncertain)
        if current['validation_errors'] or current['cases']!=old['cases']:continue
        return {**copy.deepcopy(current),'attempts':copy.deepcopy(old.get('attempts',[])),'semantic_judge':copy.deepcopy(old['semantic_judge']),'result_source':'revalidated_existing_case_draft','human_review_status':'not_performed','adopted_from':{'path':path.relative_to(root).as_posix(),'sha256':sha(path.read_bytes()),'original_contract':old['contract_version'],'fields_and_evidence_unchanged':True},'new_model_calls':0}
    return None
