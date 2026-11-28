"""細表API回應契約；所有生成結果均為草稿，不代表人工檢核。"""
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field

class DetailItem(BaseModel):
    model_config=ConfigDict(extra='allow')
    r_code:Literal['R01','R02','R03','R04','R05','R06','R07','R08','R09']
    case_id:str|None
    case_link_status:str
    formal_case_mapping:Literal[False]
    result_source:Literal['human_existing','automatic_draft']
    status:Literal['preserved','needs_review']
    fields:dict[str,str|int|None]
    evidence:list[dict]
    human_review_status:Literal['not_performed']
    qc_flags:list[str]
    attempts:list[dict]
    date_contract_version:str|None=None
    date_events:list[dict]=Field(default_factory=list)
    date_selection:dict=Field(default_factory=dict)
    tasks:list[dict]=Field(default_factory=list)
    task_workflow_version:str|None=None

class Outcome(BaseModel):
    workflow_version:str
    document_id:str
    pdf_sha256:str
    classification_version:str
    rule_source_version:str|None
    rule_source_conflicts:dict
    status:Literal['needs_review','reference_only','preserved','not_applicable']
    formal_case_mapping:Literal[False]
    human_review_status:Literal['not_performed']
    items:list[DetailItem]
    source:dict=Field(default_factory=dict)

class JobView(BaseModel):
    job_id:str
    document_id:str
    status:Literal['queued','running','needs_review','reference_only','preserved','not_applicable','failed']
    created_at:float
    started_at:float|None
    finished_at:float|None
    error:str|None
    source:dict
    result:Outcome|None
