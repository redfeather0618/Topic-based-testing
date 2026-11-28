"""標註唯讀路由；與爬蟲共用認證及錯誤封裝。"""
from typing import Annotated
from fastapi import APIRouter, Depends, Query
from .annotations_models import (AnnotationFilters, CaseFilters, CategoryFilters, DatasetResponse,
    OverviewResponse, CodesResponse, CategoriesResponse, CasesResponse, DetailResponse)
from .annotations_service import AnnotationService
from .annotations_store import AnnotationStore

def annotation_router(root, authorize, errors):
    router = APIRouter(prefix="/api/v1/annotations", dependencies=[Depends(authorize)],
                       tags=["標註統計"], responses=errors)
    service = AnnotationService(AnnotationStore(root))

    @router.get("/datasets/current", response_model=DatasetResponse, summary="目前標註版本與匯入品質")
    def current():
        return service.current()

    @router.get("/stats/overview", response_model=OverviewResponse, summary="案件與標註狀態概況")
    def overview(filters: Annotated[AnnotationFilters, Query()]):
        return service.overview(filters)

    @router.get("/stats/r-codes", response_model=CodesResponse, summary="五碼多標籤統計")
    def r_codes(filters: Annotated[AnnotationFilters, Query()]):
        return service.r_codes(filters)

    @router.get("/stats/categories", response_model=CategoriesResponse, summary="爭議類型或文件類型分布")
    def categories(filters: Annotated[CategoryFilters, Query()]):
        return service.categories(filters, filters.group_by)

    @router.get("/cases", response_model=CasesResponse, summary="符合統計篩選的案件清單")
    def cases(filters: Annotated[CaseFilters, Query()]):
        return service.cases(filters)

    @router.get("/cases/{case_id}", response_model=DetailResponse, summary="案件五碼標註與來源證據")
    def case(case_id: str, filters: Annotated[AnnotationFilters, Query()]):
        return service.case(case_id, filters)

    return router
