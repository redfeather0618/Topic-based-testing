"""人工複核寫入及有效結果查詢；不改原自動結果與Sheet。"""
from typing import Annotated
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from foi_api.models import ApiError, ErrorEnvelope
from .review_models import CreateReview, Revision, Confirmation, Withdrawal, ReviewedFilters, ReviewedPageFilters, ReviewView, ReviewHistory, ReviewedPage, ReviewedSummary
from .review_query import ReviewedQueryService
from .result_query import envelope, summary
from .result_download import download


def router(root,store,auth):
    bearer=HTTPBearer(auto_error=False)
    def reader(credentials:Annotated[HTTPAuthorizationCredentials|None,Depends(bearer)]):return auth.identify(credentials)
    def writer(credentials:Annotated[HTTPAuthorizationCredentials|None,Depends(bearer)]):return auth.identify(credentials,write=True)
    r=APIRouter(prefix='/api/v1/rcode',tags=['人工複核與有效分類'],responses={s:{'model':ErrorEnvelope} for s in (401,403,404,409,412,413,422,428,503)})
    service=ReviewedQueryService(root,store)
    async def limited(request:Request):
        if len(await request.body())>1_000_000:raise ApiError(413,'review_body_too_large','複核請求不得超過1MB')
    def mutate(action,body,actor,key,etag=None,review_id=None):
        if not key or len(key)>128 or any(ord(c)<33 or ord(c)>126 for c in key):raise ApiError(422,'idempotency_key_required','需提供1至128個不含空白ASCII字元的Idempotency-Key')
        value=store.mutate(action,body.model_dump(),actor,key,etag,review_id)
        return value
    def response(value):
        from fastapi.responses import JSONResponse
        return JSONResponse(value,status_code=201,headers={'ETag':value['etag'],'Cache-Control':'no-store'})
    def listing(filters,queue=False):
        snap,rows,applied=service.select(filters,review=queue)
        start=(filters.page-1)*filters.page_size
        return {**envelope(snap,rows,applied),'total':len(rows),'page':filters.page,'page_size':filters.page_size,'items':[r.item.model_dump(mode='json') for r in rows[start:start+filters.page_size]]}
    @r.get('/reviews/queue',response_model=ReviewedPage,dependencies=[Depends(reader)],summary='人工待辦清單；與原機器待確認數分開')
    def queue(filters:Annotated[ReviewedPageFilters,Query()],response:Response):
        response.headers['Cache-Control']='no-store';return listing(filters,True)
    @r.post('/reviews',status_code=201,response_model=ReviewView,dependencies=[Depends(limited)],summary='建立原始自動分類複核基準，不批准')
    def create(body:CreateReview,actor=Depends(writer),key:Annotated[str|None,Header(alias='Idempotency-Key')]=None):
        return response(mutate('created',body,actor,key))
    @r.get('/reviews/{review_id}',response_model=ReviewView,dependencies=[Depends(reader)],summary='讀取複核、來源基準與工作／有效版本')
    def get(review_id:str,response:Response):
        v=store.get(review_id);response.headers['ETag']=v['etag'];response.headers['Cache-Control']='no-store';return v
    @r.get('/reviews/{review_id}/history',response_model=ReviewHistory,dependencies=[Depends(reader)],summary='不可變複核歷史及原始基準')
    def history(review_id:str,response:Response,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100)):
        ledger=store.read_all();state=store.state(ledger,review_id);response.headers['ETag']=state['etag'];response.headers['Cache-Control']='no-store'
        events=[e for e in ledger['events'] if e['review_id']==review_id]
        return {'review_store_id':ledger['store_id'],'total':len(events),'page':page,'page_size':page_size,'events':events[(page-1)*page_size:page*page_size],'baselines':[b for b in ledger['baselines'].values() if b['review_id']==review_id],'revisions':[v for v in ledger['revisions'].values() if v['review_id']==review_id]}
    @r.post('/reviews/{review_id}/revisions',status_code=201,response_model=ReviewView,dependencies=[Depends(limited)],summary='新增修正草稿版本，不覆寫既有版本')
    def revision(review_id:str,body:Revision,actor=Depends(writer),key:Annotated[str|None,Header(alias='Idempotency-Key')]=None,etag:Annotated[str|None,Header(alias='If-Match')]=None):
        return response(mutate('revision_saved',body,actor,key,etag,review_id))
    @r.post('/reviews/{review_id}/confirmations',status_code=201,response_model=ReviewView,dependencies=[Depends(limited)],summary='授權人員明確確認最新工作版本')
    def confirmation(review_id:str,body:Confirmation,actor=Depends(writer),key:Annotated[str|None,Header(alias='Idempotency-Key')]=None,etag:Annotated[str|None,Header(alias='If-Match')]=None):
        return response(mutate('confirmed',body,actor,key,etag,review_id))
    @r.post('/reviews/{review_id}/withdrawals',status_code=201,response_model=ReviewView,dependencies=[Depends(limited)],summary='撤銷目前確認並保留所有歷史')
    def withdrawal(review_id:str,body:Withdrawal,actor=Depends(writer),key:Annotated[str|None,Header(alias='Idempotency-Key')]=None,etag:Annotated[str|None,Header(alias='If-Match')]=None):
        return response(mutate('withdrawn',body,actor,key,etag,review_id))
    @r.get('/reviewed-results',response_model=ReviewedPage,dependencies=[Depends(reader)],summary='有效人工結果與原始自動結果的獨立快照')
    def results(filters:Annotated[ReviewedPageFilters,Query()],response:Response):
        response.headers['Cache-Control']='no-store';return listing(filters)
    @r.get('/reviewed-results/summary',response_model=ReviewedSummary,dependencies=[Depends(reader)],summary='相同有效快照與篩選的統計')
    def stats(filters:Annotated[ReviewedFilters,Query()],response:Response):
        response.headers['Cache-Control']='no-store';snap,rows,applied=service.select(filters)
        return {**summary(snap,rows,applied),'human_confirmed_count':sum(r.item.result_source=='human' for r in rows),'human_pending_count':sum(r.item.human_pending for r in rows),'active_confirmed_count':sum(r.item.result_source=='human' for r in rows),'unresolved_count':sum(r.item.work_status=='unresolved' for r in rows),'stale_count':sum(r.item.baseline_status=='stale' or r.item.active_baseline_status=='stale' for r in rows),'revision_in_progress_count':sum(r.item.result_source=='human' and r.item.latest_revision_id!=r.item.active_revision_id for r in rows),'automatic_count':sum(r.item.result_source=='automatic' for r in rows),'machine_needs_review_count':sum(r.item.machine_status=='needs_review' for r in rows)}
    @r.get('/reviewed-results/exports/main.csv',dependencies=[Depends(reader)],response_class=Response,responses={200:{'description':'24欄UTF-8 BOM CSV','content':{'text/csv':{'schema':{'type':'string','format':'binary'}}}}},summary='下載相同有效快照的24欄CSV，不覆寫原CSV')
    def csv(filters:Annotated[ReviewedFilters,Query()]):
        snap,rows,_=service.select(filters,source_required=True);return download(snap,rows,filters=filters)
    return r
