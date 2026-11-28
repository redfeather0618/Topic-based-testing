"""公開資料模型與統一錯誤；不回傳本機路徑或憑證。"""
from datetime import date, datetime, timezone, timedelta
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator
import re


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.details = details or {}


class DocumentFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    roc_year: int | None = Field(None, ge=1)
    document_type: Literal["decision", "inadmissible"] | None = None
    case_number: str | None = Field(None, max_length=200)
    dispute_category: str | None = Field(None, max_length=200)
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)


class DocumentView(BaseModel):
    id: str
    case_number: str
    roc_year: int
    document_type: Literal["decision", "inadmissible"]
    document_type_label: str
    decision_date: date | None
    decision_date_raw: str
    dispute_category: str
    source_pdf_url: str
    crawled_at: str | None
    pdf_download_status: str | None
    collection_complete: bool


class DocumentPage(BaseModel):
    items: list[DocumentView]
    total: int
    page: int
    page_size: int
    catalog_updated_at: str
    catalog_stale: bool = False
    warnings: list[str] = Field(default_factory=list)


class CrawlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    roc_year: int = Field(..., ge=100, strict=True, description="民國年度")
    document_types: Literal["all", "decision", "inadmissible"] = "all"
    start_date: date | None = None
    end_date: date | None = None

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def iso_date_only(cls, value):
        if value is None or type(value) is date:
            return value
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("日期須為YYYY-MM-DD字串")
        return value

    @model_validator(mode="after")
    def validate_range(self):
        current = datetime.now(timezone(timedelta(hours=8))).year - 1911
        if self.roc_year > current:
            raise ValueError("年度不能晚於台北時區當年")
        if (self.start_date is None) != (self.end_date is None):
            raise ValueError("起訖日期須同時提供")
        if self.start_date is None:
            self.start_date = date(self.roc_year + 1911, 1, 1)
            self.end_date = date(self.roc_year + 1911, 12, 31)
        if self.start_date.year != self.roc_year + 1911 or self.end_date.year != self.roc_year + 1911:
            raise ValueError("起訖日期必須在指定民國年度內")
        if self.start_date > self.end_date:
            raise ValueError("起日不能晚於迄日")
        return self


class Progress(BaseModel):
    stage: Literal["preflight", "querying", "downloading", "validating", "classifying", "finished"] = "preflight"
    query_batches_completed: int = 0
    records_discovered: int = 0
    downloads_processed: int = 0
    downloads_total: int | None = None
    download_failures: int = 0


class ValidationSummary(BaseModel):
    complete: bool
    scope_status: str
    unique_record_count: int
    metadata_error_count: int
    pdf_error_count: int


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class JobView(BaseModel):
    job_id: str
    status: Literal["queued", "running", "succeeded", "partial", "failed", "interrupted"]
    status_url: str
    created_at: str
    started_at: str | None = None
    updated_at: str
    finished_at: str | None = None
    request: CrawlRequest
    progress: Progress = Field(default_factory=Progress)
    classification: dict | None = None
    validation: ValidationSummary | None = None
    error: ErrorBody | None = None
