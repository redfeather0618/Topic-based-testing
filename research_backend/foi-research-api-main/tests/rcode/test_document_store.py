"""可攜式文件索引驗收；使用隔離資料根，不更動正式來源。"""
import hashlib
import shutil
import sqlite3
import pytest
from fastapi.testclient import TestClient
from foi_api.app import create_app
from foi_api.config import Settings
from foi_storage.documents import rebuild, read_pdf, describe


def test_move_rebuild_and_both_types(tmp_path):
    root=tmp_path/'old'
    for kind,raw in [('評議決定書',b'%PDF-decision'),('不受理決定書',b'%PDF-reject')]:
        p=root/'pdfs'/'roc115'/kind/'same.pdf';p.parent.mkdir(parents=True);p.write_bytes(raw)
    assert rebuild(root)['documents']==2
    moved=tmp_path/'new';shutil.copytree(root,moved);shutil.rmtree(root)
    for raw in [b'%PDF-decision',b'%PDF-reject']:
        doc='doc-'+hashlib.sha256(raw).hexdigest()
        assert read_pdf(moved,doc)==raw
        assert describe(moved,doc)['available'] is True
    (moved/'api/documents.sqlite3').unlink()
    assert rebuild(moved)['documents']==2
    assert rebuild(moved)['documents']==2
    with sqlite3.connect(moved/'api/documents.sqlite3') as db:
        paths=[r[0] for r in db.execute('select relative_path from locations')]
    assert all(not p.startswith(str(tmp_path)) for p in paths)


def test_missing_and_tampered(tmp_path):
    p=tmp_path/'pdfs/a.pdf';p.parent.mkdir();p.write_bytes(b'%PDF-original')
    rebuild(tmp_path);doc='doc-'+hashlib.sha256(p.read_bytes()).hexdigest()
    p.write_bytes(b'%PDF-changed')
    with pytest.raises(ValueError,match='INTEGRITY'):read_pdf(tmp_path,doc)
    p.unlink()
    with pytest.raises(FileNotFoundError):read_pdf(tmp_path,doc)


def test_authenticated_api_after_move(tmp_path):
    root=tmp_path/'original';p=root/'pdfs/a.pdf';p.parent.mkdir(parents=True);raw=b'%PDF-exact-bytes';p.write_bytes(raw)
    rebuild(root);new=tmp_path/'moved';shutil.copytree(root,new);shutil.rmtree(root)
    doc='doc-'+hashlib.sha256(raw).hexdigest()
    with TestClient(create_app(Settings(token='test',data_root=new,annotation_root=new/'gold'))) as c:
        url='/api/v1/rcode/documents/'+doc
        assert c.get(url+'/pdf').status_code==401
        headers={'Authorization':'Bearer test'}
        assert c.get(url,headers=headers).json()['available']
        response=c.get(url+'/pdf',headers=headers)
        assert response.content==raw
        assert response.headers['content-disposition'].startswith('inline')
        assert c.get(url+'/pdf?download=true',headers=headers).headers['content-disposition'].startswith('attachment')

def test_crawler_indexes_decisions_without_classifying(tmp_path,monkeypatch):
    from foi_rcode.integration import process_records
    raw=b'%PDF-decision';p=tmp_path/'pdfs/decision.pdf';p.parent.mkdir();p.write_bytes(raw)
    def forbidden(*args,**kwargs):raise AssertionError('受理文件不得分類')
    monkeypatch.setattr('foi_rcode.integration.classify_and_store',forbidden)
    result=process_records(tmp_path,[{'record_id':'official-1','decision_category':{'value':'I03'},
        'local_files':{'pdf_path':str(p)},'pdf_download':{'status':'downloaded','sha256':hashlib.sha256(raw).hexdigest()}}])
    doc='doc-'+hashlib.sha256(raw).hexdigest()
    assert read_pdf(tmp_path,doc)==raw
    assert result['skipped']==1
    assert result['document_index'][0]['document_id']==doc


