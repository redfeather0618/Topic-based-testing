import pytest
@pytest.fixture(autouse=True)
def isolate_sections_for_fake_pdf(request,monkeypatch):
    if request.node.name!='test_real_pdf_from_crawler_to_api':
        monkeypatch.setattr('foi_rcode.sections.store_sections',lambda *a:None)

"""爬蟲完成後自動分類；替身只驗證調度，不冒充分類準確率。"""
import hashlib
from pathlib import Path
from foi_rcode import integration


def record(root, raw=b"pdf-a", rid="1", category="100"):
    p=root/"pdfs"/(rid+".pdf");p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
    return {"record_id":rid,"case_number":"115年評字第1號","decision_category":{"value":category},
            "local_files":{"pdf_path":str(p)},"pdf_download":{"status":"downloaded","sha256":hashlib.sha256(raw).hexdigest()}}


def result(raw):
    h=hashlib.sha256(raw).hexdigest()
    return {"version":integration.VERSION,"document_id":"doc-"+h,"pdf_sha256":h,"status":"classified",
            "r_codes":["R01"],"uncertain_codes":[],"review_reasons":[],"case_numbers":["115-1"],
            "human_review_status":"not_performed","effective_case_mapping":False}


def test_repeat_and_updated_bytes(tmp_path,monkeypatch):
    calls=[]
    def classify(raw):calls.append(raw);return result(raw)
    monkeypatch.setattr(integration,"classify_pdf",classify)
    a=record(tmp_path)
    first=integration.process_records(tmp_path,[a]);second=integration.process_records(tmp_path,[a])
    assert first["classified"]==1 and second["reused"]==1 and len(calls)==1
    b=record(tmp_path,b"pdf-b")
    assert integration.process_records(tmp_path,[b])["classified"]==1
    versions=integration.record_versions(tmp_path,"1")
    assert len(versions)==2 and len({v["document_id"] for v in versions})==2
    assert integration.load_result(tmp_path,first["items"][0]["document_id"])["pdf_sha256"]==a["pdf_download"]["sha256"]


def test_failure_isolated_and_retried(tmp_path,monkeypatch):
    a=record(tmp_path,b"bad","1");b=record(tmp_path,b"good","2")
    def classify(raw):
        if raw==b"bad":raise ValueError("private path")
        return result(raw)
    monkeypatch.setattr(integration,"classify_pdf",classify)
    out=integration.process_records(tmp_path,[a,b])
    assert out["failed"]==1 and out["classified"]==1 and "private" not in str(out)
    monkeypatch.setattr(integration,"classify_pdf",result)
    assert integration.process_records(tmp_path,[a])["classified"]==1
    assert len(integration.record_versions(tmp_path,"1"))==2


def test_other_type_and_failed_download_not_classified(tmp_path,monkeypatch):
    def forbidden(raw):raise AssertionError("不可解析")
    monkeypatch.setattr(integration,"classify_pdf",forbidden)
    a=record(tmp_path,category="I03");b=record(tmp_path,rid="2");b["pdf_download"]["status"]="error"
    out=integration.process_records(tmp_path,[a,b])
    assert out["skipped"]==1 and out["failed"]==1


def test_hash_and_path_validation(tmp_path,monkeypatch):
    monkeypatch.setattr(integration,"classify_pdf",lambda raw:(_ for _ in ()).throw(AssertionError("不應執行")))
    a=record(tmp_path);a["pdf_download"]["sha256"]="0"*64
    assert integration.process_records(tmp_path,[a])["items"][0]["error"]=="SOURCE_HASH_MISMATCH"
    a["local_files"]["pdf_path"]=str(tmp_path.parent/"outside.pdf")
    assert integration.process_records(tmp_path,[a])["items"][0]["error"]=="SOURCE_PATH_OUTSIDE_ROOT"


def test_cli_common_entry_calls_integration(tmp_path,monkeypatch):
    import foi_ods_crawler as crawler
    args=crawler.parse_args(["--roc-year","115","--output-root",str(tmp_path)])
    data={"records":[record(tmp_path)],"validation":{"complete":True}}
    monkeypatch.setattr(crawler,"_crawl_unlocked",lambda *a,**k:data)
    monkeypatch.setattr(integration,"classify_pdf",result)
    out=crawler.crawl(args)
    assert out["classification"]["classified"]==1


def test_metadata_only_does_not_classify(tmp_path,monkeypatch):
    import foi_ods_crawler as crawler
    args=crawler.parse_args(["--roc-year","115","--output-root",str(tmp_path),"--metadata-only"])
    monkeypatch.setattr(crawler,"_crawl_unlocked",lambda *a,**k:{"records":[]})
    monkeypatch.setattr(integration,"process_records",lambda *a:(_ for _ in ()).throw(AssertionError("不可分類")))
    assert "classification" not in crawler.crawl(args)


