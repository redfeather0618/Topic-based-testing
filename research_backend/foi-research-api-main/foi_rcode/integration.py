"""爬蟲文件自動分類與版本保存；來源／人工資料唯讀。"""
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from contextlib import closing
from foi_crawl_lock import CrawlerLock
from .core import VERSION
from .pdf import classify_pdf


IDENTITY_POLICY='pdf-header-primary-v1'

def analysis_identity(numbers):
    numbers=list(dict.fromkeys(numbers))
    return {'case_aliases': [
                {'case_number': number, 'case_id': f'{number}-C1'} for number in numbers
            ] if len(numbers) > 1 else [],
            'analysis_case_number':numbers[0] if len(numbers)==1 else None,
            'analysis_case_numbers':numbers,'analysis_case_number_source':'pdf_header',
            'identity_policy':IDENTITY_POLICY}


def folder(root):
    return Path(root)/"api"/"rcode"/VERSION


def load_result(root, document_id, version=None, *, raw=None):
    version=VERSION if version is None else version
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}",version):raise ValueError("INVALID_VERSION")
    if not re.fullmatch(r"doc-[a-f0-9]{64}",document_id):raise ValueError("INVALID_DOCUMENT_ID")
    # 唯讀快照可傳入已捕捉bytes，避免並行替換檔案時再讀到另一份內容。
    payload=(Path(root)/"api"/"rcode"/version/(document_id+".json")).read_text(encoding="utf8") if raw is None else raw.decode("utf8")
    value=json.loads(payload)
    if not isinstance(value,dict):raise ValueError("RESULT_NOT_OBJECT")
    if value.get("document_id")!=document_id or value.get("pdf_sha256")!=document_id[4:] or value.get("version")!=version:
        raise ValueError("RESULT_IDENTITY_MISMATCH")
    return {**value,**analysis_identity(value.get("case_numbers",[]))}


def classify_and_store(root, raw, *, export_snapshot=True, source_path=None):
    digest=hashlib.sha256(raw).hexdigest();document_id="doc-"+digest
    with CrawlerLock(Path(root),"rcode-"+digest+".lock"):
        from .sections import store_sections
        store_sections(root,raw)
        try:value=load_result(root,document_id);reused=True
        except FileNotFoundError:
            value=classify_pdf(raw);reused=False
            if value.get("pdf_sha256")!=digest or value.get("document_id")!=document_id or value.get("version")!=VERSION:
                raise ValueError("CLASSIFIER_IDENTITY_MISMATCH")
            value.update(analysis_identity(value.get("case_numbers",[])))
            dest=folder(root);dest.mkdir(parents=True,exist_ok=True)
            fd,name=tempfile.mkstemp(dir=dest,suffix=".tmp")
            try:
                with os.fdopen(fd,"w",encoding="utf8") as stream:json.dump(value,stream,ensure_ascii=False,indent=2)
                os.replace(name,dest/(document_id+".json"))
            finally:
                if os.path.exists(name):os.unlink(name)
        from foi_storage.documents import archive, register
        if source_path is None:archive(root,raw)
        else:
            if register(root,source_path,expected_sha256=digest)!=document_id:raise ValueError('SOURCE_IDENTITY_MISMATCH')
    from foi_details.worker import enqueue, DetailQueueError
    try:enqueue(root,value)
    except Exception:raise DetailQueueError('分類已保存，細表工作未成功排程') from None
    from foi_cases.worker import enqueue as enqueue_cases
    try:enqueue_cases(root,value)
    except Exception:raise DetailQueueError('分類已保存，Case工作未成功排程') from None
    if export_snapshot:
        from .csv_export import export_all
        export_all(root,version=VERSION)
    return value,reused


def database(root):
    path=Path(root)/"api"/"rcode"/"events.sqlite3";path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=30)
    db.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, record_id TEXT, body TEXT)")
    db.commit();return db


def record_versions(root,record_id):
    path=Path(root)/"api"/"rcode"/"events.sqlite3"
    if not path.exists():return []
    with closing(sqlite3.connect(path)) as db:
        return [json.loads(row[0]) for row in db.execute("SELECT body FROM events WHERE record_id=? ORDER BY id",(record_id,))]


