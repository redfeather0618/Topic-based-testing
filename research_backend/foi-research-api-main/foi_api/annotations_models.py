"""標註API的查詢與回應模型。"""
from typing import Literal, Any
from pydantic import BaseModel, ConfigDict, Field
CODES = ("R03", "R04", "R05", "R07", "R08")

class AnnotationFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_version: str | None = Field(None, pattern=r"^[a-f0-9]{64}$")
    cohort: Literal["annotated", "reviewed", "all"] = "annotated"
    case_number_year: int | None = Field(None, ge=1, le=999)
    document_type: str | None = Field(None, max_length=100)
    dispute_category: str | None = Field(None, max_length=200)
    r_code: str | None = Field(None, max_length=10)

class CaseFilters(AnnotationFilters):
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)

class CategoryFilters(AnnotationFilters):
    group_by: Literal["dispute_category", "document_type"] = "dispute_category"

class Envelope(BaseModel):
    dataset_version: str
    source_captured_at: str
    imported_at: str
    filters: dict[str, Any]
    count_unit: Literal["case_id"] = "case_id"
    supported_r_codes: list[str]
    coverage: Literal["partial"] = "partial"
    eligible_count: int
    excluded_count: int
    excluded_count_scope: Literal["dataset"] = "dataset"

class CaseItem(BaseModel):
    case_id: str
    annotation_document_id: str
    source_document_id: None = None
    case_number_year: int
    original_case_no: str | None
    document_type: str | None
    dispute_category: str | None
    case_result: str | None
    supported_r_labels: dict[str, str | None]
    supported_positive_r_codes: list[str]
    annotation_status: str
    review_status: str

class DetailItem(BaseModel):
    status: Literal["valid", "missing", "invalid", "not_positive"]
    source_sheet: str | None = None
    source_row: int | None = None
    fields: dict[str, str | None] = Field(default_factory=dict)
    evidence: str | None = None
    annotation_status: str = "unknown"
    review_status: str = "unknown"
    quality_issues: list[str] = Field(default_factory=list)

class CaseDetail(CaseItem):
    case_content: str | None
    source_sheet: str
    source_row: int
    details: dict[str, DetailItem]

class CasesResponse(Envelope):
    items: list[CaseItem]
    total: int
    page: int
    page_size: int

class DetailResponse(Envelope):
    item: CaseDetail

class OverviewResponse(Envelope):
    unique_document_count: int
    supported_rule_positive_case_count: int
    annotation_status_counts: dict[str, int]
    review_status_counts: dict[str, int]
    case_result_counts: dict[str, int]

class CodeStats(BaseModel):
    r_code: str
    yes_count: int
    no_count: int
    unclear_count: int
    missing_count: int
    eligible_case_count: int
    known_label_count: int
    yes_share_all: float | None
    yes_share_known: float | None
    positive_detail_count: int
    evidence_present_count: int
    detail_reviewed_count: int
    review_status_unknown_count: int

class CodesResponse(Envelope):
    items: list[CodeStats]

class CategoryItem(BaseModel):
    category: str | None
    count: int
    share: float | None

class CategoriesResponse(Envelope):
    group_by: Literal["dispute_category", "document_type"]
    items: list[CategoryItem]

class DatasetResponse(Envelope):
    source_row_count: int
    valid_case_count: int
    cohort_counts: dict[str, int]
    quality_issue_counts: dict[str, int]
    available_filters: dict[str, list]
