"""任務保存、並發提交及重啟恢復。"""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import time
import pytest
from foi_api.job_store import JobStore
from foi_api.jobs import JobManager
from foi_api.models import ApiError, CrawlRequest


def completed(complete=True):
    return {"validation": {"complete": complete, "scope_status": "complete" if complete else "partial_or_failed",
            "unique_record_count": 2, "metadata_errors": [] if complete else ["bad"], "pdf_errors": []}}


def wait_terminal(manager, job_id):
    for _ in range(200):
        job = manager.store.get(job_id)
        if job.status not in {"queued", "running"}:
            return job
        time.sleep(.01)
    raise AssertionError("測試任務未結束")


def test_idempotency_and_busy_are_transactional(tmp_path):
    store = JobStore(tmp_path / "jobs.db")
    req = CrawlRequest(roc_year=115)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: store.create_or_reuse(req, "key"), range(8)))
    assert len({x[0].job_id for x in results}) == 1
    assert sum(x[1] for x in results) == 1
    same, fresh = store.create_or_reuse(req, None)
    assert not fresh and same.job_id == results[0][0].job_id
    for key in ("key", "other", None):
        with pytest.raises(ApiError) as err:
            store.create_or_reuse(CrawlRequest(roc_year=114), key)
        assert err.value.status == 409


@pytest.mark.parametrize("mode,want", [("ok", "succeeded"), ("partial", "partial"), ("fail", "failed")])
def test_worker_progress_and_results(tmp_path, mode, want):
    entered, release = Event(), Event()
    def runner(request, root, callback):
        callback({"stage": "querying", "records_discovered": 2})
        entered.set()
        assert release.wait(3)
        if mode == "fail":
            raise RuntimeError("C:/private/secret.pdf")
        return completed(mode == "ok")
    with JobManager(tmp_path, runner) as manager:
        job = manager.submit(CrawlRequest(roc_year=115), "key")
        assert entered.wait(2)
        active = manager.store.get(job.job_id)
        assert active.status == "running" and active.progress.records_discovered == 2
        assert active.progress.downloads_total is None
        assert manager.submit(CrawlRequest(roc_year=115), "key").job_id == job.job_id
        release.set()
        result = wait_terminal(manager, job.job_id)
        assert result.status == want and result.finished_at
        assert "private" not in result.model_dump_json()
        assert manager.submit(CrawlRequest(roc_year=115), "key").job_id == job.job_id


def test_restart_and_singleton_lock(tmp_path):
    store = JobStore(tmp_path / "api" / "jobs.sqlite3")
    stale, _ = store.create_or_reuse(CrawlRequest(roc_year=115), None)
    calls = []
    def runner(*args):
        calls.append(args)
        return completed()
    with JobManager(tmp_path, runner) as first:
        assert first.store.get(stale.job_id).status == "interrupted"
        with pytest.raises(Exception, match="占用"):
            with JobManager(tmp_path, runner):
                pass
        assert first.store.get(stale.job_id).status == "interrupted"
    assert calls == []
    with JobManager(tmp_path, runner):
        pass


def test_second_service_does_not_interrupt_live_job(tmp_path):
    entered, release = Event(), Event()
    def runner(*args):
        entered.set()
        release.wait(3)
        return completed()
    with JobManager(tmp_path, runner) as first:
        job = first.submit(CrawlRequest(roc_year=115), None)
        assert entered.wait(2)
        try:
            with pytest.raises(Exception, match="占用"):
                with JobManager(tmp_path, runner):
                    pass
            assert first.store.get(job.job_id).status == "running"
        finally:
            release.set()
