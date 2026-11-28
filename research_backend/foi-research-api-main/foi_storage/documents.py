"""可重建文件位置索引。資料庫僅保存資料根內相對路徑，不保存分類答案。"""
import hashlib
import json
import re
import sqlite3
import os
import tempfile
import portalocker
from functools import wraps
from contextlib import contextmanager
from pathlib import Path


def identity(document_id):
    if not re.fullmatch(r'doc-[a-f0-9]{64}',document_id):
        raise ValueError('INVALID_DOCUMENT_ID')
    return document_id[4:]


def checked(root, relative):
    root=Path(root).resolve()
    path=(root/relative).resolve()
    if Path(relative).is_absolute() or not path.is_relative_to(root/'pdfs'):
        raise ValueError('PATH_OUTSIDE_PDF_ROOT')
    return path


@contextmanager
def database(root):
    path=Path(root)/'api/documents.sqlite3';path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=30)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS locations (document_id TEXT NOT NULL, relative_path TEXT NOT NULL UNIQUE, size_bytes INTEGER NOT NULL, PRIMARY KEY(document_id,relative_path))')
        yield db
        db.commit()
    finally:db.close()


def serialized(function):
    @wraps(function)
    def wrapped(root,*args,**kwargs):
        lock=Path(root)/'locks/document-index.lock';lock.parent.mkdir(parents=True,exist_ok=True)
        with portalocker.Lock(str(lock),timeout=30):
            return function(root,*args,**kwargs)
    return wrapped


@serialized
def register(root,path,expected_sha256=None):
    root=Path(root).resolve();path=Path(path).resolve()
    relative=path.relative_to(root).as_posix();checked(root,relative)
    raw=path.read_bytes()
    digest=hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and digest!=expected_sha256:raise ValueError('SOURCE_HASH_MISMATCH')
    document_id='doc-'+digest
    with database(root) as db:
        db.execute('INSERT OR REPLACE INTO locations VALUES (?,?,?)',(document_id,relative,len(raw)))
    return document_id


@serialized
def rebuild(root):
    """只掃描目前資料根pdfs；不依賴舊metadata絕對路徑、不重新分類。"""
    root=Path(root).resolve();rows=[];errors=[]
    for path in sorted((root/'pdfs').rglob('*')):
        if path.suffix.lower()!='.pdf':continue
        relative=path.relative_to(root).as_posix()
        try:
            safe=checked(root,relative);raw=safe.read_bytes()
            if not raw.startswith(b'%PDF-'):raise ValueError('NOT_PDF')
            rows.append(('doc-'+hashlib.sha256(raw).hexdigest(),relative,len(raw)))
        except (OSError,ValueError) as exc:
            errors.append({'relative_path':relative,'error':type(exc).__name__})
    # 同一交易替換衍生索引；失敗會rollback，不碰PDF或分類JSON。
    with database(root) as db:
        db.execute('DELETE FROM locations')
        db.executemany('INSERT INTO locations VALUES (?,?,?)',rows)
    return {'documents':len({r[0] for r in rows}),'locations':len(rows),'errors':errors}


def locations(root,document_id):
    identity(document_id)
    with database(root) as db:
        return [row[0] for row in db.execute('SELECT relative_path FROM locations WHERE document_id=? ORDER BY relative_path',(document_id,))]


def read_pdf(root,document_id):
    digest=identity(document_id);conflict=False
    for relative in locations(root,document_id):
        path=checked(root,relative)
        try:raw=path.read_bytes()
        except FileNotFoundError:continue
        if hashlib.sha256(raw).hexdigest()!=digest:
            conflict=True;continue
        return raw
    if conflict:raise ValueError('PDF_INTEGRITY_MISMATCH')
    raise FileNotFoundError('ORIGINAL_PDF_UNAVAILABLE')


def describe(root,document_id):
    identity(document_id)
    state='missing'
    try:read_pdf(root,document_id);state='available'
    except FileNotFoundError:pass
    except ValueError:state='integrity_error'
    versions=[]
    from foi_rcode.integration import load_result
    for folder in sorted((Path(root)/'api/rcode').glob('*')):
        if folder.is_dir() and (folder/(document_id+'.json')).is_file():
            load_result(root,document_id,folder.name)
            versions.append(folder.name)
    return {'document_id':document_id,'sha256':document_id[4:],'available':state=='available',
            'original_status':state,'classification_versions':versions,
            'pdf_url':'/api/v1/rcode/documents/'+document_id+'/pdf'}


def archive(root,raw,namespace="uploads"):
    """僅封存已解析成功的上傳bytes；內容定址、不覆寫既有原檔。"""
    digest=hashlib.sha256(raw).hexdigest()
    if namespace not in ('uploads','imports'):raise ValueError('INVALID_NAMESPACE')
    relative='pdfs/'+namespace+'/'+digest+'.pdf';path=checked(root,relative)
    path.parent.mkdir(parents=True,exist_ok=True)
    # 暫存寫完後以硬連結原子發布，不讓中斷寫入成為正式原檔。
    fd,name=tempfile.mkstemp(dir=path.parent,suffix='.tmp')
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        try:os.link(name,path)
        except FileExistsError:
            if path.read_bytes()!=raw:raise ValueError('ARCHIVE_INTEGRITY_MISMATCH') from None
    finally:Path(name).unlink(missing_ok=True)
    return register(root,path)


def import_pdfs(root,source_root,wanted_sha256=None):
    """明確指定外部來源後唯讀複製；不按案號配對、不修改來源。"""
    root=Path(root).resolve();source=Path(source_root).resolve()
    if not source.is_dir():raise ValueError('IMPORT_SOURCE_MISSING')
    if root==source or root.is_relative_to(source) or source.is_relative_to(root):raise ValueError('IMPORT_SOURCE_DATA_ROOT_OVERLAP')
    result={'imported':0,'reused':0,'filtered':0,'errors':[]}
    for path in sorted(source.rglob('*')):
        if path.suffix.lower()!='.pdf':continue
        try:
            if not path.resolve().is_relative_to(source):raise ValueError('IMPORT_PATH_OUTSIDE_SOURCE')
            raw=path.read_bytes();digest=hashlib.sha256(raw).hexdigest()
            if wanted_sha256 is not None and digest not in wanted_sha256:
                result['filtered']+=1;continue
            if not raw.startswith(b'%PDF-'):raise ValueError('NOT_PDF')
            doc='doc-'+digest
            try:
                if read_pdf(root,doc)==raw:
                    result['reused']+=1;continue
            except (FileNotFoundError,ValueError):pass
            archive(root,raw,namespace='imports');result['imported']+=1
        except (OSError,ValueError) as exc:
            result['errors'].append({'source_name':path.name,'error':type(exc).__name__})
    return result


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='重建所有受理／不受理PDF索引，不重跑分類')
    parser.add_argument('--data-root',required=True)
    parser.add_argument('--import-root',action='append',default=[],help='明確指定唯讀歷史PDF目錄；複製到資料根再重建')
    args=parser.parse_args()
    imports=[import_pdfs(args.data_root,source) for source in args.import_root]
    print(json.dumps({'imports':imports,**rebuild(args.data_root)},ensure_ascii=False,indent=2))
