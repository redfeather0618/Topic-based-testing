"""Case層結果投影；原文件分類、細表與人工答案不改寫。"""
import copy
from collections import Counter,defaultdict
from .core import CODES

def apply_cases(data,outcomes):
    result=copy.deepcopy(data);main=next(s for s in result['sheets'] if s['name']=='主表_全量');h=main['headers']
    doccol=h.index('PDF文件ID');statecol=h.index('機器分類狀態');rows=[];proof=[];counts=Counter();caseids=defaultdict(set)
    pending=next(s for s in result['sheets'] if s['name']=='待確認清單')
    source_reference={'name':'文件分類參考','headers':[h[i] for i in [0,1,*range(8,18),doccol,statecol]],'rows':[[r[i] for i in [0,1,*range(8,18),doccol,statecol]] for r in main['rows']]}
    seen=set()
    for original in main['rows']:
        doc=original[doccol]
        if doc in seen:raise ValueError('DUPLICATE_DOCUMENT_SOURCE_ROW')
        seen.add(doc);outcome=outcomes.get(doc)
        if not outcome or not outcome.get('cases'):
            row=copy.deepcopy(original);rows.append(row);row[statecol]+='；Case未完成'
            counts['unprocessed_documents' if not outcome else 'failed_documents']+=1
            if outcome:pending['rows'].append(['Case',doc,original[0],'','；'.join(outcome.get('validation_errors',[])),'保留文件分類，Case未完成',None])
            continue
        if outcome['document_id']!=doc:raise ValueError('CASE_DOCUMENT_IDENTITY_MISMATCH')
        counts[outcome['status']]+=1
        for scope in outcome['cases']:
            row=copy.deepcopy(original);row[4:8]=[scope['case_count'],scope['case_id'],scope['case_content'],scope['case_result']]
            row[8:17]=[scope['r_code_results'][c] for c in CODES]
            row[17]='; '.join(c for c in CODES if scope['r_code_results'][c]=='YES')
            row[statecol]+='；Case:'+outcome['status'];rows.append(row)
            if row[5]:caseids[row[5]].add(doc)
            scopekey=doc+'/'+scope['draft_scope_id']
            for i,e in enumerate(scope.get('evidence',[]),1):proof.append([scopekey+f'-E{i}',scopekey,original[0],scope['case_id'],e['field'],e['page'],e['start'],e['end'],e['quote'],original[h.index('原檔相對路徑')]])
        issues=[f for f in outcome.get('validation_errors',[]) if not(outcome['status']=='human_reference' and f=='HUMAN_REFERENCE_NOT_NEW_PDF_APPROVAL')]
        if issues:pending['rows'].append(['Case',doc,original[0],'','；'.join(issues),'保留Case草稿，不代簽或建立正式映射',None])
    conflicts={cid for cid,docs in caseids.items() if len(docs)>1}
    for row in rows:
        if row[5] in conflicts:
            from .policy import POLICY_VERSION
            outcome=outcomes.get(row[doccol]) or {}
            if outcome.get('case_policy',outcome.get('scope_policy'))==POLICY_VERSION:
                row[statecol]+='；同案不同PDF版本，以文件SHA區分'
                continue
            pending['rows'].append(['Case',row[doccol],row[0],'','CASE_ID_VERSION_COLLISION:'+row[5],'同案不同PDF版本，Case ID暫不發布為唯一識別',None]);row[5]=None;row[statecol]+='；Case版本識別待確認'
    main['rows']=rows
    result['sheets'] += [source_reference,{'name':'Case原文依據','headers':['證據ID','文件／候選範圍ID','PDF首頁案號','Case ID（草稿或原人工參考）','欄位','PDF頁碼','起始字元','結束字元','逐字原文','原檔相對路徑'],'rows':proof}]
    counts['case_rows']=sum(len(o.get('cases',[])) for o in outcomes.values());counts['main_rows']=len(rows);counts['source_documents']=len(seen)
    result['case_export']=dict(counts)
    overview=next((s for s in result['sheets'] if s['name']=='標註總覽'),None)
    if overview:overview['rows'] += [['Case層主表列數',len(rows),'主表依Case分列；不能直接當PDF數'],['Case已處理文件',len(seen)-counts['unprocessed_documents']-counts['failed_documents'],'包含人工原樣參考、通過檢核草稿及待確認草稿'],['Case未處理文件',counts['unprocessed_documents'],'未完成的Case欄位不補C1'],['Case原文檢核通過文件',counts['validated_draft'],'非人工批准'],['Case待確認文件',counts['needs_review']+counts['failed_documents'],'引用或語意未通過／原文不足／識別或款次仍有疑義'],['Case原人工主表承接',counts['human_reference'],'沒有重做人工檢核或代簽'],['文件層分類','原樣保留於文件分類參考','Case代碼與文件代碼分開，不將整份多碼套給每Case']]
    return result