def test_upload_archive_and_cache_without_reclassification(tmp_path,monkeypatch):
    import json
    from foi_rcode.integration import classify_and_store,folder
    from foi_rcode.core import VERSION
    raw=b'%PDF-cached-original';digest=hashlib.sha256(raw).hexdigest();doc='doc-'+digest
    dest=folder(tmp_path);dest.mkdir(parents=True)
    saved=json.dumps({'document_id':doc,'pdf_sha256':digest,'version':VERSION,'case_numbers':[]})
    (dest/(doc+'.json')).write_text(saved)
    monkeypatch.setattr('foi_rcode.sections.store_sections',lambda *a:None)
    monkeypatch.setattr('foi_rcode.integration.classify_pdf',lambda *a:pytest.fail('不可重跑分類'))
    assert classify_and_store(tmp_path,raw,export_snapshot=False)[1]
    assert read_pdf(tmp_path,doc)==raw
    assert (dest/(doc+'.json')).read_text()==saved


def test_traversal_is_rejected(tmp_path):
    from foi_storage.documents import database
    doc='doc-'+'a'*64
    with database(tmp_path) as db:
        db.execute('INSERT INTO locations VALUES (?,?,?)',(doc,'../outside.pdf',1))
    with pytest.raises(ValueError,match='PATH_OUTSIDE'):read_pdf(tmp_path,doc)

def test_duplicate_locations_and_api_integrity_error(tmp_path):
    from foi_storage.documents import register
    raw=b'%PDF-two-locations';a=tmp_path/'pdfs/a.pdf';a.parent.mkdir();a.write_bytes(raw)
    b=tmp_path/'pdfs/b.pdf';b.write_bytes(raw);doc=register(tmp_path,a);register(tmp_path,b)
    a.write_bytes(b'%PDF-tampered')
    assert read_pdf(tmp_path,doc)==raw
    b.write_bytes(b'%PDF-also-tampered')
    with TestClient(create_app(Settings(token='test',data_root=tmp_path,annotation_root=tmp_path/'gold'))) as c:
        response=c.get('/api/v1/rcode/documents/'+doc+'/pdf',headers={'Authorization':'Bearer test'})
        assert response.status_code==409
        assert response.json()['error']['code']=='pdf_integrity_error'


def test_index_does_not_assume_filename_identity(tmp_path):
    a=tmp_path/'pdfs/受理/115-1.pdf';b=tmp_path/'pdfs/不受理/115-1.pdf'
    a.parent.mkdir(parents=True);b.parent.mkdir(parents=True)
    a.write_bytes(b'%PDF-version1');b.write_bytes(b'%PDF-version2')
    assert rebuild(tmp_path)['documents']==2


def test_invalid_upload_does_not_archive(tmp_path):
    with TestClient(create_app(Settings(token='test',data_root=tmp_path,annotation_root=tmp_path/'gold'))) as c:
        response=c.post('/api/v1/rcode/classify',content=b'not a pdf',headers={'Authorization':'Bearer test'})
        assert response.status_code==422
    assert not list((tmp_path/'pdfs').rglob('*.pdf'))

def test_import_external_original_for_portable_root(tmp_path):
    from foi_storage.documents import import_pdfs
    source=tmp_path/'historic';source.mkdir();raw=b'%PDF-external-original';p=source/'original.pdf';p.write_bytes(raw)
    root=tmp_path/'portable';result=import_pdfs(root,source)
    doc='doc-'+hashlib.sha256(raw).hexdigest()
    assert result['imported']==1 and not result['errors']
    assert p.read_bytes()==raw
    assert read_pdf(root,doc)==raw
    assert import_pdfs(root,source)['reused']==1
    moved=tmp_path/'new';shutil.move(root,moved);shutil.rmtree(source)
    rebuild(moved)
    assert read_pdf(moved,doc)==raw

def test_import_rejects_source_inside_data_root(tmp_path):
    from foi_storage.documents import import_pdfs
    source=tmp_path/'pdfs';source.mkdir()
    with pytest.raises(ValueError,match='OVERLAP'):import_pdfs(tmp_path,source)
