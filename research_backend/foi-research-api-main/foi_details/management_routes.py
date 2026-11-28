"""細表管理API：原始工作不改，人工有效值另存。"""
from typing import Annotated
from fastapi import APIRouter,Depends,Header,Query,Request,Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer,HTTPAuthorizationCredentials
from foi_api.models import ErrorEnvelope
from .review_models import Filters,Create,Revision,Confirmation,Withdrawal,ITEM_PATTERN
from .review_store import DetailReviewStore
from .management_query import DetailQuery
from .management_csv import export
from .registry import fail

def router(root,auth):
    store=DetailReviewStore(root);service=DetailQuery(root,store);bearer=HTTPBearer(auto_error=False)
    def reader(c:Annotated[HTTPAuthorizationCredentials|None,Depends(bearer)]):return auth.identify(c)
    def writer(c:Annotated[HTTPAuthorizationCredentials|None,Depends(bearer)]):return auth.identify(c,write=True)
    r=APIRouter(prefix='/api/v1/details',tags=['細表管理與文件內容複核'],responses={s:{'model':ErrorEnvelope} for s in (401,403,404,409,412,413,422,428,503)})
    async def limited(request:Request):
        if len(await request.body())>1_000_000:fail(413,'detail_review_too_large','複核請求不可超過1MB')
    def mutate(action,body,actor,key,etag=None,rid=None):
        if not key or len(key)>128 or any(ord(c)<33 or ord(c)>126 for c in key):fail(422,'idempotency_key_required','需提供1至128個無空白ASCII字元的Idempotency-Key')
        value=store.mutate(action,body.model_dump(),actor,key,etag,rid)
        return JSONResponse(value,status_code=201,headers={'ETag':value['etag'],'Cache-Control':'no-store'})
    @r.get('/results',dependencies=[Depends(reader)],summary='同快照分頁查詢原始與有效細表')
    def results(filters:Annotated[Filters,Query()],response:Response):
        response.headers['Cache-Control']='no-store';return service.page(filters)
    @r.get('/summary',dependencies=[Depends(reader)],summary='相同快照與篩選的細表項目統計')
    def summary(filters:Annotated[Filters,Query()],response:Response):
        response.headers['Cache-Control']='no-store';return service.summary(filters)
    @r.get('/filter-options',dependencies=[Depends(reader)],summary='細表篩選選項')
    def options(filters:Annotated[Filters,Query()],response:Response):
        response.headers['Cache-Control']='no-store';return service.options(filters)
    @r.get('/reviews/queue',dependencies=[Depends(reader)],summary='未確認或修訂中的細表，不代表主表待確認數')
    def queue(filters:Annotated[Filters,Query()],response:Response):
        response.headers['Cache-Control']='no-store';return service.page(filters,queue=True)
    @r.get('/items/{detail_item_id}',dependencies=[Depends(reader)],summary='單筆細表、原文、修訂及來源連結')
    def item(detail_item_id:str,response:Response,snapshot_id:str|None=None):
        snap=service.snapshot(Filters(snapshot_id=snapshot_id));row=next((x for x in snap['rows'] if x['detail_item_id']==detail_item_id),None)
        if row is None:fail(404,'detail_item_not_found','找不到此細表項目')
        response.headers['Cache-Control']='no-store'
        return service.envelope(snap,Filters(snapshot_id=snapshot_id))|{'item':service.public(row),'model_attempts_url':'/api/v1/details/jobs/'+row['detail_job_id']}
    @r.get('/exports/{r_code}.csv',dependencies=[Depends(reader)],response_class=Response,responses={200:{'content':{'text/csv':{'schema':{'type':'string','format':'binary'}}}}},summary='同快照原始或有效細表CSV；不改Case檢核欄')
    def csv(r_code:str,filters:Annotated[Filters,Query()]):
        raw,manifest=export(service,filters,r_code)
        return Response(raw,media_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="{r_code}-{filters.view}-document-candidates.csv"','Cache-Control':'no-store','X-Snapshot-Id':manifest['snapshot_id'],'X-Result-Count':str(manifest['row_count']),'X-CSV-SHA256':manifest['csv_sha256'],'X-Detail-View':filters.view})
    @r.get('/exports/{r_code}.manifest.json',dependencies=[Depends(reader)],summary='CSV逐列來源、有效確認與PDF對照')
    def manifest(r_code:str,filters:Annotated[Filters,Query()],response:Response):
        response.headers['Cache-Control']='no-store';return export(service,filters,r_code)[1]
    @r.post('/reviews',status_code=201,dependencies=[Depends(limited)],summary='建立細表來源基準，不代表人工確認')
    def create(body:Create,actor=Depends(writer),key:Annotated[str|None,Header(alias='Idempotency-Key')]=None):return mutate('created',body,actor,key)
    @r.get('/reviews/{review_id}',dependencies=[Depends(reader)],summary='細表複核版本及ETag')
    def get(review_id:str,response:Response):
        value=store.get(review_id);response.headers['ETag']=value['etag'];response.headers['Cache-Control']='no-store';return value
    @r.get('/reviews/{review_id}/history',dependencies=[Depends(reader)],summary='不可變細表複核歷史')
    def history(review_id:str,response:Response,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100)):
        ledger=store.read_all();state=store.state(ledger,review_id);events=[e for e in ledger['events'] if e['review_id']==review_id];start=(page-1)*page_size
        response.headers['ETag']=state['etag'];response.headers['Cache-Control']='no-store'
        return {'review_store_id':ledger['store_id'],'total':len(events),'page':page,'page_size':page_size,'events':events[start:start+page_size],'baselines':[b for b in ledger['baselines'].values() if b['review_id']==review_id],'revisions':[v for v in ledger['revisions'].values() if v['review_id']==review_id]}
    @r.post('/reviews/{review_id}/revisions',status_code=201,dependencies=[Depends(limited)],summary='新增欄位修訂，原始草稿與舊確認不覆寫')
    def revision(review_id:str,body:Revision,actor=Depends(writer),key:Annotated[str|None,Header(alias='Idempotency-Key')]=None,etag:Annotated[str|None,Header(alias='If-Match')]=None):return mutate('revision_saved',body,actor,key,etag,review_id)
    @r.post('/reviews/{review_id}/confirmations',status_code=201,dependencies=[Depends(limited)],summary='明確確認文件細表內容，不是正式Case映射')
    def confirmation(review_id:str,body:Confirmation,actor=Depends(writer),key:Annotated[str|None,Header(alias='Idempotency-Key')]=None,etag:Annotated[str|None,Header(alias='If-Match')]=None):return mutate('confirmed',body,actor,key,etag,review_id)
    @r.post('/reviews/{review_id}/withdrawals',status_code=201,dependencies=[Depends(limited)],summary='撤銷目前確認，保留原稿與歷史')
    def withdrawal(review_id:str,body:Withdrawal,actor=Depends(writer),key:Annotated[str|None,Header(alias='Idempotency-Key')]=None,etag:Annotated[str|None,Header(alias='If-Match')]=None):return mutate('withdrawn',body,actor,key,etag,review_id)
    return r
