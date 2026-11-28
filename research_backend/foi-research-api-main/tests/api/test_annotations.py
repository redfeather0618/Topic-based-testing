"""標註匯入與統計契約；全部使用合成資料。"""
import copy
import hashlib
import json
from pathlib import Path
import pytest
from foi_api.annotations_import import import_snapshot
from foi_api.annotations_store import AnnotationStore
from foi_api.annotations_service import AnnotationService
from foi_api.annotations_models import AnnotationFilters
from foi_api.models import ApiError

CODES = ("R03", "R04", "R05", "R07", "R08")
HEADERS = ["document_id", "case_id", "case_count", "case_result", "document_type", "dispute_category",
           "original_case_no", "final_r_codes", "標註狀態", "檢核狀態", *CODES]
TITLES = {"R03":"未先向金融服務業申訴","R04":"申訴處理未逾30日","R05":"申請已逾法定期限",
          "R07":"曾申請評議而不成立","R08":"已有確定或成立程序"}
DETAIL_FIELDS = {"R03":["先行申訴缺失類型"],"R04":["申訴日期","評議日期","相隔日數"],
 "R05":["60日期限起算類型","金融服務業收受申訴日期","相對人回覆日期","申請人收受處理結果日期","評議中心收文日期","可確認相隔日數"],
 "R07":["前案終結情形","同一事件判斷基礎","本案新增／差異事項"],
 "R08":["既有程序類型","既有程序處理內容"]}

def sample():
    rows = [
      ["115-1","115-1-C1","2","不受理","不受理決定書","醫療","115年1號","R03;R08","已完成","已完成","YES","NO","UNCLEAR","","YES"],
      ["115-1","115-1-C2","2","不受理","不受理決定書","醫療","115年1號","R01","已完成","未完成","NO","NO","","NO","NO"],
      ["114-2","114-2-C1","1","受理","評議決定書","其他","114年2號","","未完成","","","NO","NO","NO","NO"],
    ]
    sheets = [{"title":"01_Case_Screening","values":[list(HEADERS),*rows]}]
    for code in CODES:
        fields = ["案件編號",*DETAIL_FIELDS[code],"關鍵依據原文"]
        if code != "R08": fields += ["標註狀態","檢核狀態"]
        fields += ["標註者"]
        vals = []
        if code == "R03": vals = [["115-1-C1","無本案先行申訴紀錄","合成證據","已完成","已完成","不應公開姓名"]]
        if code == "R08": vals = [["115-1-C1","和解成立","同一事件","合成證據","不應公開姓名"]]
        sheets.append({"title":code+"_"+TITLES[code],"values":[fields,*vals]})
    sheets.append({"title":"規則_R01","values":[["重複","重複"]]})
    return {"schema_version":1,"source":{"captured_at":"2026-10-16T03:44:22Z"},"sheets":sheets}

def seal(root, data, name="snapshot"):
    root.mkdir(parents=True,exist_ok=True)
    path=root/(name+".json")
    path.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
    path.with_suffix(".sha256").write_text(hashlib.sha256(path.read_bytes()).hexdigest(),encoding="ascii")
    return path

def setup(tmp_path, data=None):
    path=seal(tmp_path/"source",data or sample())
    manifest=import_snapshot(path,tmp_path/"store")
    return AnnotationService(AnnotationStore(tmp_path/"store")),manifest,path

def test_stats_cohorts_missing_labels_and_down_drill(tmp_path):
    service,manifest,path=setup(tmp_path)
    f=AnnotationFilters()
    overview=service.overview(f)
    assert overview["eligible_count"]==2
    assert overview["unique_document_count"]==1
    assert service.cases(f)["total"]==2
    codes={r["r_code"]:r for r in service.r_codes(f)["items"]}
    assert set(codes)==set(CODES)
    assert codes["R03"]["yes_share_all"]==.5
    assert codes["R05"]["unclear_count"]==1 and codes["R05"]["missing_count"]==1
    assert codes["R05"]["yes_share_known"] is None
    assert codes["R08"]["review_status_unknown_count"]==1
    assert codes["R08"]["detail_reviewed_count"]==0
    assert codes["R03"]["detail_reviewed_count"]==1
    assert service.overview(AnnotationFilters(cohort="reviewed"))["eligible_count"]==1
    assert service.overview(AnnotationFilters(cohort="all"))["eligible_count"]==3
    assert service.cases(AnnotationFilters(r_code="R03"))["total"]==1
    assert sum(x["count"] for x in service.categories(f,"dispute_category")["items"])==2
    out=service.case("115-1-C1",f)
    assert out["item"]["source_document_id"] is None
    assert set(out["item"]["details"])==set(CODES)
    assert "不應公開姓名" not in json.dumps(out,ensure_ascii=False)
    assert "R01" not in json.dumps(out,ensure_ascii=False)

def test_zero_cohort_and_unknown_dataset(tmp_path):
    s,m,p=setup(tmp_path)
    f=AnnotationFilters(case_number_year=113)
    assert s.cases(f)["items"]==[]
    assert all(i["yes_share_all"] is None for i in s.r_codes(f)["items"])
    with pytest.raises(ApiError) as e:s.overview(AnnotationFilters(dataset_version="a"*64))
    assert e.value.status==404
    with pytest.raises(ApiError) as e:AnnotationStore(tmp_path/"empty").load()
    assert e.value.status==503

