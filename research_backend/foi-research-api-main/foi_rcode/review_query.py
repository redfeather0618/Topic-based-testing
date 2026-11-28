"""人工有效結果的獨立快照；沿用原唯讀篩選與CSV欄位。"""
import json
from dataclasses import replace
from types import MappingProxyType
from .result_query import ResultQueryService, SnapshotRow, stamp
from .review_models import ReviewedItem
from .csv_export import CODES

EXTRA={'result_source','machine_status','work_status','confirmation_status','baseline_status','reviewer_id'}

class ReviewedQueryService(ResultQueryService):
    def __init__(self,root,store,**kwargs):
        super().__init__(root,**kwargs);self.store=store

    def _capture(self,version):
        inv=super()._capture(version)
        # 每次讀取都驗證帳本；刪除／損毀不能降級成沒有人工資料。
        ledger=self.store.read_all()
        source=[]
        for b in ledger['baselines'].values():source.append((b['baseline_id'],self.store.baseline_status(b)))
        return replace(inv,signature=inv.signature+(ledger['store_id'],ledger['head'],tuple(source),stamp(self.store.path)))

    def _make(self,version,inventory):
        snap=super()._make(version,inventory);ledger=self.store.read_all();states={}
        for e in ledger['events']:
            if e['action']=='created' and e['classification_version']==version:
                states[e['document_id']]=self.store.state(ledger,e['review_id'])
        rows=[]
        for row in snap.rows:
            original=row.item;state=states.get(original.document_id)
            values=original.model_dump();csvrow=dict(row.csv_row)
            extras={'machine_status':original.status,'human_pending':original.status=='needs_review'}
            if state:
                active=state['active_confirmation'];usable=active and state['active_baseline_status']=='current'
                extras.update(review_id=state['review_id'],work_status=state['work_status'],confirmation_status=state['confirmation_status'],baseline_status=state['baseline_status'],active_baseline_status=state['active_baseline_status'],latest_revision_id=state['latest_revision_id'],active_revision_id=state['active_revision_id'],confirmation_revision_id=state['confirmation_revision_id'],active_confirmation_event_id=state['active_confirmation_event_id'])
                extras['human_pending']=not bool(usable)
                extras['revision_in_progress']=bool(usable and state['latest_revision_id']!=state['active_revision_id'])
                if usable:
                    rev=state['active_revision'];decisions=rev['proposed_r_code_decisions'];values.update(r_codes=rev['final_r_codes'],uncertain_codes=[],r_code_decisions=decisions)
                    extras.update(result_source='human',reviewer_id=active['actor_id'],effective_usage_status='human_confirmed')
                    csvrow.update(decisions);csvrow['final_r_codes']='; '.join(rev['final_r_codes'])
                    b=ledger['baselines'][rev['baseline_id']]
                    csvrow['review_note']+='；result_source=human；revision_id='+rev['revision_id']+'；confirmation_event_id='+active['event_id']+'；reviewer_id='+active['actor_id']+'；base_result_sha256='+b['base_result_sha256']+'；文件R Code複核，非完整Case檢核'
                else:
                    extras['effective_usage_status']='review_required'
                    csvrow['review_note']+='；result_source=automatic；confirmation_status='+state['confirmation_status']+'；baseline_status='+state['baseline_status']
            else:csvrow['review_note']+='；result_source=automatic；尚未人工複核'
            if extras['human_pending'] and extras.get('effective_usage_status')!='human_confirmed':extras['effective_usage_status']='review_required'
            extras['automatic_result']={'status':original.status,'r_codes':original.r_codes,'uncertain_codes':original.uncertain_codes,'r_code_decisions':original.r_code_decisions,'review_reasons':original.review_reasons}
            extras['effective_result']={'r_codes':values['r_codes'],'uncertain_codes':values['uncertain_codes'],'r_code_decisions':values['r_code_decisions'],'result_source':extras.get('result_source','automatic'),'effective_usage_status':extras.get('effective_usage_status','automatic_unreviewed')}
            if state and 'reviewer_id' not in extras:extras['reviewer_id']=state['owner_id']
            extras['review']={k:extras.get(k) for k in ('review_id','work_status','confirmation_status','baseline_status','active_baseline_status','latest_revision_id','active_revision_id','confirmation_revision_id','active_confirmation_event_id','reviewer_id','human_pending','revision_in_progress')}
            if state and 'reviewer_id' not in extras:extras['reviewer_id']=state['owner_id']
            item=ReviewedItem.model_validate({**values,**extras});rows.append(SnapshotRow(item,MappingProxyType(csvrow)))
        return replace(snap,rows=tuple(rows))

    def select(self,filters,*,review=False,source_required=False):
        snap,rows,applied=super().select(filters,source_required=source_required)
        rows=[r for r in rows if all(getattr(filters,k) is None or getattr(r.item,k)==getattr(filters,k) for k in EXTRA)]
        if review:rows=[r for r in rows if r.item.human_pending or r.item.revision_in_progress]
        return snap,rows,applied
