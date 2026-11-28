"""細表唯讀快照；列表、統計及匯出使用相同有效項目與篩選。"""
import copy,threading,time
from foi_api.models import ApiError
from collections import OrderedDict,Counter
from datetime import datetime,timedelta,timezone
from foi_rcode.review_store import sha,encode
from .registry import DetailRegistry,fail

class DetailQuery:
    def __init__(self,root,store,*,ttl=900,max_snapshots=8):
        self.registry=DetailRegistry(root);self.store=store;self.ttl=ttl;self.capacity=max_snapshots;self.snapshots=OrderedDict();self.lock=threading.RLock()
    def capture(self):
        ledger=self.store.read_all();states={}
        for e in ledger['events']:
            if e['action']=='created':states[e['detail_item_id']]=self.store.state(ledger,e['review_id'])
        rows=[];source_cache={}
        for r in self.registry.items(history=True):
            # 模型原始嘗試由job端點提供；列表只保存顯示／匯出所需內容。
            # 整份不可變輸出仍由detail_result_sha256綁定，未修改原工作紀錄。
            original={k:v for k,v in r['original_item'].items() if k not in ('attempts','tasks')};state=states.get(r['detail_item_id'])
            # 僅在同次capture重用同一文件來源；下次capture重新讀檔，不能持久快取驗證狀態。
            key=(r['document_id'],r['classification_version'],r['source'].get('classification_sha256'),r['source'].get('section_sha256'))
            if key not in source_cache:
                try:source_cache[key]=('current',self.registry.source_bundle(r)['classification'])
                except ApiError as exc:source_cache[key]=('stale' if exc.status==409 else 'source_unavailable',{})
            status,classification=source_cache[key]
            numbers=classification.get('analysis_case_numbers') or classification.get('case_numbers',[])
            active=state['active_revision'] if state else None
            source= 'human_revision' if active else original['result_source']
            original_evidence=original['evidence'] or ([{'quote':original['existing_evidence_text'],'fields':list(original['fields'])}] if original.get('existing_evidence_text') else [])
            effective_evidence=active['evidence'] if active else original_evidence
            preserved=bool(original.get('source_review_completed'))
            row={k:v for k,v in r.items() if k not in ('source','original_item')}
            row.update(case_id=original['case_id'],case_numbers=numbers,case_years=sorted({int(n.split('-')[0]) for n in numbers}),formal_case_mapping=False,review_scope='document_detail_candidate',original_fields=original['fields'],original_evidence=original_evidence,original_result_source=original['result_source'],working_fields=state['latest_revision']['fields'] if state and state['latest_revision'] else None,effective_fields=active['fields'] if active else original['fields'],effective_evidence=effective_evidence,result_source=source,review_id=state['review_id'] if state else None,reviewer_id=state['active_confirmation']['actor_id'] if active else state['owner_id'] if state else None,work_status=state['work_status'] if state else 'not_started',confirmation_status=state['confirmation_status'] if state else 'none',baseline_status=state['baseline_status'] if state else status,content_review_status='confirmed_document' if active else 'preserved_completed' if preserved else 'unresolved' if state and state['work_status']=='unresolved' else 'draft' if state and state['latest_revision'] else 'not_started',human_pending=not bool(active or preserved),revision_in_progress=state['revision_in_progress'] if state else False,active_revision_id=state['active_revision_id'] if state else None,active_confirmation_event_id=state['active_confirmation_event_id'] if state else None,qc_flags=original['qc_flags'],validation_flags=state['latest_revision']['validation_flags'] if state and state['latest_revision'] else [],source_binding_status=original.get('pdf_binding_status','unconfirmed'),pdf_url='/api/v1/rcode/documents/'+r['document_id']+'/pdf',sections_url='/api/v1/rcode/sections/'+r['document_id'],_original_item=original)
            row['_source_group']=sha(encode({k:r['source'].get(k) for k in ('classification_sha256','section_sha256','workflow_version','rule_source_version')}).encode())
            rows.append(row)
        rows.sort(key=lambda r:(r['document_id'],r['detail_job_id'],r['item_index']))
        return {'rows':rows,'ledger_head':ledger['head'],'review_store_id':ledger['store_id']}
    def snapshot(self,filters):
        with self.lock:
            now=time.monotonic()
            for key,v in list(self.snapshots.items()):
                if v['deadline']<=now:del self.snapshots[key]
            if filters.snapshot_id:
                snap=self.snapshots.get(filters.snapshot_id)
                if snap is None:fail(409,'detail_snapshot_expired','細表快照已過期，請重新查詢')
                if sha(encode(self.capture()).encode())!=snap['signature']:fail(409,'detail_snapshot_changed','來源或複核已更新，請重新取得一致快照')
                return snap
            for _ in range(3):
                data=self.capture();signature=sha(encode(data).encode())
                if signature!=sha(encode(self.capture()).encode()):continue
                for snap in self.snapshots.values():
                    if snap['signature']==signature:return snap
                created=datetime.now(timezone.utc);identifier='ds-'+sha((signature+created.isoformat()).encode())
                snap={'snapshot_id':identifier,'signature':signature,'rows':data['rows'],'deadline':now+self.ttl,'snapshot_created_at':created.isoformat(),'snapshot_expires_at':(created+timedelta(seconds=self.ttl)).isoformat()}
                self.snapshots[identifier]=snap
                while len(self.snapshots)>self.capacity:self.snapshots.popitem(last=False)
                return snap
            fail(409,'detail_snapshot_busy','資料持續更新，暫時無法取得一致快照')
    def select(self,filters,*,queue=False):
        snap=self.snapshot(filters);rows=snap['rows']
        rows=[r for r in rows if all(getattr(filters,k) is None or r[k]==getattr(filters,k) for k in ('document_id','detail_job_id','workflow_version','classification_version','rule_source_version'))]
        if not filters.detail_job_id:
            latest={}
            for r in rows:
                key=(r['created_at'],r['detail_job_id'])
                if r['document_id'] not in latest or key>latest[r['document_id']]:latest[r['document_id']]=key
            latest_rows={doc:next(r for r in rows if r['document_id']==doc and (r['created_at'],r['detail_job_id'])==key) for doc,key in latest.items()}
            compatible=[r for r in rows if r['_source_group']==latest_rows[r['document_id']]['_source_group']]
            # 同一完整來源版本可分批登錄碼別；每碼最新候選，已完成的人工內容優先。
            chosen={}
            for row in compatible:
                key=(row['document_id'],row['r_code'])
                rank=(row['baseline_status']=='current' and row['content_review_status'] in ('preserved_completed','confirmed_document'),row['created_at'],row['detail_job_id'])
                if key not in chosen or rank>chosen[key][0]:chosen[key]=(rank,row)
            rows=[pair[1] for pair in chosen.values()]
        rows=[r for r in rows if all(getattr(filters,k) is None or r[k]==getattr(filters,k) for k in ('r_code','result_source','work_status','confirmation_status','baseline_status','reviewer_id')) and (filters.case_number is None or filters.case_number in r['case_numbers']) and (filters.case_year is None or filters.case_year in r['case_years']) and (filters.review_reason is None or filters.review_reason in r['qc_flags']+r['validation_flags'])]
        if queue:rows=[r for r in rows if r['human_pending'] or r['revision_in_progress']]
        rows=sorted(rows,key=lambda r:(r['document_id'],r['r_code'],r['detail_item_id']),reverse=filters.sort_order=='desc')
        return snap,rows
    def envelope(self,snap,filters):
        return {k:snap[k] for k in ('snapshot_id','snapshot_created_at','snapshot_expires_at')}|{'count_unit':'detail_item','view':filters.view,'applied_filters':filters.model_dump(exclude={'page','page_size','snapshot_id'})}
    def public(self,r,view='effective'):
        row=copy.deepcopy({k:v for k,v in r.items() if not k.startswith('_')});row['fields']=row['original_fields'] if view=='original' else row['effective_fields']
        original=r.get('_original_item',{})
        for key in ('date_events','date_null_reasons','date_policy'):
            if key in original:row['original_'+key]=copy.deepcopy(original[key])
        return row
    def page(self,filters,*,queue=False):
        snap,rows=self.select(filters,queue=queue);start=(filters.page-1)*filters.page_size
        return self.envelope(snap,filters)|{'total':len(rows),'page':filters.page,'page_size':filters.page_size,'items':[self.public(r,filters.view) for r in rows[start:start+filters.page_size]]}
    def summary(self,filters):
        snap,rows=self.select(filters)
        return self.envelope(snap,filters)|{'total_items':len(rows),'total_pdf_versions':len({r['document_id'] for r in rows}),'human_confirmed_items':sum(r['result_source']=='human_revision' for r in rows),'preserved_completed_items':sum(r['content_review_status']=='preserved_completed' for r in rows),'human_pending_items':sum(r['human_pending'] for r in rows),'by_r_code':dict(Counter(r['r_code'] for r in rows)),'by_result_source':dict(Counter(r['result_source'] for r in rows)),'by_review_reason':dict(Counter(f for r in rows for f in set(r['qc_flags']+r['validation_flags'])))}
    def options(self,filters):
        snap,rows=self.select(filters)
        return self.envelope(snap,filters)|{'total':len(rows),'r_codes':sorted({r['r_code'] for r in rows}),'case_years':sorted({y for r in rows for y in r['case_years']}),'workflow_versions':sorted({r['workflow_version'] for r in rows}),'review_reasons':sorted({f for r in rows for f in r['qc_flags']+r['validation_flags']})}