def test_quarantine_duplicates_counts_labels_and_keep_detail_issues_separate(tmp_path):
    data=sample()
    data["sheets"][0]["values"].append(copy.deepcopy(data["sheets"][0]["values"][1]))
    s,m,p=setup(tmp_path,data)
    assert s.overview(AnnotationFilters(cohort="all"))["eligible_count"]==1
    assert m["excluded_count"]==3
    data=sample()
    data["sheets"][0]["values"][1][8]="已完成"
    data["sheets"][0]["values"][1][-5]="MAYBE"
    s,m,p=setup(tmp_path/"invalid",data)
    assert m["excluded_count"]==1
    data=sample()
    data["sheets"][1]["values"].append(copy.deepcopy(data["sheets"][1]["values"][1]))
    s,m,p=setup(tmp_path/"detail",data)
    assert s.overview(AnnotationFilters())["eligible_count"]==2
    r=s.r_codes(AnnotationFilters())["items"][0]
    assert r["positive_detail_count"]==0 and r["detail_reviewed_count"]==0

def test_versions_reimport_and_failure_leave_current_unchanged(tmp_path):
    s,m,p=setup(tmp_path)
    first=m["dataset_version"]
    assert import_snapshot(p,tmp_path/"store")["imported_at"]==m["imported_at"]
    changed=sample();changed["sheets"][0]["values"][1][5]="新類別"
    second=import_snapshot(seal(tmp_path/"source",changed,"v2"),tmp_path/"store")
    assert second["dataset_version"]!=first
    assert s.overview(AnnotationFilters(dataset_version=first))["dataset_version"]==first
    p.write_text("{}",encoding="utf-8")
    with pytest.raises(ValueError):import_snapshot(p,tmp_path/"store")
    assert s.overview(AnnotationFilters())["dataset_version"]==second["dataset_version"]
    malformed=sample();malformed["sheets"][0]["values"][0].remove("case_id")
    with pytest.raises(ValueError):import_snapshot(seal(tmp_path/"source",malformed,"bad"),tmp_path/"store")
    assert s.store.load()["manifest"]["dataset_version"]==second["dataset_version"]

def test_final_labels_match_only_supported_codes(tmp_path):
    data=sample();data["sheets"][0]["values"][1][7]="R01"
    s,m,p=setup(tmp_path,data)
    assert m["excluded_count"]==1
    # 只有暫緩碼的不受理案件仍保留，不會被推論為受理。
    item=s.cases(AnnotationFilters())["items"][0]
    assert item["case_result"]=="不受理" and item["supported_positive_r_codes"]==[]

def test_http_annotations_auth_filters_and_version_consistency(tmp_path):
    from fastapi.testclient import TestClient
    from foi_api.app import create_app
    from foi_api.config import Settings
    s,m,p=setup(tmp_path)
    settings=Settings(token="test-only",data_root=tmp_path/"crawl",annotation_root=tmp_path/"store")
    with TestClient(create_app(settings)) as client:
        base="/api/v1/annotations"
        auth={"Authorization":"Bearer test-only"}
        assert client.get(base+"/datasets/current").status_code==401
        current=client.get(base+"/datasets/current",headers=auth).json()
        assert current["dataset_version"]==m["dataset_version"]
        params={"dataset_version":current["dataset_version"],"r_code":"R03"}
        for endpoint in ("/stats/overview","/stats/r-codes","/stats/categories","/cases"):
            response=client.get(base+endpoint,headers=auth,params=params)
            assert response.status_code==200,response.text
            assert response.json()["eligible_count"]==1
        assert client.get(base+"/cases/115-1-C1",headers=auth,params=params).status_code==200
        for endpoint in ("/stats/overview","/cases","/cases/115-1-C1"):
            response=client.get(base+endpoint,headers=auth,params={"r_code":"R01"})
            assert response.status_code==422
            assert response.json()["error"]["code"]=="unsupported_r_code"
        for params in ({"page_size":101},{"cohort":"bad"},{"dataset_version":"../secret"},{"path":"secret"}):
            assert client.get(base+"/cases",headers=auth,params=params).status_code==422
        assert client.get(base+"/stats/categories",headers=auth,params={"group_by":"標註者"}).status_code==422
        assert client.get(base+"/cases/114-2-C1",headers=auth).status_code==404
        assert client.get(base+"/cases/114-2-C1",headers=auth,params={"cohort":"all"}).status_code==200
        assert len(client.get(base+"/cases",headers=auth,params={"page_size":1,"page":2}).json()["items"])==1
        schema=client.get("/openapi.json").json()
        assert "CodesResponse" in schema["components"]["schemas"]
        assert schema["paths"][base+"/stats/r-codes"]["get"]["security"]

