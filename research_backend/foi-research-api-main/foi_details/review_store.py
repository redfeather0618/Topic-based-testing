"""細表獨立追加帳本，沿用主表交易、雜湊鏈與不可變歷史底層。"""
import copy
from pathlib import Path
from foi_crawl_lock import CrawlerLock,LockBusy
from foi_api.models import ApiError
from foi_rcode.review_store import ReviewStore,sha,encode,uid,now
from .registry import DetailRegistry,fail
from .review_validation import validate_revision

class DetailReviewStore(ReviewStore):
    def __init__(self,root):
        self.root=Path(root).resolve();self.path=self.root/'api/details/review-ledger/reviews.sqlite3';self.registry=DetailRegistry(root)
    def capture_item(self,identifier,review_id):
        row=self.registry.get(identifier);source=self.registry.source_bundle(row)
        return {'baseline_id':uid(),'review_id':review_id,'detail_item_id':identifier,'detail_job_id':row['detail_job_id'],'detail_result_sha256':row['detail_result_sha256'],'document_id':row['document_id'],'pdf_sha256':row['pdf_sha256'],'r_code':row['r_code'],'section_sha256':source['section_sha256'],'classification_sha256':row['source']['classification_sha256'],'workflow_version':row['workflow_version'],'classification_version':row['classification_version'],'rule_source_version':row['rule_source_version'],'rule_definition_sha256':sha(encode(row['source'].get('rule_definitions',{}).get(row['r_code'],row['source'].get('rule_definition'))).encode()),'original_item':row['original_item'],'captured_at':now()}
    def baseline_status(self,b):
        try:
            row=self.registry.get(b['detail_item_id']);self.registry.source_bundle(row)
            if row['detail_result_sha256']!=b['detail_result_sha256']:return 'stale'
            return 'current'
        except ApiError as e:return 'stale' if e.status==409 else 'source_unavailable'
    def state(self,ledger,review_id,*,check_source=True):
        events=[e for e in ledger['events'] if e['review_id']==review_id]
        if not events:fail(404,'detail_review_not_found','找不到此細表複核')
        first=events[0];b=ledger['baselines'][first['baseline_id']];latest=None;active=None;withdrawn=False
        for e in events:
            if e['action']=='revision_saved':latest=ledger['revisions'][e['revision_id']]
            elif e['action']=='confirmed':active=e;withdrawn=False
            elif e['action']=='withdrawn':active=None;withdrawn=True
        status=self.baseline_status(b) if check_source else 'current'
        effective=ledger['revisions'][active['revision_id']] if active and status=='current' else None
        return {'review_id':review_id,'review_store_id':ledger['store_id'],'detail_item_id':b['detail_item_id'],'document_id':b['document_id'],'r_code':b['r_code'],'review_scope':'document_detail_candidate','formal_case_mapping':False,'owner_id':first['actor_id'],'actor_id':events[-1]['actor_id'],'etag':'"'+events[-1]['event_sha256']+'"','aggregate_sequence':len(events),'baseline':b,'baseline_status':status,'latest_revision_id':latest['revision_id'] if latest else None,'active_revision_id':effective['revision_id'] if effective else None,'confirmation_revision_id':active['revision_id'] if active else None,'active_confirmation_event_id':active['event_id'] if active else None,'confirmation_status':'active' if active else 'withdrawn' if withdrawn else 'none','work_status':'unresolved' if latest and latest['validation_flags'] else 'draft' if latest else 'not_started','latest_revision':latest,'active_revision':effective,'active_confirmation':active,'revision_in_progress':bool(effective and latest['revision_id']!=effective['revision_id'])}
    def mutate(self,action,body,actor,key,etag=None,review_id=None):
        actor_id=actor['reviewer_id'];request_hash=sha(encode({'action':action,'review_id':review_id,'body':body}).encode())
        try:
            with CrawlerLock(self.root,'detail-review-ledger.lock'):
                with self.connect(True) as db:
                    prior_request=db.execute('SELECT digest,response FROM requests WHERE actor=? AND key=?',(actor_id,key)).fetchone()
                    if prior_request:
                        if prior_request[0]!=request_hash:fail(409,'idempotency_conflict','相同冪等鍵不可使用不同內容')
                        import json
                        return json.loads(prior_request[1])
                    ledger=self.ledger(db);state=None
                    if action=='created':
                        if any(e['action']=='created' and e['detail_item_id']==body['detail_item_id'] for e in ledger['events']):fail(409,'detail_review_exists','此細表項目已有複核')
                        review_id=uid();b=self.capture_item(body['detail_item_id'],review_id)
                        if body['base_detail_result_sha256']!=b['detail_result_sha256']:fail(409,'detail_baseline_changed','未檢視目前細表輸出版本')
                        if b['original_item']['result_source']=='human_existing' and b['original_item'].get('source_review_completed'):fail(409,'detail_already_reviewed','既有人工已完成，請沿用原資料')
                        db.execute('INSERT INTO baselines VALUES (?,?,?)',(b['baseline_id'],review_id,encode(b)));ledger['baselines'][b['baseline_id']]=b
                        event={'baseline_id':b['baseline_id'],'baseline_sha256':sha(encode(b).encode()),'detail_item_id':b['detail_item_id'],'initial_note':body['initial_note']}
                    else:
                        state=self.state(ledger,review_id,check_source=False);b=state['baseline']
                        if action!='withdrawn' and state['owner_id']!=actor_id:fail(403,'review_owner_required','只能修訂或確認自己的複核')
                        if etag is None:fail(428,'if_match_required','需提供目前ETag')
                        if etag!=state['etag']:fail(412,'review_changed','複核已更新，請重新載入')
                        if action=='revision_saved':
                            if body['base_detail_result_sha256']!=b['detail_result_sha256']:fail(409,'detail_baseline_changed','細表輸出SHA不符')
                            row=self.registry.get(b['detail_item_id']);source=self.registry.source_bundle(row)
                            prior=state['latest_revision']['fields'] if state['latest_revision'] else b['original_item']['fields']
                            fields,flags=validate_revision(body,b,source,prior)
                            rev={**copy.deepcopy(body),'fields':fields,'validation_flags':flags,'revision_id':uid(),'review_id':review_id,'baseline_id':b['baseline_id'],'parent_revision_id':state['latest_revision_id'],'actor_id':actor_id,'created_at':now(),'review_scope':'document_detail_candidate','formal_case_mapping':False}
                            ledger['revisions'][rev['revision_id']]=rev;db.execute('INSERT INTO revisions VALUES (?,?,?)',(rev['revision_id'],review_id,encode(rev)))
                            event={'revision_id':rev['revision_id'],'revision_sha256':sha(encode(rev).encode()),'baseline_id':b['baseline_id'],'baseline_sha256':sha(encode(b).encode())}
                        elif action=='confirmed':
                            rev=state['latest_revision']
                            if not rev or rev['revision_id']!=body['revision_id']:fail(409,'latest_revision_required','只能確認最新工作版本')
                            if any(e['action']=='confirmed' and e['revision_id']==rev['revision_id'] for e in ledger['events']):fail(409,'new_revision_required','已確認過的修訂不可再次啟用，請建立新版本')
                            if body['base_detail_result_sha256']!=b['detail_result_sha256']:fail(409,'detail_baseline_changed','細表輸出SHA不符')
                            row=self.registry.get(b['detail_item_id']);source=self.registry.source_bundle(row)
                            fields,flags=validate_revision(rev,b,source,rev['fields'])
                            if row['r_code'] not in source['classification'].get('r_codes',[]):flags.append('UPSTREAM_CODE_UNCONFIRMED')
                            if flags or not body['full_reasons_reviewed'] or not rev['full_reasons_reviewed']:fail(422,'detail_review_incomplete','欄位、日期政策、適用範圍或原文尚未完整核對')
                            event={'revision_id':rev['revision_id'],'revision_sha256':sha(encode(rev).encode()),'reason':body['reason'],'supersedes_event_id':state['active_confirmation_event_id']}
                        else:
                            active=state['active_confirmation']
                            if not active or active['event_id']!=body['confirmation_event_id']:fail(409,'confirmation_inactive','確認已撤銷或不再有效')
                            if active['actor_id']!=actor_id and actor['role']!='review_admin':fail(403,'withdrawal_forbidden','只能撤銷自己確認，管理者例外')
                            event={'confirmation_event_id':active['event_id'],'reason':body['reason']}
                    event.update(event_id=uid(),review_id=review_id,action=action,actor_id=actor_id,occurred_at=now(),previous_event_sha256=ledger['head'],idempotency_key=key,request_content_sha256=request_hash,aggregate_sequence=(state['aggregate_sequence']+1 if state else 1),schema_version=1)
                    event['event_sha256']=sha(encode(event).encode());db.execute('INSERT INTO events(id,review_id,payload) VALUES (?,?,?)',(event['event_id'],review_id,encode(event)))
                    ledger['events'].append(event);ledger['head']=event['event_sha256'];response=self.state(ledger,review_id)
                    db.execute('INSERT INTO requests VALUES (?,?,?,?)',(actor_id,key,request_hash,encode(response)))
                    return response
        except LockBusy:fail(409,'detail_review_busy','複核正在更新，請稍後重試')
