"""小批次複製須保留原件、阻擋衝突，核驗後才啟用衍生路徑。"""
import copy
import hashlib
import json
from pathlib import Path

import pytest
from foi_storage import register_sources
from foi_storage.migration import plan_migration, apply_migration, verify_migration, LocationIndex


@pytest.fixture
def batch(tmp_path):
    root=tmp_path/'unified'; old=tmp_path/'old'
    for p in (root,old):(p/'metadata').mkdir(parents=True)
    pdf=old/'pdfs/roc115/不受理決定書/其他/114年評字第5638號.pdf'
    pdf.parent.mkdir(parents=True);pdf.write_bytes(b'%PDF-test-original')
    record={'record_id':'123','case_number':'114年評字第5638號',
            'local_files':{'pdf_path':str(pdf)},'pdf_download':{'sha256':hashlib.sha256(pdf.read_bytes()).hexdigest()}}
    source=old/'metadata/cases.json'
    source.write_text(json.dumps({'query':{'roc_year':115},'records':[record]}),encoding='utf8')
    register_sources(root,[root,old],tmp_path)
    return root,old,source,pdf,record


def test_copy_verify_and_read_index_preserve_original_and_year(batch):
    from scripts.catalog_sources import build_index
    root,old,source,pdf,record=batch; raw=source.read_bytes()
    plan=plan_migration(root,source)
    item=plan['files'][0]; target=Path(item['destination'])
    assert 'roc115' in target.parts and not target.exists()
    assert apply_migration(plan)['mode']=='dry_run'
    assert not target.exists()
    result=apply_migration(plan,execute=True)
    assert result['verified']==1
    assert target.read_bytes()==pdf.read_bytes()
    assert source.read_bytes()==raw
    assert verify_migration(plan)['verified']==1
    assert LocationIndex(root).resolve(source,record,pdf)==target
    row=build_index(root)['records'][0]
    assert row['current_path']==str(target) and row['original_path']==str(pdf)
    assert row['collection_roc_year']==115 and row['case_number'].startswith('114')
    assert apply_migration(plan,execute=True)['verified']==1  # 重跑不覆寫


@pytest.mark.parametrize('change',['unknown','wrong_hash','missing','escape'])
def test_unverified_or_outside_original_rejected(batch,change):
    root,old,source,pdf,record=batch
    data=json.loads(source.read_bytes())
    if change=='unknown':data['records'][0]['pdf_download']={}
    elif change=='wrong_hash':data['records'][0]['pdf_download']['sha256']='0'*64
    elif change=='missing':data['records'][0]['local_files']['pdf_path']=str(pdf.parent/'missing.pdf')
    else:data['records'][0]['local_files']['pdf_path']=str(root/'outside.pdf')
    source.write_text(json.dumps(data),encoding='utf8')
    with pytest.raises(ValueError):plan_migration(root,source)


@pytest.mark.parametrize('change',['source_bytes','metadata','destination','plan_escape'])
def test_preflight_refuses_changed_inputs_without_activation(batch,change):
    root,old,source,pdf,record=batch;plan=plan_migration(root,source)
    target=Path(plan['files'][0]['destination'])
    if change=='source_bytes':pdf.write_bytes(b'changed')
    elif change=='metadata':source.write_bytes(source.read_bytes()+b' ')
    elif change=='destination':target.parent.mkdir(parents=True);target.write_bytes(b'collision')
    else:plan['files'][0]['destination']=str(root.parent/'escape.pdf')
    with pytest.raises(ValueError):apply_migration(plan,execute=True)
    assert not list((root/'registry/pdf-locations').glob('*.json'))
    if change=='destination':assert target.read_bytes()==b'collision'


def test_corrupt_copy_is_never_silently_read_or_reused(batch):
    root,old,source,pdf,record=batch;plan=plan_migration(root,source)
    apply_migration(plan,execute=True)
    Path(plan['files'][0]['destination']).write_bytes(b'corrupt')
    with pytest.raises(ValueError):LocationIndex(root).resolve(source,record,pdf)
    with pytest.raises(ValueError):verify_migration(plan)
    assert pdf.read_bytes()==b'%PDF-test-original'


def test_changed_metadata_disables_old_override(batch):
    root,old,source,pdf,record=batch;plan=plan_migration(root,source)
    apply_migration(plan,execute=True)
    source.write_bytes(source.read_bytes()+b' ')
    assert LocationIndex(root).resolve(source,record,pdf)==pdf


def test_writer_lock_blocks_copy(batch):
    from foi_crawl_lock import CrawlerLock,LockBusy
    root,old,source,pdf,record=batch;plan=plan_migration(root,source)
    with CrawlerLock(old):
        with pytest.raises(LockBusy):apply_migration(plan,execute=True)
    assert not Path(plan['files'][0]['destination']).exists()


def test_tampered_active_registry_rejected(batch):
    root,old,source,pdf,record=batch;plan=plan_migration(root,source)
    apply_migration(plan,execute=True)
    active=next((root/'registry/pdf-locations').glob('*.json'))
    active.write_text('{}')
    with pytest.raises(ValueError):LocationIndex(root)


def test_interrupted_activation_does_not_break_existing_reads(batch,monkeypatch):
    root,old,source,pdf,record=batch;plan=plan_migration(root,source)
    real_open=Path.open
    class BrokenWriter:
        def __init__(self,path):self.path=path
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def write(self,raw):
            with real_open(self.path,'xb') as stream:stream.write(raw[:20])
            raise OSError('模擬啟用寫入中斷')
    def broken_open(path,mode='r',*args,**kwargs):
        if mode=='xb' and 'registry' in path.parts and path.suffix=='.json':return BrokenWriter(path)
        return real_open(path,mode,*args,**kwargs)
    with monkeypatch.context() as m:
        m.setattr(Path,'open',broken_open)
        with pytest.raises(OSError):apply_migration(plan,execute=True)
    assert LocationIndex(root).resolve(source,record,pdf)==pdf
    assert apply_migration(plan,execute=True)['verified']==1
