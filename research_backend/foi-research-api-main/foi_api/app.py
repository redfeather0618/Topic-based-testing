"""爬蟲HTTP介面；生命周期統一管理背景任務與資料目錄鎖。"""
from contextlib import asynccontextmanager
import hmac
import logging
from typing import Annotated
from fastapi import FastAPI, Depends, Header, Query, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from starlette.exceptions import HTTPException
from starlette.middleware.cors import CORSMiddleware
from .catalog import Catalog
from .config import Settings
from .jobs import JobManager
from .models import ApiError, CrawlRequest, DocumentFilters, DocumentPage, DocumentView, JobView, ErrorEnvelope
from .runner import run_crawl
from .annotations_routes import annotation_router

logger = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False, description="維護者提供的開發存取權杖")


def create_app(settings: Settings, runner=run_crawl) -> FastAPI:
    catalog = Catalog(settings.data_root / "metadata")

    @asynccontextmanager
    async def lifespan(app):
        with JobManager(settings.data_root, runner) as manager:
            app.state.jobs = manager
            from foi_details.worker import DetailWorker
            detail_worker = DetailWorker(settings.data_root).start()
            try:
                yield
            finally:
                detail_worker.close()

    app = FastAPI(title="金融消費評議爬蟲 API", version="0.3.0", lifespan=lifespan,
                  description="文件查詢、背景補抓、五碼標註統計與案件明細；尚未提供對話功能。")
    app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins,
                       allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "If-Match"],
                       expose_headers=["Location", "X-Catalog-Stale", "Content-Disposition", "ETag", "X-Snapshot-Id", "X-Classification-Version", "X-Result-Count", "X-Result-SHA256", "X-Section-SHA256", "X-Detail-Job-Id", "X-Document-Id", "X-CSV-SHA256", "X-Detail-View"], allow_credentials=False)

    def error(status, code, message, details=None):
        return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "details": details or {}}},
                            headers={"WWW-Authenticate": "Bearer"} if status == 401 else None)

    @app.exception_handler(ApiError)
    async def api_error(_, exc):
        return error(exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_, exc):
        # 不回顯輸入值與ctx，避免token、路徑或任意文字進入錯誤回應。
        fields = [{"field": ".".join(map(str, item["loc"])), "type": item["type"]} for item in exc.errors()]
        malformed = any(item["type"] == "json_invalid" for item in exc.errors())
        return error(400 if malformed else 422, "invalid_request", "請檢查請求欄位與格式", {"fields": fields})

    @app.exception_handler(HTTPException)
    async def http_error(_, exc):
        return error(exc.status_code, "http_error", "找不到此介面或不支援此操作")

    @app.exception_handler(Exception)
    async def unexpected_error(request, exc):
        logger.error("API非預期錯誤", exc_info=exc)
        response = error(500, "internal_error", "服務暫時無法處理，請聯絡維護者")
        # 通用錯誤由外層ServerErrorMiddleware處理，不會經過內層CORS。
        origin = request.headers.get("origin")
        if origin in settings.allowed_origins:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
        return response

    def authorize(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        if credentials is None or not hmac.compare_digest(credentials.credentials.encode(), settings.token.encode()):
            raise ApiError(401, "unauthorized", "缺少或無效的存取權杖")

    from foi_rcode.review_auth import ReviewAuth
    review_auth = ReviewAuth(settings.token)
    # 個人複核憑證亦可唯讀取得原PDF／章節；共用舊權杖仍無寫入權限。
    def read_authorize(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        review_auth.identify(credentials)

    def classify_authorize(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        review_auth.identify(credentials)
        if not hmac.compare_digest(credentials.credentials.encode(), settings.token.encode()):
            raise ApiError(403, 'classification_write_forbidden', '個人複核憑證不授權重跑自動分類')

    auth = [Depends(authorize)]
    errors = {status: {"model": ErrorEnvelope} for status in (400, 401, 404, 409, 422, 503)}

    @app.get("/health", summary="確認服務存活，不檢查來源資料完整性")
    @app.get("/healthz", summary="確認服務存活")
    def health():
        return {"status": "ok"}

    @app.get("/api/v1/documents", response_model=DocumentPage, dependencies=auth,
             responses=errors, summary="分頁查詢已蒐集文件")
    def documents(filters: Annotated[DocumentFilters, Query()]):
        return catalog.list_documents(filters)

    @app.get("/api/v1/documents/{record_id}", response_model=DocumentView, dependencies=auth,
             responses=errors, summary="取得文件明細與官方PDF網址")
    def document(record_id: str, response: Response):
        item = catalog.get_document(record_id)
        response.headers["X-Catalog-Stale"] = str(catalog._stale).lower()
        return item

    @app.post("/api/v1/crawl-jobs", status_code=202, response_model=JobView, dependencies=auth,
              responses=errors, summary="建立背景補抓任務")
    def create_job(request: CrawlRequest, response: Response,
                   key: Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)] = None):
        if key is not None and (not key.strip() or any(ord(c) < 33 or ord(c) > 126 for c in key)):
            raise ApiError(422, "invalid_request", "冪等鍵須為不含空白的ASCII字元")
        job = app.state.jobs.submit(request, key)
        response.headers["Location"] = job.status_url
        return job

    @app.get("/api/v1/crawl-jobs/{job_id}", response_model=JobView, dependencies=auth,
             responses=errors, summary="查詢任務進度與驗證結果")
    def get_job(job_id: str):
        return app.state.jobs.store.get(job_id)

    app.include_router(annotation_router(settings.annotation_root, authorize, errors))
    from foi_rcode.result_query import ResultQueryService
    from foi_rcode.result_routes import router as result_router
    app.state.result_queries = ResultQueryService(settings.data_root)
    app.include_router(result_router(app.state.result_queries, read_authorize))
    from foi_rcode.review_store import ReviewStore
    from foi_rcode.review_routes import router as review_router
    app.state.review_store = ReviewStore(settings.data_root)
    app.include_router(review_router(settings.data_root, app.state.review_store, review_auth))
    from foi_rcode.routes import router
    app.include_router(router(settings.data_root, read_authorize, classify_authorize))
    from foi_details.routes import router as detail_router
    app.include_router(detail_router(settings.data_root, read_authorize, classify_authorize))
    from foi_details.management_routes import router as detail_management_router
    app.include_router(detail_management_router(settings.data_root, review_auth))
    return app
