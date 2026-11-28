"""六個唯讀管理端點；不啟動分類／爬蟲、不寫入原資料。"""
from typing import Annotated
from fastapi import APIRouter, Depends, Query, Response
from foi_api.models import ErrorEnvelope
from .result_models import ResultFilters,ResultPageFilters,ResultPage,ResultSummary,FilterOptions
from .result_query import envelope,summary,options
from .result_download import download


def router(service,authorize):
    errors={code:{'model':ErrorEnvelope} for code in (401,404,409,422,503)}
    r=APIRouter(prefix='/api/v1/rcode',dependencies=[Depends(authorize)],tags=['分類結果唯讀管理'],responses=errors)
    def page(filters,review=False):
        snapshot,rows,applied=service.select(filters,review=review)
        start=(filters.page-1)*filters.page_size
        return {**envelope(snapshot,rows,applied),'total':len(rows),'page':filters.page,'page_size':filters.page_size,
                'items':[row.item for row in rows[start:start+filters.page_size]]}
    @r.get('/results',response_model=ResultPage,summary='分頁查詢既有分類結果，不重新分類')
    def results(filters:Annotated[ResultPageFilters,Query()],response:Response):
        response.headers['Cache-Control']='no-store';return page(filters)
    @r.get('/summary',response_model=ResultSummary,summary='相同快照及篩選條件的文件版本統計')
    def result_summary(filters:Annotated[ResultFilters,Query()],response:Response):
        response.headers['Cache-Control']='no-store'
        return summary(*service.select(filters))
    @r.get('/filter-options',response_model=FilterOptions,summary='相同篩選條件下的選項及數量')
    def filter_options(filters:Annotated[ResultFilters,Query()],response:Response):
        response.headers['Cache-Control']='no-store'
        return options(*service.select(filters,source_required=True))
    @r.get('/review-queue',response_model=ResultPage,summary='唯讀待確認清單，不代表人工簽核')
    def review_queue(filters:Annotated[ResultPageFilters,Query()],response:Response):
        response.headers['Cache-Control']='no-store';return page(filters,review=True)
    csv_response={200:{'description':'24欄UTF-8 BOM CSV','content':{'text/csv':{'schema':{'type':'string','format':'binary'}}}}}
    @r.get('/exports/main.csv',response_class=Response,responses=csv_response,summary='下載相同快照及完整篩選集合的主表CSV')
    def main_csv(filters:Annotated[ResultFilters,Query()]):
        snapshot,rows,_=service.select(filters,source_required=True);return download(snapshot,rows,filters=filters)
    @r.get('/exports/review.csv',response_class=Response,responses=csv_response,summary='下載相同快照的待確認24欄CSV')
    def review_csv(filters:Annotated[ResultFilters,Query()]):
        snapshot,rows,_=service.select(filters,review=True,source_required=True);return download(snapshot,rows,review=True,filters=filters)
    return r
