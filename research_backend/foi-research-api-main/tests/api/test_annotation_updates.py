"""更新流程使用合成快照，確認預檢與待發布版本不改變目前資料。"""
import json
import pytest
from test_annotations import sample, seal, setup
from foi_api.annotations_import import import_snapshot
from foi_api.annotations_store import AnnotationStore
from foi_api.annotations_updates import inspect_snapshot, activate_version

def test_precheck_does_not_create_store_and_reports_rows(tmp_path):
    data=sample()
    data["sheets"][0]["values"][1][-5]="BAD"
    source=seal(tmp_path/"source",data)
    before=source.read_bytes()
    report=inspect_snapshot(source)
    assert report["manifest"]["excluded_count"]==1
    assert report["quarantine"][0]["source_row"]==2
    assert "cases" not in report
    assert source.read_bytes()==before
    assert not (tmp_path/"store").exists()

def test_stage_activate_and_restore(tmp_path):
    service,first,path=setup(tmp_path)
    data=sample();data["sheets"][0]["values"][1][5]="新類別"
    second=import_snapshot(seal(tmp_path/"source",data,"second"),tmp_path/"store",activate=False)
    assert service.store.load()["manifest"]==first
    assert service.store.load(second["dataset_version"])["manifest"]==second
    activate_version(tmp_path/"store",second["dataset_version"])
    assert service.store.load()["manifest"]==second
    activate_version(tmp_path/"store",first["dataset_version"])
    assert service.store.load()["manifest"]==first

def test_bad_activation_preserves_current(tmp_path):
    service,first,path=setup(tmp_path)
    pointer=(tmp_path/"store"/"current.json").read_bytes()
    for version in ("../bad","a"*64):
        with pytest.raises(Exception):activate_version(tmp_path/"store",version)
        assert (tmp_path/"store"/"current.json").read_bytes()==pointer

def test_first_stage_does_not_publish(tmp_path):
    version=import_snapshot(seal(tmp_path/"source",sample()),tmp_path/"store",activate=False)
    assert not (tmp_path/"store"/"current.json").exists()
    assert AnnotationStore(tmp_path/"store").load(version["dataset_version"])

def test_report_lists_detail_issues_without_evidence_or_names(tmp_path):
    data=sample()
    data["sheets"][1]["values"][1][2]=""
    report=inspect_snapshot(seal(tmp_path/"source",data))
    assert report["detail_issues"][0]["r_code"]=="R03"
    assert "missing_evidence" in report["detail_issues"][0]["quality_issues"]
    assert "不應公開姓名" not in json.dumps(report,ensure_ascii=False)

def test_corrupt_staged_version_cannot_be_activated(tmp_path):
    service,first,path=setup(tmp_path)
    data=sample();data["sheets"][0]["values"][1][5]="第二版"
    staged=import_snapshot(seal(tmp_path/"source",data,"second"),tmp_path/"store",activate=False)
    (tmp_path/"store"/"versions"/staged["dataset_version"]/"dataset.json").write_text("{}",encoding="utf-8")
    with pytest.raises(Exception):activate_version(tmp_path/"store",staged["dataset_version"])
    assert service.store.load()["manifest"]==first

def test_activation_write_failure_keeps_current(tmp_path,monkeypatch):
    from pathlib import Path
    service,first,path=setup(tmp_path)
    data=sample();data["sheets"][0]["values"][1][5]="第二版"
    staged=import_snapshot(seal(tmp_path/"source",data,"second"),tmp_path/"store",activate=False)
    original=Path.replace
    def fail(self,target):
        if Path(target).name=="current.json":raise OSError("合成切換失敗")
        return original(self,target)
    monkeypatch.setattr(Path,"replace",fail)
    with pytest.raises(OSError):activate_version(tmp_path/"store",staged["dataset_version"])
    assert service.store.load()["manifest"]==first
    assert not list((tmp_path/"store").glob(".current-*.tmp"))

def test_cli_report_no_overwrite_and_publish_workflow(tmp_path,monkeypatch,capsys):
    import sys
    from foi_api.annotations_updates import main
    path=seal(tmp_path/"source",sample())
    root=tmp_path/"store"
    report=tmp_path/"quality.json"
    def run(*args):
        monkeypatch.setattr(sys,"argv",["updates","--data-root",str(root),*map(str,args)])
        main()
        return json.loads(capsys.readouterr().out)
    result=run("check","--snapshot",path,"--report",report)
    assert "imported_at" not in result["manifest"]
    assert not root.exists()
    before=path.read_bytes()
    with pytest.raises(SystemExit) as error:
        run("check","--snapshot",path,"--report",path)
    assert error.value.code==1 and path.read_bytes()==before
    capsys.readouterr()
    staged=run("stage","--snapshot",path)
    assert not (root/"current.json").exists()
    run("activate","--version",staged["dataset_version"])
    assert AnnotationStore(root).load()["manifest"]["dataset_version"]==staged["dataset_version"]
