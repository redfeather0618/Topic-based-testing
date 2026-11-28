"""只投影九碼細表顯示；不修改標註來源、人工紀錄或正式映射。"""
import copy
import hashlib
import os
from pathlib import Path
from foi_details.contract import FIELDS
from foi_storage.documents import checked,identity

REMOVED_FIELDS=('原標註狀態','原檢核狀態','原檢核者','草稿列ID','PDF SHA-256','文件／範圍ID',
                '生成規則版本','本輪重驗規則版本','Case範圍來源','細表承接方式','正式映射狀態','來源綁定提示')
COMMON_FIELDS=('PDF首頁案號','Case ID（草稿或原人工參考）','來源類別','內容與引文檢核','待確認原因',
               '原文證據編號','原檔相對路徑','你的確認意見','你的建議修正')
EVIDENCE_FIELDS=('證據編號','草稿列ID','PDF首頁案號','R Code','標註欄位','PDF頁碼','起始字元','結束字元','逐字原文','原檔相對路徑')

def project_fine_tables(data,data_root,destination):
    """新建顯示資料，不增附錄；每個非移除欄位均有明確保留或合併去處。"""
    result=copy.deepcopy(data);names={c+'_細表':c for c in FIELDS}
    active=[s for s in result['sheets'] if s['name'] in names]
    if not active:return result
    proofs=next((s for s in result['sheets'] if s['name']=='原文依據'),None)
    if not proofs or any(f not in proofs['headers'] for f in EVIDENCE_FIELDS):raise ValueError('EVIDENCE_COLUMNS_MISSING')
    evidence={}
    for row in proofs['rows']:
        if len(row)!=len(proofs['headers']):raise ValueError('EVIDENCE_ROW_WIDTH_MISMATCH')
        v=dict(zip(proofs['headers'],row));key=v['證據編號']
        if key in evidence and evidence[key]!=v:raise ValueError('EVIDENCE_ID_CONFLICT:'+str(key))
        evidence[key]=v
    verified={};counts={}
    for sheet in active:
        code=names[sheet['name']];headers=sheet['headers'];expected=set(REMOVED_FIELDS+COMMON_FIELDS+tuple(FIELDS[code]))
        if len(headers)!=len(set(headers)) or set(headers)!=expected:raise ValueError('UNEXPECTED_FINE_COLUMNS:'+code)
        specific=[f for f in FIELDS[code] if f!='判斷理由']
        output_headers=['Case ID','PDF首頁案號',*specific,'來源類別','內容與引文檢核','待確認原因','原文依據','原始PDF連結','複核備註']
        rows=[]
        for raw in sheet['rows']:
            if len(raw)!=len(headers):raise ValueError('FINE_ROW_WIDTH_MISMATCH:'+code)
            value=dict(zip(headers,raw));parts=[]
            if value.get('判斷理由'):parts.append('原判斷理由：\n'+value['判斷理由'])
            ids=value['原文證據編號']
            if ids:
                parts.append('證據編號：'+ids)
                for key in ids.split('；'):
                    if key not in evidence:raise ValueError('EVIDENCE_NOT_FOUND:'+key)
                    proof=evidence[key]
                    if proof['草稿列ID']!=value['草稿列ID'] or proof['R Code']!=code:raise ValueError('EVIDENCE_OWNER_MISMATCH:'+key)
                    if proof['原檔相對路徑']!=value['原檔相對路徑']:raise ValueError('EVIDENCE_PDF_MISMATCH:'+key)
                    location='第'+str(proof['PDF頁碼'])+'頁' if proof['PDF頁碼'] is not None else '原人工摘錄（未定位頁碼）'
                    parts.append('【'+key+'｜'+location+'｜'+str(proof['標註欄位'] or '')+'】\n'+str(proof['逐字原文'] or ''))
            quote='\n\n'.join(parts) or None
            notes='\n'.join(label+'：'+str(value[field]) for field,label in [('你的確認意見','確認意見'),('你的建議修正','建議修正')] if value[field] not in (None,'')) or None
            relative=value['原檔相對路徑'];link=None
            if relative:
                pdf=checked(data_root,relative);digest=identity('doc-'+str(value['PDF SHA-256']));key=(pdf,digest)
                if key not in verified:
                    if hashlib.sha256(pdf.read_bytes()).hexdigest()!=digest:raise ValueError('PDF_IDENTITY_MISMATCH')
                    verified[key]=True
                link=os.path.relpath(pdf,Path(destination).resolve().parent).replace('\\','/')
            mapped={'Case ID':value['Case ID（草稿或原人工參考）'],'PDF首頁案號':value['PDF首頁案號'],
                    **{f:value[f] for f in specific},**{f:value[f] for f in ('來源類別','內容與引文檢核','待確認原因')},
                    '原文依據':quote,'原始PDF連結':link,'複核備註':notes}
            row=[mapped[h] for h in output_headers]
            if any(isinstance(v,str) and len(v)>32767 for v in row):raise ValueError('EXCEL_CELL_TOO_LONG:'+str(value['草稿列ID']))
            rows.append(row)
        sheet.update(headers=output_headers,rows=rows,pdf_link_column=output_headers.index('原始PDF連結'))
        counts[code]={'columns':len(output_headers),'rows':len(rows)}
    result['fine_export']={'view_version':'fine-compact-v1','removed_columns':list(REMOVED_FIELDS),'codes':counts,'model_calls':0}
    if any(s['name']=='主表_全量' for s in result['sheets']):
        # 現行結果緊接主表；歷史頁保留原值與彼此順序，避免誤看舊細表。
        remaining=[s for s in result['sheets'] if s['name'] not in names]
        at=next(i for i,s in enumerate(remaining) if s['name']=='主表_全量')+1
        result['sheets']=remaining[:at]+sorted(active,key=lambda s:names[s['name']])+remaining[at:]
    return result
