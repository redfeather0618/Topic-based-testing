"""唯讀分類快照歸檔：只寫相對路徑索引，不移動或複製原PDF。"""
import argparse,hashlib,json,re,sqlite3
from pathlib import Path
from collections import Counter
from .core import VERSION
from .result_models import StoredResult,VERSION_PATTERN


def build_archive(root,output,version=VERSION):
    root=Path(root).resolve();output=Path(output).resolve()
    if output==root or output.is_relative_to(root) or root.is_relative_to(output):raise ValueError('歸檔輸出必須在來源資料根之外')
    if output.exists():raise FileExistsError('既有歸檔不可覆寫，請使用新的版本目錄')
    if not re.fullmatch(VERSION_PATTERN,version):raise ValueError('分類版本格式錯誤')
    locations={};dbpath=root/'api/documents.sqlite3'
    if dbpath.exists():
        if not dbpath.resolve().is_relative_to(root):raise ValueError('索引路徑越界')
        with sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True) as db:
            for doc,relative in db.execute('select document_id,relative_path from locations'):locations.setdefault(doc,[]).append(relative)
    records=[];counts=Counter()
    for path in sorted((root/'api/rcode'/version).glob('doc-*.json')):
        if not path.resolve().is_relative_to(root):raise ValueError('分類來源越界')
        raw=path.read_bytes();data=json.loads(raw);result=StoredResult.model_validate(data)
        if result.version!=version or path.stem!=result.document_id or result.pdf_sha256!=result.document_id[4:]:raise ValueError('分類來源身分不一致')
        if result.status=='out_of_scope':counts['out_of_scope']+=1;continue
        relative=None
        for candidate in locations.get(result.document_id,[]):
            pdf=(root/candidate).resolve()
            if Path(candidate).is_absolute() or not pdf.is_relative_to(root) or not pdf.is_file():continue
            if hashlib.sha256(pdf.read_bytes()).hexdigest()==result.pdf_sha256:relative=pdf.relative_to(root).as_posix();break
        state=result.status if relative is not None else 'source_unavailable'
        record={'document_id':result.document_id,'pdf_sha256':result.pdf_sha256,'pdf_relative_path':relative,'classification_relative_path':path.relative_to(root).as_posix(),'classification_sha256':hashlib.sha256(raw).hexdigest(),'classification_version':version,'analysis_case_numbers':data.get('analysis_case_numbers') or result.case_numbers,'official_case_numbers':result.case_numbers,'r_codes':result.r_codes,'uncertain_codes':result.uncertain_codes,'classification_status':result.status,'archive_status':state,'review_reasons':result.review_reasons,'pdf_url':'/api/v1/rcode/documents/'+result.document_id+'/pdf','formal_case_mapping':False,'detail_review_status':'not_implied_by_main_classification'}
        if state=='classified' and (not result.r_codes or result.uncertain_codes):record['archive_status']='needs_review'
        counts[record['archive_status']]+=1;records.append(record)
    output.mkdir(parents=True)
    def save(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    for record in records:
        folders=record['r_codes'] if record['archive_status']=='classified' else ['needs_review']
        for folder in folders:save(output/folder/(record['document_id']+'.json'),record)
    summary={key:counts[key] for key in ['classified','needs_review','source_unavailable','out_of_scope']}
    summary.update(document_count=len(records),code_links=sum(len(r['r_codes']) for r in records if r['archive_status']=='classified'),pdf_files_copied=0,formal_mapping_changes=0,classification_version=version)
    save(output/'manifest.json',summary);save(output/'index.json',records)
    (output/'使用說明.md').write_text('分類索引：R01～R09可多標籤，needs_review不自動確定。以FOI_DATA_ROOT加pdf_relative_path找到原檔，再核對SHA-256。沒有搬動或複製PDF；主表分類不代表細表或人工檢核完成。\n',encoding='utf8')
    return summary


def main():
    p=argparse.ArgumentParser(description='按R Code建立唯讀來源的可攜歸檔索引，不搬PDF')
    p.add_argument('--data-root',required=True);p.add_argument('--output',required=True);p.add_argument('--version',default=VERSION)
    a=p.parse_args();print(json.dumps(build_archive(a.data_root,a.output,a.version),ensure_ascii=False))

if __name__=='__main__':main()
