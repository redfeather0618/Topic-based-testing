"""唯讀細表項目與來源基準；所有路徑相對資料根，不建立檔案。"""
import copy,json,sqlite3
from pathlib import Path
from foi_api.models import ApiError
from foi_storage.documents import checked
from foi_rcode.review_store import sha,encode
from .store import DetailStore
from .models import Outcome

def fail(status,code,message):raise ApiError(status,code,message)

def within(root,relative):
    root=Path(root).resolve();path=(root/relative).resolve()
    if Path(relative).is_absolute() or not path.is_relative_to(root):raise ValueError('來源路徑越界')
    return path

def pdf_bytes(root,doc):
    root=Path(root).resolve();path=root/'api/documents.sqlite3'
    if not path.exists():raise FileNotFoundError('PDF索引不存在')
    if not path.resolve().is_relative_to(root):raise ValueError('PDF索引越界')
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:paths=db.execute('SELECT relative_path FROM locations WHERE document_id=?',(doc,)).fetchall()
    conflict=False
    for (relative,) in paths:
        path=checked(root,relative)
        if not path.is_file():continue
        raw=path.read_bytes()
        if sha(raw)==doc[4:]:return raw
        conflict=True
    if conflict:raise ValueError('PDF雜湊不符')
    raise FileNotFoundError('PDF不可讀')

class DetailRegistry:
    def __init__(self,root):self.root=Path(root).resolve();self.store=DetailStore(root)
    def items(self,*,history=False):
        records=[]
        with self.store.db() as db:
            if db is None:return []
            rows=db.execute('SELECT j.id,j.document_id,j.payload,j.created,o.payload,o.sha256 FROM jobs j JOIN outputs o ON o.job_id=j.id ORDER BY j.created DESC,j.id DESC').fetchall()
        seen=set()
        try:
            for jid,doc,source,created,raw,digest in rows:
                if sha(raw.encode())!=digest:raise ValueError('輸出損毀')
                outcome=json.loads(raw);Outcome.model_validate(outcome)
                if outcome['document_id']!=doc or outcome['pdf_sha256']!=doc[4:]:raise ValueError('文件身分不符')
                if not history and doc in seen:continue
                seen.add(doc);source=json.loads(source)
                if outcome.get('source') and outcome['source']!=source:raise ValueError('來源基準被改綁')
                if outcome['workflow_version']!=source.get('workflow_version') or outcome['classification_version']!=source.get('classification_version'):raise ValueError('流程來源版本不符')
                if outcome['rule_source_version']!=source.get('rule_source_version') and not(outcome['rule_source_version'] is None and source.get('rule_source_version')=='unavailable'):raise ValueError('規則來源版本不符')
                for index,item in enumerate(outcome['items']):
                    identifier='di-'+sha(encode([jid,digest,index]).encode())
                    records.append({'detail_item_id':identifier,'detail_job_id':jid,'detail_result_sha256':digest,'document_id':doc,'pdf_sha256':doc[4:],'item_index':index,'r_code':item['r_code'],'created_at':created,'workflow_version':outcome['workflow_version'],'classification_version':outcome['classification_version'],'rule_source_version':outcome['rule_source_version'],'source':source,'original_item':copy.deepcopy(item)})
        except (ValueError,KeyError,TypeError):fail(503,'detail_store_unavailable','細表輸出或身分無法驗證')
        return records
    def get(self,identifier):
        row=next((r for r in self.items(history=True) if r['detail_item_id']==identifier),None)
        if row is None:fail(404,'detail_item_not_found','找不到此細表項目')
        return row
    def source_bundle(self,row):
        source=row['source'];doc=row['document_id'];version=row['classification_version']
        try:
            rp=within(self.root,f'api/rcode/{version}/{doc}.json');raw=rp.read_bytes()
            sp=within(self.root,f'api/sections/sections-v2/{doc}.json');section=sp.read_bytes()
            if sha(raw)!=source['classification_sha256'] or sha(section)!=source['section_sha256']:fail(409,'detail_baseline_changed','分類或章節版本已變動')
            value=json.loads(raw);sections=json.loads(section)
            if value['document_id']!=doc or sections['document_id']!=doc or sections['pdf_sha256']!=doc[4:]:raise ValueError('身分不符')
            pdf_bytes(self.root,doc)
            return {'classification':value,'sections':sections,'section_sha256':sha(section)}
        except ApiError:raise
        except FileNotFoundError:fail(503,'detail_source_unavailable','原PDF、分類或章節不可讀')
        except (OSError,ValueError,KeyError,sqlite3.Error):fail(503,'detail_source_unavailable','原始來源無法驗證')
    def source_status(self,row):
        try:self.source_bundle(row);return 'current'
        except ApiError as e:return 'stale' if e.status==409 else 'source_unavailable'
