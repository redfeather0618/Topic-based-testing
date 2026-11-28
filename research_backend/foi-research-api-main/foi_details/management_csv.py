"""有效細表CSV及逐列來源清單；不變更Sheet欄位或偽造Case完成。"""
import csv,io
from .contract import FIELDS
from foi_rcode.review_store import sha
from .registry import fail

def safe(v):
    s='' if v is None else str(v)
    return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s

def export(service,filters,code):
    if code not in FIELDS:fail(422,'unsupported_detail_code','支援R01至R09細表')
    if filters.r_code is not None and filters.r_code!=code:fail(422,'detail_filter_conflict','CSV碼與篩選碼不符')
    filters=filters.model_copy(update={'r_code':code});snap,rows=service.select(filters)
    if any(r['baseline_status']!='current' for r in rows):fail(503,'detail_source_unavailable','來源已變動或不可驗證，不能匯出可信有效版本')
    headers=['案件編號',*FIELDS[code],'關鍵依據原文']
    if code!='R08':headers+=['標註狀態','標註者','檢核狀態','檢核者']
    stream=io.StringIO(newline='');writer=csv.writer(stream);writer.writerow(headers);manifest=[]
    for n,r in enumerate(rows,2):
        selected_human=filters.view=='effective' and r['result_source']=='human_revision'
        original=r['_original_item'];preserved=original['result_source']=='human_existing' and not selected_human
        fields=r['original_fields'] if filters.view=='original' else r['effective_fields']
        evidence=r['original_evidence'] if filters.view=='original' else r['effective_evidence']
        quotes=list(dict.fromkeys(e['quote'] for e in evidence))
        row={'案件編號':r['case_id'],**fields,'關鍵依據原文':'\n'.join(quotes),'標註狀態':original.get('existing_annotation_status','未完成') if preserved else '未完成','檢核狀態':original.get('existing_review_status','未完成') if preserved else '未完成','標註者':original.get('existing_annotator','') if preserved else '','檢核者':original.get('existing_reviewer','') if preserved else ''}
        writer.writerow([safe(row.get(h)) for h in headers])
        manifest.append({'csv_row':n,'detail_item_id':r['detail_item_id'],'document_id':r['document_id'],'detail_job_id':r['detail_job_id'],'detail_result_sha256':r['detail_result_sha256'],'r_code':code,'case_id':r['case_id'],'review_scope':'document_detail_candidate','formal_case_mapping':False,'result_source':'human_revision' if selected_human else r['original_result_source'],'revision_id':r['active_revision_id'] if selected_human else None,'confirmation_event_id':r['active_confirmation_event_id'] if selected_human else None,'reviewer_id':r['reviewer_id'] if selected_human else None,'pdf_url':r['pdf_url']})
    raw=stream.getvalue().encode('utf-8-sig')
    return raw,service.envelope(snap,filters)|{'r_code':code,'row_count':len(rows),'csv_sha256':sha(raw),'rows':manifest}
