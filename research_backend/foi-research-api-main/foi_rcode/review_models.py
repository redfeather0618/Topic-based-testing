"""人工複核輸入契約；身分、時間及最終代碼只由伺服器產生。"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator
from .result_models import Code, DOC_PATTERN, VERSION_PATTERN, ResultFilters, ResultListItem
from .csv_export import CODES

class Input(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)

class CreateReview(Input):
    base_result_sha256: str=Field(pattern=r'^[a-f0-9]{64}$')
    initial_note: str=Field('',max_length=4000)
    document_id: str=Field(pattern=DOC_PATTERN)
    classification_version: str=Field(pattern=VERSION_PATTERN)

class Evidence(Input):
    document_id: str=Field(pattern=DOC_PATTERN)
    pdf_sha256: str=Field(pattern=r'^[a-f0-9]{64}$')
    section_version: str=Field(pattern=VERSION_PATTERN)
    section_sha256: str=Field(pattern=r'^[a-f0-9]{64}$')
    page: StrictInt=Field(ge=1)
    start: StrictInt=Field(ge=0)
    end: StrictInt=Field(gt=0)
    # 原文不可strip；空白也是來源bytes的一部分。
    quote: str=Field(min_length=1,max_length=4000)
    r_codes: list[Code]=Field(min_length=1,max_length=9)
    context_role: Literal['current_basis','conditional_current_basis','prior_case_reference','statute_template']
    condition_note: str=Field('',max_length=2000)
    scope_note: str=Field('',max_length=2000)
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=False)

class Revision(Input):
    base_result_sha256: str=Field(pattern=r'^[a-f0-9]{64}$')
    proposed_r_code_decisions: dict[Code,Literal['YES','NO','UNCLEAR']]
    change_reasons: dict[Code,str]=Field(default_factory=dict)
    evidence: list[Evidence]=Field(default_factory=list,max_length=30)
    scope_notes: str=Field('',max_length=4000)
    review_note: str=Field('',max_length=4000)
    unresolved_reasons: list[str]=Field(default_factory=list,max_length=30)
    full_reasons_reviewed: StrictBool=False
    rebase: StrictBool=False

    @model_validator(mode='after')
    def complete(self):
        if set(self.proposed_r_code_decisions)!=set(CODES):raise ValueError('九碼必須完整')
        if any(not v.strip() or len(v)>2000 for v in self.change_reasons.values()):raise ValueError('修改理由長度不合法')
        if any(not v.strip() or len(v)>2000 for v in self.unresolved_reasons):raise ValueError('疑義理由長度不合法')
        return self

class Confirmation(Input):
    base_result_sha256: str=Field(pattern=r'^[a-f0-9]{64}$')
    full_reasons_reviewed: StrictBool
    revision_id: str=Field(pattern=r'^[a-f0-9-]{36}$')
    reason: str=Field(min_length=1,max_length=2000)

class Withdrawal(Input):
    confirmation_event_id: str=Field(pattern=r'^[a-f0-9-]{36}$')
    reason: str=Field(min_length=1,max_length=2000)

class ReviewedFilters(ResultFilters):
    reviewer_id: str|None=Field(None,min_length=1,max_length=80)
    result_source: Literal['human','automatic']|None=None
    machine_status: Literal['classified','needs_review']|None=None
    work_status: Literal['not_started','draft','unresolved']|None=None
    confirmation_status: Literal['none','active','withdrawn']|None=None
    baseline_status: Literal['current','stale','source_unavailable']|None=None

class ReviewedPageFilters(ReviewedFilters):
    page: int=Field(1,ge=1)
    page_size: int=Field(20,ge=1,le=100)

class ReviewedItem(ResultListItem):
    automatic_result: dict
    effective_result: dict
    review: dict
    active_baseline_status: str='current'
    review_id: str|None=None
    result_source: Literal['human','automatic']='automatic'
    machine_status: str
    work_status: str='not_started'
    confirmation_status: str='none'
    baseline_status: str='current'
    latest_revision_id: str|None=None
    active_revision_id: str|None=None
    confirmation_revision_id: str|None=None
    active_confirmation_event_id: str|None=None
    reviewer_id: str|None=None
    human_pending: bool=False
    revision_in_progress: bool=False
    effective_usage_status: str='automatic_unreviewed'
from .result_models import ResultEnvelope, ResultSummary

class ReviewView(BaseModel):
    """文件R Code複核，並非正式Case檢核。"""
    review_id: str
    review_store_id: str
    document_id: str
    classification_version: str
    review_scope: str
    owner_id: str
    actor_id: str
    etag: str
    aggregate_sequence: int
    latest_revision_id: str|None
    active_revision_id: str|None
    confirmation_revision_id: str|None
    active_confirmation_event_id: str|None
    confirmation_status: Literal['none','active','withdrawn']
    work_status: Literal['not_started','draft','unresolved']
    baseline_status: Literal['current','stale','source_unavailable']
    active_baseline_status: Literal['current','stale','source_unavailable']
    baseline: dict
    latest_revision: dict|None
    active_revision: dict|None
    confirmation_revision: dict|None
    active_confirmation: dict|None

class ReviewHistory(BaseModel):
    review_store_id: str
    total: int
    page: int
    page_size: int
    events: list[dict]
    baselines: list[dict]
    revisions: list[dict]

class ReviewedPage(ResultEnvelope):
    total: int
    page: int
    page_size: int
    items: list[ReviewedItem]

class ReviewedSummary(ResultSummary):
    human_confirmed_count: int
    human_pending_count: int
    active_confirmed_count: int
    unresolved_count: int
    stale_count: int
    revision_in_progress_count: int
    automatic_count: int
    machine_needs_review_count: int
