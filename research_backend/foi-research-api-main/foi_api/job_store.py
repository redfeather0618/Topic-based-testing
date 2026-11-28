"""SQLite交易保存任務與冪等鍵，不依賴程序記憶體判定重複。"""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from uuid import uuid4
from .models import ApiError, CrawlRequest, JobView, Progress, ErrorBody, utc_now


class JobStore:
    def __init__(self, db_path: Path):
        self.path = db_path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, scope TEXT NOT NULL,
                    status TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS request_keys (key TEXT PRIMARY KEY, scope TEXT NOT NULL,
                    job_id TEXT NOT NULL REFERENCES jobs(id));
            """)

    @contextmanager
    def _connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _decode(row) -> JobView:
        return JobView.model_validate_json(row[0])

    def create_or_reuse(self, request: CrawlRequest, key: str | None) -> tuple[JobView, bool]:
        scope = json.dumps(request.model_dump(mode="json"), sort_keys=True)
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if key is not None:
                known = db.execute("SELECT scope,job_id FROM request_keys WHERE key=?", (key,)).fetchone()
                if known:
                    if known[0] != scope:
                        raise ApiError(409, "idempotency_conflict", "同一冪等鍵不能用於不同參數")
                    return self._decode(db.execute("SELECT payload FROM jobs WHERE id=?", (known[1],)).fetchone()), False
            active = db.execute("SELECT payload,scope FROM jobs WHERE status IN ('queued','running')").fetchone()
            if active:
                job = self._decode(active)
                if active[1] != scope:
                    raise ApiError(409, "crawler_busy", "已有爬取任務執行中", {"active_job_id": job.job_id})
                fresh = False
            else:
                job_id, now = str(uuid4()), utc_now()
                job = JobView(job_id=job_id, status="queued", status_url=f"/api/v1/crawl-jobs/{job_id}",
                              created_at=now, updated_at=now, request=request)
                db.execute("INSERT INTO jobs VALUES (?,?,?,?)", (job_id, scope, job.status, job.model_dump_json()))
                fresh = True
            if key is not None:
                db.execute("INSERT INTO request_keys VALUES (?,?,?)", (key, scope, job.job_id))
            return job, fresh

    def get(self, job_id: str) -> JobView:
        with self._connection() as db:
            row = db.execute("SELECT payload FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise ApiError(404, "job_not_found", "找不到指定任務")
        return self._decode(row)

    def update(self, job_id: str, **changes) -> JobView:
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                raise ApiError(404, "job_not_found", "找不到指定任務")
            data = self._decode(row).model_dump(mode="json")
            data.update(changes, updated_at=utc_now())
            job = JobView.model_validate(data)
            db.execute("UPDATE jobs SET status=?,payload=? WHERE id=?", (job.status, job.model_dump_json(), job_id))
            return job

    def recover(self):
        # 只能在服務單例鎖取得後呼叫，避免誤改另一個活躍服務。
        with self._connection() as db:
            ids = [r[0] for r in db.execute("SELECT id FROM jobs WHERE status IN ('queued','running')")]
        for job_id in ids:
            job = self.get(job_id)
            progress = job.progress.model_copy(update={"stage": "finished"})
            self.update(job_id, status="interrupted", finished_at=utc_now(), progress=progress,
                        error=ErrorBody(code="service_interrupted", message="上次服務未正常完成，未自動重跑"))
