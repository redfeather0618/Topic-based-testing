"""分類索引不搬動PDF、不把待確認碼歸為正式分類。"""
import json,hashlib,shutil
from pathlib import Path
import pytest
from foi_storage.documents import register

def fixture(root,status='classified',codes=None):
 raw=b'%PDF-1.4\narchive test bytes';digest=hashlib.sha256(raw).hexdigest();doc='doc-'+digest
 pdf=root/'pdfs/sample.pdf';pdf.parent.mkdir(parents=True);pdf.write_bytes(raw);register(root,pdf)
 data={'version':'rcode-full-reasons-10','document_id':doc,'pdf_sha256':digest,'status':status,'r_codes':codes or ['R01','R06'],'uncertain_codes':['R09'] if status=='needs_review' else [],'review_reasons':['CONFLICT'] if status=='needs_review' else [],'case_numbers':['115-1'],'analysis_case_numbers':['114-9']}
 p=root/'api/rcode/rcode-full-reasons-10'/f'{doc}.json';p.parent.mkdir(parents=True);p.write_text(json.dumps(data),encoding='utf8');return doc,raw

def test_archive_multicode_and_relocation(tmp_path):
 from foi_rcode.archive import build_archive
 root=tmp_path/'data';doc,raw=fixture(root);out=tmp_path/'archive';r=build_archive(root,out)
 assert r['classified']==1 and (out/'R01'/f'{doc}.json').exists() and (out/'R06'/f'{doc}.json').exists()
 record=json.loads((out/'R01'/f'{doc}.json').read_text(encoding='utf8'))
 assert record['analysis_case_numbers']==['114-9'] and record['pdf_relative_path']=='pdfs/sample.pdf'
 assert str(root) not in json.dumps(record)
 moved=tmp_path/'moved';shutil.copytree(root,moved)
 assert (moved/record['pdf_relative_path']).read_bytes()==raw
 assert record['detail_review_status']=='not_implied_by_main_classification'
 with pytest.raises(FileExistsError):build_archive(root,out)

def test_archive_pending_cannot_be_silently_promoted(tmp_path):
 from foi_rcode.archive import build_archive
 root=tmp_path/'data';doc,raw=fixture(root,'needs_review');out=tmp_path/'archive';r=build_archive(root,out)
 assert r['needs_review']==1 and (out/'needs_review'/f'{doc}.json').exists()
 assert not (out/'R09'/f'{doc}.json').exists() and (root/'pdfs/sample.pdf').read_bytes()==raw

def test_archive_tampered_pdf_and_root_boundary(tmp_path):
 from foi_rcode.archive import build_archive
 root=tmp_path/'data';doc,_=fixture(root);(root/'pdfs/sample.pdf').write_bytes(b'changed')
 r=build_archive(root,tmp_path/'archive');assert r['source_unavailable']==1 and r['classified']==0
 with pytest.raises(ValueError):build_archive(root,root/'archive')


def test_archive_rejects_cache_from_different_version(tmp_path):
 from foi_rcode.archive import build_archive
 root=tmp_path/'data';doc,_=fixture(root)
 p=root/'api/rcode/rcode-full-reasons-10'/f'{doc}.json';x=json.loads(p.read_text(encoding='utf8'));x['version']='other-version';p.write_text(json.dumps(x),encoding='utf8')
 with pytest.raises(ValueError):build_archive(root,tmp_path/'archive')
 assert not (tmp_path/'archive').exists()
