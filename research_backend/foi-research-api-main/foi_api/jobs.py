"""單一背景工作者；先落盤再執行，只有驗證通過才宣告成功。"""
from concurrent.futures import ThreadPoolExecutor
import logging
from pathlib import Path
from threading import Lock
from foi_crawl_lock import CrawlerLock, LockBusy
from .job_store import JobStore
from .models import ApiError, ErrorBody, Progress, ValidationSummary, utc_now

logger = logging.getLogger(__name__)


class JobManager:
    def __init__(self, data_root: Path, runner):
        self.root = data_root.resolve()
        self.runner = runner
        self._service_lock = CrawlerLock(self.root, "api-service.lock")
        self._submit_lock = Lock()
        self._executor = None

    def __enter__(self):
        self._service_lock.__enter__()
        try:
            self.store = JobStore(self.root / "api" / "jobs.sqlite3")
            self.store.recover()
            self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="foi-crawl")
        except BaseException:
            self._service_lock.__exit__()
            raise
        return self

    def __exit__(self, *args):
        with self._submit_lock:
            executor, self._executor = self._executor, None
        try:
            if executor:
                executor.shutdown(wait=True)
        finally:
            self._service_lock.__exit__()

    def submit(self, request, key):
        with self._submit_lock:
            if self._executor is None:
                raise ApiError(503, "service_unavailable", "服務正在關閉，請稍後再試")
            job, fresh = self.store.create_or_reuse(request, key)
            if fresh:
                try:
                    self._executor.submit(self._run, job.job_id, request)
                except Exception:
                    self.store.update(job.job_id, status="failed", finished_at=utc_now(),
                                      error=ErrorBody(code="dispatch_failed", message="任務無法啟動"))
                    raise ApiError(503, "dispatch_failed", "任務無法啟動") from None
            return job

    def _run(self, job_id, request):
        try:
            self.store.update(job_id, status="running", started_at=utc_now())
            def progress(value):
                self.store.update(job_id, progress=Progress.model_validate(value))
            data = self.runner(request, self.root, progress)
            raw = data["validation"]
            if not isinstance(raw["complete"], bool):
                raise ValueError("驗證結果缺少明確布林值")
            summary = ValidationSummary(complete=raw["complete"], scope_status=raw["scope_status"],
                                        unique_record_count=raw["unique_record_count"],
                                        metadata_error_count=len(raw["metadata_errors"]),
                                        pdf_error_count=len(raw["pdf_errors"]))
            current = self.store.get(job_id).progress.model_copy(update={"stage": "finished"})
            self.store.update(job_id, status="succeeded" if summary.complete else "partial",
                              validation=summary, classification=data.get("classification"), progress=current, finished_at=utc_now())
        except Exception as exc:
            logger.exception("爬取任務失敗 job_id=%s", job_id)
            error = ErrorBody(code="crawler_busy" if isinstance(exc, LockBusy) else "crawl_failed",
                              message="資料目錄正在使用中，請稍後建立新任務" if isinstance(exc, LockBusy)
                              else "爬取未完成，請提供任務編號給維護者查詢")
            current = self.store.get(job_id).progress.model_copy(update={"stage": "finished"})
            self.store.update(job_id, status="failed", error=error, progress=current, finished_at=utc_now())
