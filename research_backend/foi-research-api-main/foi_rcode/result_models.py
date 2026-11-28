"""唯讀結果管理契約；不推論缺少欄位、不代表人工檢核完成。"""
import re
from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator

Code = Literal['R01','R02','R03','R04','R05','R06','R07','R08','R09']
Quality = Literal['known','missing','conflicting','unavailable']
VERSION_PATTERN=r'^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$'
DOC_PATTERN=r'^doc-[a-f0-9]{64}$'


def normalize_case(value):
    text=''.join(value.split())
    match=re.fullmatch(r'([0-9]{1,3})-([0-9]+)',text) or re.fullmatch(r'([0-9]{1,3})年評字第([0-9]+)號',text)
    if not match or not 1<=int(match[1])<=999:raise ValueError('案號須為明確年度及字號')
    return f'{int(match[1])}-{int(match[2])}'


class ResultFilters(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version: str|None=Field(None,pattern=VERSION_PATTERN)
    snapshot_id: str|None=Field(None,pattern=r'^rs-[a-f0-9]{64}$')
    document_id: str|None=Field(None,pattern=DOC_PATTERN)
    case_number: str|None=Field(None,max_length=200)
    case_year: int|None=Field(None,ge=1,le=999)
    date_from: date|None=None
    date_to: date|None=None
    dispute_category: str|None=Field(None,min_length=1,max_length=200)
    status: Literal['classified','needs_review']|None=None
    r_code: list[Code]=Field(default_factory=list,max_length=9)
    uncertain_code: list[Code]=Field(default_factory=list,max_length=9)
    code_match: Literal['any','all']='any'
    review_reason: str|None=Field(None,min_length=1,max_length=80)
    sort_by: Literal['document_id','decision_date']='document_id'
    sort_order: Literal['asc','desc']='asc'

    @field_validator('case_number')
    @classmethod
    def case_format(cls,value):return normalize_case(value) if value is not None else None

    @field_validator('r_code','uncertain_code',mode='before')
    @classmethod
    def unique_codes(cls,value):
        if isinstance(value,str):value=[value]
        return list(dict.fromkeys(value)) if isinstance(value,list) else value

    @field_validator('date_from','date_to',mode='before')
    @classmethod
    def iso_dates(cls,value):
        if value is not None and type(value) is not date and (not isinstance(value,str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',value)):
            raise ValueError('日期須為YYYY-MM-DD')
        return value

    @model_validator(mode='after')
    def range_order(self):
        if self.date_from and self.date_to and self.date_from>self.date_to:raise ValueError('起日不能晚於迄日')
        return self


class ResultPageFilters(ResultFilters):
    page: int=Field(1,ge=1)
    page_size: int=Field(20,ge=1,le=100)


class StoredResult(BaseModel):
    """驗證保存結果，不把衍生列表寫回來源。"""
    model_config=ConfigDict(extra='allow')
    version: str=Field(pattern=VERSION_PATTERN)
    document_id: str=Field(pattern=DOC_PATTERN)
    pdf_sha256: str=Field(pattern=r'^[a-f0-9]{64}$')
    status: Literal['classified','needs_review','out_of_scope']
    r_codes: list[Code]
    uncertain_codes: list[Code]
    review_reasons: list[str]
    case_numbers: list[str]
    human_review_status: str|None=None
    effective_case_mapping: StrictBool|None=None
    page_count: StrictInt|None=Field(None,ge=1)

    @model_validator(mode='after')
    def consistency(self):
        if self.document_id!='doc-'+self.pdf_sha256:raise ValueError('文件hash不符')
        if set(self.r_codes)&set(self.uncertain_codes):raise ValueError('確認碼與疑義碼重疊')
        if len(self.r_codes)!=len(set(self.r_codes)) or len(self.uncertain_codes)!=len(set(self.uncertain_codes)):raise ValueError('碼值重複')
        if self.status=='classified' and not self.r_codes:raise ValueError('已分類結果缺少確認碼')
        if any(normalize_case(n)!=n for n in self.case_numbers):raise ValueError('保存案號格式錯誤')
        return self


class DataWarning(BaseModel):
    code: str
    message: str
    affected_count: int=1


class SourceRecord(BaseModel):
    record_id: str|None=None
    official_case_no: str|None=None
    decision_date: str|None=None
    decision_date_raw: str|None=None
    dispute_category: str|None=None
    source_pdf_url: str|None=None


class CaseAlias(BaseModel):
    case_number: str
    case_id: str


class ResultListItem(BaseModel):
    document_id: str
    pdf_sha256: str
    classification_version: str
    status: Literal['classified','needs_review']
    case_numbers: list[str]
    analysis_case_number: str|None
    case_aliases: list[CaseAlias] = Field(default_factory=list)
    case_years: list[int]
    original_case_no: str|None
    document_type: Literal['inadmissible']|None
    r_codes: list[Code]
    uncertain_codes: list[Code]
    r_code_decisions: dict[str,Literal['YES','NO','UNCLEAR']]
    review_reasons: list[str]
    human_review_status: str|None
    effective_case_mapping: bool|None
    page_count: int|None
    decision_date: str|None
    decision_date_status: Quality
    dispute_category: str|None
    dispute_category_status: Quality
    source_match_status: Literal['matched_by_sha256','unmatched','source_unavailable']
    source_records: list[SourceRecord]
    pdf_location_status: Literal['indexed','missing_index','unavailable_index']
    result_url: str
    sections_url: str
    pdf_info_url: str
    pdf_url: str
    data_warnings: list[DataWarning]


class DatasetTotals(BaseModel):
    stored_results: int
    eligible_results: int
    excluded_out_of_scope: int


class ResultEnvelope(BaseModel):
    snapshot_id: str
    classification_version: str
    snapshot_created_at: str
    snapshot_expires_at: str
    count_unit: Literal['pdf_version']='pdf_version'
    applied_filters: dict
    warnings: list[DataWarning]
    dataset_totals: DatasetTotals


class ResultPage(ResultEnvelope):
    total: int
    page: int
    page_size: int
    items: list[ResultListItem]


class CodeCount(BaseModel):
    r_code: Code
    confirmed_documents: int
    explicit_uncertain_documents: int


class OptionCount(BaseModel):
    value: str|int
    count: int


class ResultSummary(ResultEnvelope):
    total_documents: int
    classified: int
    needs_review: int
    single_code_documents: int
    multi_code_documents: int
    no_confirmed_code_documents: int
    explicit_uncertain_documents: int
    by_r_code: list[CodeCount]
    by_case_year: list[OptionCount]
    by_review_reason: list[OptionCount]
    quality_counts: dict[str,int]


class FilterOptions(ResultEnvelope):
    total_documents: int
    available_versions: list[str]
    case_years: list[OptionCount]
    dispute_categories: list[OptionCount]
    statuses: list[OptionCount]
    r_codes: list[CodeCount]
    review_reasons: list[OptionCount]
