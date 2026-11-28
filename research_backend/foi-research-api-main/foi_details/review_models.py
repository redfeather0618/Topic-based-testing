"""細表管理與人工複核契約，不接受客戶端代填人員、時間或Case映射。"""
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictInt,field_validator
from foi_rcode.result_models import DOC_PATTERN,normalize_case
Code=Literal['R01','R02','R03','R04','R05','R06','R07','R08','R09']
ITEM_PATTERN=r'^di-[a-f0-9]{64}$'
SHA_PATTERN=r'^[a-f0-9]{64}$'
class Input(BaseModel):model_config=ConfigDict(extra='forbid')
class Filters(Input):
    snapshot_id:str|None=Field(None,pattern=r'^ds-[a-f0-9]{64}$')
    document_id:str|None=Field(None,pattern=DOC_PATTERN)
    detail_job_id:str|None=Field(None,max_length=36)
    case_number:str|None=Field(None,max_length=100)
    case_year:int|None=Field(None,ge=1,le=999)
    r_code:Code|None=None
    workflow_version:str|None=Field(None,max_length=80)
    classification_version:str|None=Field(None,max_length=80)
    rule_source_version:str|None=Field(None,max_length=80)
    result_source:Literal['automatic_draft','human_existing','human_revision']|None=None
    work_status:Literal['not_started','draft','unresolved']|None=None
    confirmation_status:Literal['none','active','withdrawn']|None=None
    baseline_status:Literal['current','stale','source_unavailable']|None=None
    reviewer_id:str|None=Field(None,max_length=80)
    review_reason:str|None=Field(None,max_length=200)
    view:Literal['original','effective']='effective'
    page:int=Field(1,ge=1)
    page_size:int=Field(20,ge=1,le=100)
    sort_order:Literal['asc','desc']='asc'
    @field_validator('case_number')
    @classmethod
    def normalize(cls,v):return normalize_case(v) if v is not None else None
class Create(Input):
    detail_item_id:str=Field(pattern=ITEM_PATTERN)
    base_detail_result_sha256:str=Field(pattern=SHA_PATTERN)
    initial_note:str=Field('',max_length=4000)
class Evidence(Input):
    document_id:str=Field(pattern=DOC_PATTERN)
    pdf_sha256:str=Field(pattern=SHA_PATTERN)
    section_sha256:str=Field(pattern=SHA_PATTERN)
    page:StrictInt=Field(ge=1)
    start:StrictInt=Field(ge=0)
    end:StrictInt=Field(gt=0)
    quote:str=Field(min_length=1,max_length=10000)
    field_names:list[str]=Field(min_length=1,max_length=6)
    context_role:Literal['current_basis','conditional_current_basis','prior_case_reference','statute_template']='current_basis'
class Revision(Input):
    base_detail_result_sha256:str=Field(pattern=SHA_PATTERN)
    proposed_fields:dict[str,str|None]
    evidence:list[Evidence]=Field(default_factory=list,max_length=30)
    null_reasons:dict[str,Literal['legal_absence','pending_policy','source_unavailable','scope_unclear']]=Field(default_factory=dict)
    change_reasons:dict[str,str]=Field(default_factory=dict)
    unresolved_reasons:list[str]=Field(default_factory=list,max_length=30)
    scope_notes:str=Field('',max_length=4000)
    review_note:str=Field('',max_length=4000)
    full_reasons_reviewed:StrictBool=False
class Confirmation(Input):
    base_detail_result_sha256:str=Field(pattern=SHA_PATTERN)
    revision_id:str=Field(pattern=r'^[a-f0-9-]{36}$')
    full_reasons_reviewed:StrictBool
    reason:str=Field(min_length=1,max_length=2000)
class Withdrawal(Input):
    confirmation_event_id:str=Field(pattern=r'^[a-f0-9-]{36}$')
    reason:str=Field(min_length=1,max_length=2000)
