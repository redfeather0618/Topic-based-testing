"""細表工作、結果及各碼CSV；不提供人工代簽接口。"""
import csv,hashlib,io,re
from pathlib import Path
from typing import Annotated
from fastapi import APIRouter,Depends,Response,Query
from pydantic import BaseModel,ConfigDict,Field
from foi_api.models import ApiError,ErrorEnvelope
from foi_rcode.integration import load_result
from foi_rcode.result_models import DOC_PATTERN,VERSION_PATTERN
from .contract import FIELDS
from .store import DetailStore
from .models import JobView

class Start(BaseModel):
    model_config=ConfigDict(extra='forbid')
    retry_of:str|None=Field(None,pattern=r'^[a-f0-9-]{36}$')
    document_id:str=Field(pattern=DOC_PATTERN)
    classification_version:str|None=Field(None,pattern=VERSION_PATTERN)


def view_with_case_aliases(root, job):
    """沿用主表首頁案號，僅展開已封存的文件層草稿。"""
    outcome=job['result']
    if outcome is None or not any(
        item['result_source']=='automatic_draft' and item['case_id'] is None
        for item in outcome['items']
    ):
        return job
    source=job['source']
    doc=job['document_id']
    version=source.get('classification_version')
    if (not isinstance(version,str) or not re.fullmatch(VERSION_PATTERN,version)
        or not re.fullmatch(DOC_PATTERN,doc)
        or version!=outcome['classification_version'] or doc!=outcome['document_id']
        or doc[4:]!=outcome['pdf_sha256']):
        return job
    try:
        # 核對排程時的分類 bytes，再由共用 loader 確認識別碼及首頁案號。
        path=Path(root)/'api/rcode'/version/(doc+'.json')
        if not path.resolve().is_relative_to(Path(root).resolve()):
            return job
        raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=source.get('classification_sha256'):
            return job
        classification=load_result(root,doc,version,raw=raw)
    except (OSError,ValueError,TypeError):
        return job
    aliases=classification['case_aliases']
    if not aliases or classification['status']=='out_of_scope':
        return job
    items=[]
    for item in outcome['items']:
        if item['result_source']=='automatic_draft' and item['case_id'] is None:
            items.extend(
                {**item,'case_id':alias['case_id'],'case_id_source':'shared_pdf_header'}
                for alias in aliases
            )
        else:
            items.append(item)
    return {**job,'result':{**outcome,'items':items}}


def router(root,read_auth,write_auth):
    r=APIRouter(prefix='/api/v1/details',tags=['九碼細表草稿'],responses={s:{'model':ErrorEnvelope} for s in (401,403,404,409,422,503)})
    store=DetailStore(root)
    @r.post('/jobs',status_code=202,response_model=JobView,dependencies=[Depends(write_auth)],summary='將已分類文件排入細表流程，不重跑主表分類')
    def start(body:Start,response:Response):
        try:result=load_result(root,body.document_id,body.classification_version)
        except FileNotFoundError:raise ApiError(404,'classification_not_found','尚無指定原分類結果') from None
        except ValueError:raise ApiError(422,'classification_invalid','原分類不可驗證') from None
        from .worker import enqueue
        job=enqueue(root,result,retry_of=body.retry_of)
        if job is None:raise ApiError(422,'detail_not_applicable','只處理不受理R01至R09細表')
        response.headers['Location']='/api/v1/details/jobs/'+job['job_id'];response.headers['Cache-Control']='no-store';return view_with_case_aliases(root,job)
    @r.get('/jobs/{job_id}',response_model=JobView,dependencies=[Depends(read_auth)],summary='細表進度、候選欄位、引用及原始模型嘗試')
    def job(job_id:str,response:Response):response.headers['Cache-Control']='no-store';return view_with_case_aliases(root,store.get(job_id))
    @r.get('/documents/{document_id}',response_model=JobView,dependencies=[Depends(read_auth)],summary='依PDF版本讀取最新細表工作，不以案號合併')
    def document(document_id:Annotated[str,Field(pattern=DOC_PATTERN)],response:Response,version:Annotated[str|None,Query(pattern=VERSION_PATTERN)]=None):
        response.headers['Cache-Control']='no-store';return view_with_case_aliases(root,store.latest(document_id,version))
    @r.get('/jobs/{job_id}/exports/{r_code}.csv',dependencies=[Depends(read_auth)],response_class=Response,responses={200:{'description':'UTF-8 BOM，欄位對應各碼細表','content':{'text/csv':{'schema':{'type':'string','format':'binary'}}}}},summary='下載指定工作版本的各碼細表CSV，人工欄位不代簽')
    def download(job_id:str,r_code:str):
        if r_code not in FIELDS:raise ApiError(422,'unsupported_detail_code','支援R01至R09細表')
        job=view_with_case_aliases(root,store.get(job_id));outcome=job['result']
        if outcome is None:raise ApiError(409,'detail_not_ready','細表尚未產生，請先查工作狀態')
        fields=['案件編號',*FIELDS[r_code],'關鍵依據原文']
        if r_code!='R08':fields+=['標註狀態','標註者','檢核狀態','檢核者']
        stream=io.StringIO(newline='');w=csv.writer(stream);w.writerow(fields)
        def safe(v):
            s='' if v is None else str(v)
            return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s
        for item in outcome['items']:
            if item['r_code']!=r_code:continue
            human=item['result_source']=='human_existing'
            row={'案件編號':item['case_id'],**item['fields'],'關鍵依據原文':item.get('existing_evidence_text') if human else '\n'.join(e['quote'] for e in item['evidence']),'標註狀態':item.get('existing_annotation_status','未完成') if human else '未完成','檢核狀態':item.get('existing_review_status','未完成') if human else '未完成','標註者':item.get('existing_annotator','') if human else '','檢核者':item.get('existing_reviewer','') if human else ''}
            w.writerow([safe(row.get(k)) for k in fields])
        return Response(stream.getvalue().encode('utf-8-sig'),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="{r_code}-{job_id}.csv"','Cache-Control':'no-store','X-Detail-Job-Id':job_id,'X-Document-Id':job['document_id']})
    return r
