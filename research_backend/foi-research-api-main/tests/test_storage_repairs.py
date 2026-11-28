"""儲存修正只操作隔離測試資料，禁止外網。"""
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import pytest
import foi_ods_crawler as crawler
from foi_crawl_lock import CrawlerLock,LockBusy

def test_checkpoint_cannot_reuse_other_root(tmp_path):
 cache=SimpleNamespace(get=lambda key:([{'local_files':{'planned_pdf_path':str(tmp_path/'old/a.pdf')}}],{}))
 with pytest.raises(crawler.CrawlerError,match='checkpoint'):
  crawler.query_batch(client=None,checkpoint=cache,query_context={},target_range=crawler.DateRange(date(2026,1,1),date(2026,1,2)),category=crawler.SourceOption('100','不受理決定書'),dispute_filter=crawler.SourceOption('0','全部'),split_reason='',dispute_label_values={},pdf_root=tmp_path/'new')

def test_collision_rejected_before_downloading(tmp_path):
 rows=[{'record_id':n,'local_files':{'planned_pdf_path':str(tmp_path/'same.pdf')}} for n in ['1','2']]
 with pytest.raises(crawler.CrawlerError,match='collision'):
  crawler.download_all_pdfs(client=None,data={'records':rows},metadata_path=tmp_path/'meta.json',overwrite=False,progress_every=0)

def test_new_names_separate_record_ids(tmp_path):
 args=dict(case_number='115年評字第1號',roc_year=115,category_label='不受理決定書',dispute_type_label='其他',pdf_root=tmp_path)
 assert crawler.planned_local_files(**args,record_id='a')['planned_pdf_path']!=crawler.planned_local_files(**args,record_id='b')['planned_pdf_path']

def test_organizer_uses_crawler_lock_before_read(tmp_path):
 from organize_foi_pdfs import organize_collection
 with CrawlerLock(tmp_path):
  with pytest.raises(LockBusy):
   organize_collection(metadata_path=tmp_path/'metadata/a.json',checkpoint_path=None,validation_path=None,organization_report_path=tmp_path/'report.json',pdf_root=tmp_path/'pdfs',project_root=tmp_path,remove_old=False)

def test_redownload_keeps_old_bytes(tmp_path):
 path=tmp_path/'case.pdf';old=b'%PDF-1.4\nold\n%%EOF';new=b'%PDF-1.4\nnew\n%%EOF';path.write_bytes(old)
 response=SimpleNamespace(iter_content=lambda **kwargs:[new],headers={'content-type':'application/pdf'})
 client=SimpleNamespace(request=lambda *args,**kwargs:response)
 record={'record_id':'1','source':{'pdf_url':'https://example.invalid/pdf'},'local_files':{'planned_pdf_path':str(path)}}
 info=crawler.download_pdf(client=client,record=record,overwrite=True)
 assert path.read_bytes()==old
 assert Path(record['local_files']['planned_pdf_path']).read_bytes()==new
 assert info['sha256']!=__import__('hashlib').sha256(old).hexdigest()

def test_custom_pdf_root_cannot_bypass_owner_lock(tmp_path,monkeypatch):
 owner=tmp_path/'owner';other=tmp_path/'other';called=[]
 args=crawler.parse_args(['--output-root',str(other),'--pdf-root',str(owner/'pdfs')])
 monkeypatch.setattr(crawler,'_crawl_unlocked',lambda *a,**kw:called.append(1))
 with CrawlerLock(owner):
  with pytest.raises((LockBusy,crawler.CrawlerError)):crawler.crawl(args)
 assert not called

def test_custom_metadata_outside_root_rejected(tmp_path,monkeypatch):
 args=crawler.parse_args(['--output-root',str(tmp_path/'a'),'--output',str(tmp_path/'b/meta.json')])
 monkeypatch.setattr(crawler,'_crawl_unlocked',lambda *a,**kw:pytest.fail('不應寫入'))
 with pytest.raises(crawler.CrawlerError):crawler.crawl(args)