def process_records(root,records):
    """只處理本次記錄，不掃描整個資料夾。失敗逐份保存，不中斷其他文件。"""
    root=Path(root).resolve()
    records=list(records)
    summary={"version":VERSION,"classified":0,"needs_review":0,"reused":0,"skipped":0,"failed":0,"items":[]}
    summary['document_index']=[]
    for record in records:
        # 原檔索引涵蓋兩種文件；是否分類另由下方既有規則決定。
        download=record.get('pdf_download') or {}
        if download.get('status') in ('downloaded','skipped_existing'):
            indexed={'record_id':str(record.get('record_id') or ''),'document_id':None,'status':'unavailable'}
            try:
                from foi_storage.documents import register
                source=Path((record.get('local_files') or {})['pdf_path']).resolve()
                if not source.is_relative_to(root/'pdfs'):raise ValueError('SOURCE_PATH_OUTSIDE_ROOT')
                if hashlib.sha256(source.read_bytes()).hexdigest()!=download.get('sha256'):raise ValueError('SOURCE_HASH_MISMATCH')
                indexed.update(document_id=register(root,source,expected_sha256=download.get('sha256')),status='indexed')
            except (OSError,ValueError,KeyError):indexed['status']='source_unverified'
            summary['document_index'].append(indexed)
        category=(record.get("decision_category") or {}).get("value")
        if category=="I03":
            summary["skipped"]+=1
            summary["items"].append({"record_id":str(record.get("record_id") or ""),"status":"skipped","reason":"NOT_INADMISSIBLE"})
            continue
        item={"record_id":str(record.get("record_id") or ""),"source_case_number":record.get("case_number"),
              "version":VERSION,"document_id":None,"status":"failed","error":None,
              "recorded_at":datetime.now(timezone.utc).isoformat()}
        error="CLASSIFICATION_FAILED"
        try:
            if category!="100":error="DOCUMENT_CATEGORY_UNKNOWN";raise ValueError()
            download=record.get("pdf_download") or {}
            if download.get("status") not in ("downloaded","skipped_existing"):error="DOWNLOAD_NOT_READY";raise ValueError()
            name=(record.get("local_files") or {}).get("pdf_path")
            if not name:error="SOURCE_PATH_MISSING";raise ValueError()
            path=Path(name).resolve()
            if not path.is_relative_to(root/"pdfs"):error="SOURCE_PATH_OUTSIDE_ROOT";raise ValueError()
            if not path.is_file():error="SOURCE_FILE_MISSING";raise ValueError()
            if path.stat().st_size>20_000_000:error="PDF_TOO_LARGE";raise ValueError()
            raw=path.read_bytes();digest=hashlib.sha256(raw).hexdigest()
            if digest!=download.get("sha256"):error="SOURCE_HASH_MISMATCH";raise ValueError()
            value,reused=classify_and_store(root,raw,export_snapshot=False,source_path=path)
            item.update(document_id=value["document_id"],status=value["status"],reused=reused,
                        r_codes=value["r_codes"],uncertain_codes=value["uncertain_codes"],
                        result_url="/api/v1/rcode/results/"+value["document_id"]+"?version="+VERSION)
            number=re.fullmatch(r"\s*(\d{2,3})年評字第(\d+)號\s*",str(record.get("case_number") or ""))
            expected=f"{int(number[1])}-{int(number[2])}" if number else None
            headers=value.get("case_numbers",[])
            identity_errors=[];notices=[]
            if not headers:identity_errors.append("PDF_HEADER_NUMBER_UNKNOWN")
            elif len(headers)!=1:identity_errors.append("PDF_HEADER_MULTIPLE_NUMBERS")
            if not expected:notices.append("OFFICIAL_CASE_NUMBER_UNKNOWN")
            elif headers and expected not in headers:notices.append("SOURCE_HEADER_NUMBER_MISMATCH")
            item.update(**analysis_identity(headers),pdf_case_numbers=headers,
                        source_identity_status="needs_review" if identity_errors else "notice" if notices else "matched",
                        source_identity_review_required=bool(identity_errors),
                        source_identity_reasons=identity_errors,source_identity_notices=notices)
            if value["status"]=="out_of_scope":
                item.update(status="needs_review",error="DOCUMENT_TYPE_CONFLICT")
            summary["reused" if reused else "classified" if item["status"]=="classified" else "needs_review"]+=1
        except Exception:
            item["error"]=error;summary["failed"]+=1
        # 結果持久化失敗須回報上層，不把未保存的結果宣稱成功。
        with closing(database(root)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                last=db.execute("SELECT body FROM events WHERE record_id=? ORDER BY id DESC LIMIT 1",(item["record_id"],)).fetchone()
                previous=json.loads(last[0]) if last else {}
                same=item.get("reused") and all(previous.get(k)==item.get(k) for k in ("document_id","version","status","error","source_case_number","source_identity_status","source_identity_reasons","source_identity_notices","identity_policy"))
                if not same:db.execute("INSERT INTO events(record_id,body) VALUES (?,?)",(item["record_id"],json.dumps(item,ensure_ascii=False)))
        summary["items"].append(item)
    from .csv_export import export_all
    export_all(root,version=VERSION,records=records)
    return summary
