"""從封存資料匯出20欄主表與精簡九碼細表；不呼叫模型或改寫來源。"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid

from foi_rcode.csv_export import HEADERS
from foi_storage.documents import checked, identity
from scripts.fine_workbook_view import project_fine_tables

MAIN_HEADERS=HEADERS[:18]+['機器分類狀態','原始PDF連結']


def exclude_import_sources(data):
    """歷史匯入副本退出現行工作簿；保留封存輸入、人工來源與原草稿ID。"""
    result=copy.deepcopy(data)
    mains=[s for s in result['sheets'] if s['name']=='主表_全量']
    if len(mains)!=1:raise ValueError('EXPECTED_ONE_MAIN_SHEET')
    main=mains[0];h=main['headers']
    if '原檔相對路徑' not in h or 'PDF文件ID' not in h:raise ValueError('MISSING_SOURCE_COLUMN')
    path_col=h.index('原檔相對路徑');doc_col=h.index('PDF文件ID')
    imported=lambda r:str(r[path_col] or '').replace('\\','/').startswith('pdfs/imports/')
    removed_rows=[r for r in main['rows'] if imported(r)]
    if not removed_rows:return result
    kept=[r for r in main['rows'] if not imported(r)]
    removed={r[doc_col] for r in removed_rows}-{r[doc_col] for r in kept}
    digests={d.removeprefix('doc-') for d in removed};retired_drafts=set()
    for sheet in result['sheets']:
        if sheet['name'].endswith('_細表'):
            sha_col=sheet['headers'].index('PDF SHA-256')
            retired_drafts.update(r[0] for r in sheet['rows'] if r[sha_col] in digests)
            sheet['rows']=[r for r in sheet['rows'] if r[sha_col] not in digests]
    main['rows']=kept
    for sheet in result['sheets']:
        if sheet['name']=='原文依據':sheet['rows']=[r for r in sheet['rows'] if r[1] not in retired_drafts]
        elif sheet['name']=='待確認清單':sheet['rows']=[r for r in sheet['rows'] if len(r)<2 or r[1] not in retired_drafts|removed]
        elif sheet['name']=='本輪受影響核對':sheet['rows']=[r for r in sheet['rows'] if r[0].rsplit('-',1)[0] not in removed]
    result['source_scope']={'policy':'organized-files-only-no-imports','excluded_main_versions':len(removed_rows),'active_main_versions':len(kept)}
    summary=next((s for s in result['sheets'] if s['name']=='標註總覽'),None)
    if summary:
        status_col=h.index('機器分類狀態');fine=[s for s in result['sheets'] if s['name'].endswith('_細表')]
        counts={'automatic_technical_pass':0,'automatic_review_required':0,'human_reference':0}
        for sheet in fine:
            sh=sheet['headers'];origin=sh.index('來源類別');state=sh.index('內容與引文檢核')
            for row in sheet['rows']:
                key='human_reference' if row[origin]=='既有人工資料' else 'automatic_review_required' if row[state]=='待確認' else 'automatic_technical_pass'
                counts[key]+=1
        pending=next(s for s in result['sheets'] if s['name']=='待確認清單')
        summary['rows']=[['資料範圍','已歸納好的文件目錄','歷史imports已退出；不自動恢復或重新匯入'],
            ['主表文件版本',len(kept),'保留現有Case與R Code，不重跑分類'],
            ['細表資料列',sum(len(s['rows']) for s in fine),'同一文件多碼分列'],
            ['自動內容檢核通過',counts['automatic_technical_pass'],'不是人工準確率'],
            ['自動細表待確認',counts['automatic_review_required'],'不強行補值'],
            ['直接承接人工配對',counts['human_reference'],'原值與原檢核紀錄保留'],
            ['主表原待確認',sum(r[status_col]=='needs_review' for r in kept),'封存來源的待確認仍保留於舊紀錄，未解除'],
            ['退出現行範圍的主表版本',len(removed_rows),'完整舊結果封存，不當作現行案件'],
            ['待確認清單列數',len(pending['rows']),'包含主表、細表、日期順位及來源提示'],
            ['本輪模型呼叫',0,'僅移除來源與更新匯出'],
            ['人工資料','原樣保留','完整人工參考工作表不刪除'],
            *[[s['name']+'列數',len(s['rows']),'只保留現行來源配對'] for s in fine]]
    return result


def project_workbook(data,data_root,destination):
    """投影主表及現行九碼細表；不呼叫模型，其他工作表原樣保留。"""
    result=exclude_import_sources(data)
    sheets=[s for s in result['sheets'] if s['name']=='主表_全量']
    if len(sheets)!=1:raise ValueError('EXPECTED_ONE_MAIN_SHEET')
    sheet=sheets[0];headers=sheet['headers']
    required=HEADERS[:18]+['PDF文件ID','機器分類狀態','原檔相對路徑']
    if len(headers)!=len(set(headers)) or any(h not in headers for h in required):
        raise ValueError('MISSING_SOURCE_COLUMN')
    indices={h:headers.index(h) for h in required};rows=[];verified={}
    for row in sheet['rows']:
        if len(row)!=len(headers):raise ValueError('SOURCE_ROW_WIDTH_MISMATCH')
        document_id=row[indices['PDF文件ID']];digest=identity(document_id)
        relative=row[indices['原檔相對路徑']]
        link=''
        if relative:
            pdf=checked(data_root,relative)
            key=(pdf,digest)
            if key not in verified:
                if hashlib.sha256(pdf.read_bytes()).hexdigest()!=digest:
                    raise ValueError('PDF_IDENTITY_MISMATCH')
                verified[key]=True
            link=os.path.relpath(pdf,Path(destination).resolve().parent).replace('\\','/')
        rows.append([row[indices[h]] for h in HEADERS[:18]]+[row[indices['機器分類狀態']],link])
    sheet['headers']=list(MAIN_HEADERS);sheet['rows']=rows
    sheet['pdf_link_column']=19
    return project_fine_tables(result,data_root,destination)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True,help='既有封存full-data.json；不重新標註')
    p.add_argument('--data-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--work-dir',type=Path,required=True)
    p.add_argument('--runtime-json',type=Path,required=True,help='load_workspace_dependencies回傳的bundled執行檔路徑')
    p.add_argument('--case-root',type=Path,help='選用：讀取此資料根已產生且來源指紋相符的Case結果，不在匯出時呼叫模型')
    args=p.parse_args();work=args.work_dir.resolve();work.mkdir(parents=True,exist_ok=True)
    runtime=json.loads(args.runtime_json.read_text(encoding='utf8'))
    source=args.input.read_bytes();old_sha=hashlib.sha256(args.output.read_bytes()).hexdigest() if args.output.exists() else None
    original=json.loads(source)
    if args.case_root:
        from foi_cases.worker import load_current
        from foi_cases.workbook import apply_cases
        from foi_rcode.integration import load_result
        original=exclude_import_sources(original);main=next(s for s in original['sheets'] if s['name']=='主表_全量');doccol=main['headers'].index('PDF文件ID');outcomes={}
        for row in main['rows']:
            classification=load_result(args.case_root,row[doccol]);value=load_current(args.case_root,classification)
            if value:outcomes[row[doccol]]=value
        original=apply_cases(original,outcomes)
    data=project_workbook(original,args.data_root,args.output)
    dataset=work/'workbook-data.json';dataset.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
    # 使用桌面提供的artifact-tool；不安裝或修改套件。
    modules=work/'node_modules'
    if not modules.exists():
        if os.name=='nt':
            junction_env=dict(os.environ,FOI_WORKBOOK_MODULES_PATH=str(modules),FOI_WORKBOOK_MODULES_TARGET=runtime['modules'])
            subprocess.run(['powershell','-NoProfile','-Command',"$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:FOI_WORKBOOK_MODULES_PATH -Target $env:FOI_WORKBOOK_MODULES_TARGET | Out-Null"],env=junction_env,check=True)
        else:modules.symlink_to(runtime['modules'],target_is_directory=True)
    builder=work/'build.mjs';shutil.copy2(Path(__file__).with_suffix('.mjs'),builder)
    output=work/'主表與細表_精簡主表.xlsx'
    marker=work/'.artifact-operation-started'
    # 新版桌面bundled runtime已移除marker；舊版設定仍可照原流程使用。
    if not marker.exists() and runtime.get('marker'):
        subprocess.run([runtime['node'],runtime['marker'],'--operation-kind','edit','--expected-output-count','2','--output-format','xlsx'],check=True)
        marker.write_text('started',encoding='utf8')
    with (work/'build.log').open('w',encoding='utf8') as log:
        built=subprocess.run([runtime['node'],'--max-old-space-size=8192',str(builder),str(dataset),str(output)],stdout=log,stderr=subprocess.STDOUT)
    if built.returncode:
        print((work/'build.log').read_text(encoding='utf8')[-2000:])
        built.check_returncode()
    subprocess.run([runtime['python'],'-X','utf8','-B',str(Path(__file__).with_name('verify_annotation_workbook.py')),str(dataset),str(output)],check=True)
    assert args.input.read_bytes()==source,'SOURCE_DATA_CHANGED'
    args.output.parent.mkdir(parents=True,exist_ok=True)
    if old_sha:
        assert hashlib.sha256(args.output.read_bytes()).hexdigest()==old_sha,'TARGET_CHANGED_DURING_EXPORT'
        backup=work/'更新前完整工作簿.xlsx';shutil.copy2(args.output,backup)
        assert hashlib.sha256(backup.read_bytes()).hexdigest()==old_sha
    temp=args.output.with_name('.'+uuid.uuid4().hex+'.xlsx');shutil.copy2(output,temp)
    assert temp.read_bytes()==output.read_bytes()
    delivered=args.output;delivery_note=None
    try:os.replace(temp,delivered)
    except PermissionError:
        # 原檔被Excel開啟時保留原檔，另存已驗證的新檔，不關閉使用者程式。
        delivered=args.output.with_name(args.output.stem+'_已更新_'+uuid.uuid4().hex[:8]+'.xlsx')
        os.replace(temp,delivered)
        delivery_note='原工作簿使用中，保留原檔；新版已另存。'
    report={'main_columns':len(MAIN_HEADERS),'main_rows':len(next(s for s in data['sheets'] if s['name']=='主表_全量')['rows']),
            'source_sha256':hashlib.sha256(source).hexdigest(),'previous_xlsx_sha256':old_sha,
            'xlsx_sha256':hashlib.sha256(delivered.read_bytes()).hexdigest(),'output':str(delivered.resolve()),'delivery_note':delivery_note,
            'model_calls':0,'human_data_changes':0,'classification_changes':0,'formal_mapping_changes':0}
    if 'fine_export' in data:report['fine_export']=data['fine_export']
    (work/'export-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