def test_real_pdf_from_crawler_to_api(tmp_path,monkeypatch):
    import os,pytest,time
    from fastapi.testclient import TestClient
    from foi_api.app import create_app
    from foi_api.config import Settings
    import foi_ods_crawler as crawler
    source=os.environ.get("FOI_TEST_REAL_PDF")
    if not source:pytest.skip("未指定選用的真實 PDF")
    original=Path(source)
    raw=original.read_bytes();source_hash=hashlib.sha256(raw).hexdigest()
    def local_crawl(args,progress_callback=None):
        r=record(tmp_path,raw,"1145694");r["case_number"]="114年評字第5694號"
        return {"records":[r],"validation":{"complete":True,"scope_status":"complete","unique_record_count":1,"metadata_errors":[],"pdf_errors":[]}}
    monkeypatch.setattr(crawler,"_crawl_unlocked",local_crawl)
    app=create_app(Settings(token="test",data_root=tmp_path,annotation_root=tmp_path/"gold"))
    headers={"Authorization":"Bearer test"}
    with TestClient(app) as client:
        for i in range(2):
            response=client.post("/api/v1/crawl-jobs",json={"roc_year":115},headers=headers)
            assert response.status_code==202,response.text
            job=response.json()
            for _ in range(200):
                job=client.get(job["status_url"],headers=headers).json()
                if job["status"] not in ("queued","running"):break
                time.sleep(.01)
            assert job["status"]=="succeeded",job
            summary=job["classification"]
            assert summary["classified" if i==0 else "reused"]==1
            item=summary["items"][0]
            result=client.get(item["result_url"],headers=headers).json()
            assert result["r_codes"]==["R01"] and result["pdf_sha256"]==source_hash
        events=client.get("/api/v1/rcode/records/1145694/versions",headers=headers).json()["events"]
        assert len(events)==1
        assert client.get("/api/v1/rcode/records/1145694/versions").status_code==401
    assert hashlib.sha256(original.read_bytes()).hexdigest()==source_hash
    assert not (tmp_path/"gold").exists()


def test_pending_result_is_reused_without_becoming_approved(tmp_path,monkeypatch):
    def pending(raw):
        value=result(raw);value.update(status="needs_review",uncertain_codes=["R09"])
        return value
    monkeypatch.setattr(integration,"classify_pdf",pending)
    row=record(tmp_path)
    assert integration.process_records(tmp_path,[row])["needs_review"]==1
    second=integration.process_records(tmp_path,[row])
    assert second["reused"]==1 and second["items"][0]["status"]=="needs_review"
    value=integration.load_result(tmp_path,second["items"][0]["document_id"])
    assert not value["effective_case_mapping"] and value["human_review_status"]=="not_performed"


def test_algorithm_version_reprocesses_and_preserves_old_result(tmp_path,monkeypatch):
    monkeypatch.setattr(integration,"classify_pdf",result)
    row=record(tmp_path);integration.process_records(tmp_path,[row])
    old_folder=integration.folder(tmp_path)
    monkeypatch.setattr(integration,"VERSION","isolated-test-v2")
    assert integration.process_records(tmp_path,[row])["classified"]==1
    assert len(list(old_folder.glob("*.json")))==1
    assert len(integration.record_versions(tmp_path,"1"))==2


def test_metadata_type_cannot_override_pdf_type(tmp_path,monkeypatch):
    def accepted(raw):
        value=result(raw);value.update(status="out_of_scope",r_codes=[])
        return value
    monkeypatch.setattr(integration,"classify_pdf",accepted)
    summary=integration.process_records(tmp_path,[record(tmp_path)])
    assert summary["needs_review"]==1
    assert summary["items"][0]["error"]=="DOCUMENT_TYPE_CONFLICT"


def test_api_reads_explicit_old_classification_version(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    from foi_api.app import create_app
    from foi_api.config import Settings
    monkeypatch.setattr(integration,"classify_pdf",result)
    row=record(tmp_path);first=integration.process_records(tmp_path,[row]);old=integration.VERSION
    monkeypatch.setattr(integration,"VERSION","isolated-test-v2")
    second=integration.process_records(tmp_path,[row])
    app=create_app(Settings(token="test",data_root=tmp_path,annotation_root=tmp_path/"gold"))
    with TestClient(app) as c:
        headers={"Authorization":"Bearer test"}
        assert c.get(first["items"][0]["result_url"],headers=headers).json()["version"]==old
        assert c.get(second["items"][0]["result_url"],headers=headers).json()["version"]=="isolated-test-v2"


def test_source_number_conflict_does_not_block_pdf_classification(tmp_path,monkeypatch):
    def classify(raw):
        value=result(raw);value["case_numbers"]=["115-1939"];return value
    monkeypatch.setattr(integration,"classify_pdf",classify)
    row=record(tmp_path);row["case_number"]="115年評字第000752號"
    out=integration.process_records(tmp_path,[row]);item=out["items"][0]
    assert item["status"]=="classified" and item["r_codes"]==["R01"]
    assert item["source_identity_status"]=="notice"
    assert item["analysis_case_number"]=="115-1939"
    assert item["source_identity_review_required"] is False
    assert item["source_identity_reasons"]==[]
    assert item["source_identity_notices"]==["SOURCE_HEADER_NUMBER_MISMATCH"]
    assert integration.record_versions(tmp_path,"1")[-1]["source_identity_status"]=="notice"