def test_unavailable_annotations_do_not_break_crawler(tmp_path):
    from fastapi.testclient import TestClient
    from foi_api.app import create_app
    from foi_api.config import Settings
    with TestClient(create_app(Settings(token="test-only",data_root=tmp_path/"crawl",
                                       annotation_root=tmp_path/"empty"))) as client:
        h={"Authorization":"Bearer test-only"}
        assert client.get("/api/v1/documents",headers=h).status_code==200
        r=client.get("/api/v1/annotations/datasets/current",headers=h)
        assert r.status_code==503
        assert r.json()["error"]["code"]=="annotation_dataset_unavailable"

def test_corrupt_derived_file_is_not_silently_reused(tmp_path):
    s,m,p=setup(tmp_path)
    derived=tmp_path/"store"/"versions"/m["dataset_version"]/"dataset.json"
    derived.write_text("{}",encoding="utf-8")
    with pytest.raises(ApiError) as e:s.overview(AnnotationFilters())
    assert e.value.status==503

def test_pointer_replace_failure_keeps_previous_version(tmp_path,monkeypatch):
    s,m,p=setup(tmp_path)
    data=sample();data["sheets"][0]["values"][1][5]="另一類"
    new=seal(tmp_path/"source",data,"new")
    original=Path.replace
    def fail_pointer(self,target):
        if Path(target).name=="current.json":
            raise OSError("合成寫入失敗")
        return original(self,target)
    monkeypatch.setattr(Path,"replace",fail_pointer)
    with pytest.raises(OSError):import_snapshot(new,tmp_path/"store")
    assert s.store.load()["manifest"]["dataset_version"]==m["dataset_version"]

def test_old_names_supported_and_ambiguous_alias_rejected(tmp_path):
    data=sample()
    prefixes={"R03":"03","R04":"04","R05":"05","R07":"06","R08":"07"}
    for s in data["sheets"][1:6]:
        s["title"]=prefixes[s["title"][:3]]+"_"+s["title"]
    s,m,p=setup(tmp_path,data)
    assert m["valid_case_count"]==3
    data["sheets"].append(copy.deepcopy(data["sheets"][1]))
    data["sheets"][-1]["title"]=data["sheets"][-1]["title"][3:]
    with pytest.raises(ValueError):import_snapshot(seal(tmp_path/"source",data,"ambiguous"),tmp_path/"store")

def test_relative_annotation_root_is_stable_and_cli_does_not_need_token(tmp_path,monkeypatch):
    from foi_api.config import Settings, annotation_root, PROJECT_ROOT
    monkeypatch.delenv("FOI_API_TOKEN",raising=False)
    monkeypatch.setenv("FOI_ANNOTATION_ROOT","data/test-annotations")
    monkeypatch.chdir(tmp_path)
    assert annotation_root()==PROJECT_ROOT/"data"/"test-annotations"
    assert Settings(token="test-only",annotation_root="data/test-annotations").annotation_root==annotation_root()

@pytest.mark.parametrize("code", ["R04", "R05"])
def test_invalid_dates_and_counts_never_count_as_reviewed(tmp_path, code):
    data=sample()
    main=data["sheets"][0]["values"]
    main[1][HEADERS.index(code)]="YES"
    main[1][7]+=";"+code
    sheet=next(s for s in data["sheets"] if s["title"].startswith(code+"_"))
    sheet["values"].append(["115-1-C1",*(["nonsense"]*len(DETAIL_FIELDS[code])),"合成證據","已完成","已完成",""])
    s,m,p=setup(tmp_path,data)
    detail=s.case("115-1-C1",AnnotationFilters())["item"]["details"][code]
    assert detail["status"]=="invalid"
    stats=next(x for x in s.r_codes(AnnotationFilters())["items"] if x["r_code"]==code)
    assert stats["yes_count"]==1
    assert stats["positive_detail_count"]==stats["detail_reviewed_count"]==0

def test_r08_optional_status_columns_do_not_change_unknown_contract(tmp_path):
    data=sample()
    sheet=data["sheets"][5]["values"]
    sheet[0]+=["標註狀態","檢核狀態"]
    sheet[1]+=["已完成","已完成"]
    s,m,p=setup(tmp_path,data)
    detail=s.case("115-1-C1",AnnotationFilters())["item"]["details"]["R08"]
    assert detail["review_status"]=="unknown"

@pytest.mark.parametrize("code,values,valid", [
    ("R04",["2026/01/05","2026/01/30","25"],True),
    ("R04",["2026/01/05","2026/01/30","24"],False),
    ("R04",["2026/02/30","2026/03/01","1"],False),
    ("R04",["","",""],True),
    ("R05",["收受申訴處理結果","","2025/08/26","","2025/12/19",""],True),
    ("R05",["收受申訴處理結果","","","民國114年11月13日","2026/01/16","64"],True),
    ("R05",["收受申訴處理結果","","","","2026/01/16","64"],False),
    ("R05",["30日處理期限屆滿","","","","","1"],False),
    ("R05",["無法判斷","","","","",""],True),
])
def test_temporal_quality_respects_blank_dates_without_inferring_labels(code,values,valid):
    from foi_api.annotations_import import temporal_issues
    issues=temporal_issues(code,dict(zip(DETAIL_FIELDS[code],values)))
    assert (not issues)==valid
