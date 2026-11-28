"""標註更新管理：預檢、待發布匯入及指定版本切換。"""
import argparse
import json
from pathlib import Path
import uuid
from foi_crawl_lock import CrawlerLock
from .annotations_store import AnnotationStore
from .models import utc_now


def replace_current(root, version):
    """呼叫者須持有匯入鎖，並先驗證版本內容。"""
    root = Path(root).resolve()
    pointer = root / (".current-" + uuid.uuid4().hex + ".tmp")
    try:
        pointer.write_text(json.dumps({"dataset_version": version}), encoding="utf-8")
        pointer.replace(root / "current.json")
    finally:
        pointer.unlink(missing_ok=True)


def activate_version(root, version):
    root = Path(root).resolve()
    with CrawlerLock(root, "annotation-import.lock"):
        data = AnnotationStore(root).load(version)
        replace_current(root, data["manifest"]["dataset_version"])
    return data["manifest"]


def inspect_snapshot(path):
    from .annotations_import import read_snapshot
    data = read_snapshot(path)
    manifest = dict(data["manifest"])
    manifest.pop("imported_at")
    return {
        "checked_at": utc_now(),
        "manifest": manifest,
        "quarantine": data["quarantine"],
        "detail_issues": [
            {"case_id": case["case_id"], "r_code": code,
             "source_sheet": detail["source_sheet"], "source_row": detail["source_row"],
             "quality_issues": detail["quality_issues"]}
            for case in data["cases"] for code, detail in case["details"].items()
            if detail["quality_issues"]
        ],
    }


def main():
    parser = argparse.ArgumentParser(description="標註資料更新管理，不修改來源快照")
    parser.add_argument("--data-root", type=Path, help="衍生資料目錄，預設 FOI_ANNOTATION_ROOT")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="預檢並輸出品質報告，不匯入或切換")
    check.add_argument("--snapshot", type=Path, required=True)
    check.add_argument("--report", type=Path, help="另存新 JSON 報告；已存在則拒絕覆寫")
    stage = commands.add_parser("stage", help="保存待發布版本，不切換目前版本")
    stage.add_argument("--snapshot", type=Path, required=True)
    activate = commands.add_parser("activate", help="驗證並啟用指定版本，也可回復舊版")
    activate.add_argument("--version", required=True, help="完整快照 SHA-256")
    args = parser.parse_args()
    from .config import annotation_root
    from .annotations_import import import_snapshot
    root = args.data_root or annotation_root()
    try:
        if args.command == "check":
            result = inspect_snapshot(args.snapshot)
            if args.report:
                # 獨占建立可避免誤覆寫來源或舊報告，包含指向既有檔案的連結。
                with args.report.open("x", encoding="utf-8") as output:
                    json.dump(result, output, ensure_ascii=False, indent=2)
        elif args.command == "stage":
            result = import_snapshot(args.snapshot, root, activate=False)
        else:
            result = activate_version(root, args.version)
    except Exception as exc:
        parser.exit(1, f"操作失敗，未切換目前版本：{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
