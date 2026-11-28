"""從封存快照產生統計資料；不回填標籤、不執行規則判定。"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, date
import hashlib
import json
from pathlib import Path
import re
import shutil
import uuid
from foi_crawl_lock import CrawlerLock
from .models import utc_now
from .annotations_models import CODES
from .annotations_store import AnnotationStore

MAIN = "01_Case_Screening"
NAMES = {"R03":"未先向金融服務業申訴", "R04":"申訴處理未逾30日", "R05":"申請已逾法定期限",
         "R07":"曾申請評議而不成立", "R08":"已有確定或成立程序"}
OLD_PREFIX = {"R03":"03", "R04":"04", "R05":"05", "R07":"06", "R08":"07"}
FIELDS = {
 "R03": ["先行申訴缺失類型"],
 "R04": ["申訴日期", "評議日期", "相隔日數"],
 "R05": ["60日期限起算類型", "金融服務業收受申訴日期", "相對人回覆日期",
         "申請人收受處理結果日期", "評議中心收文日期", "可確認相隔日數"],
 "R07": ["前案終結情形", "同一事件判斷基礎", "本案新增／差異事項"],
 "R08": ["既有程序類型", "既有程序處理內容"],
}
ENUMS = {
 "R03": {"無本案先行申訴紀錄", "既有申訴未涵蓋本 Case", "先行申訴對象非本案相對人"},
 "R07": {"未表示接受而不成立", "明示拒絕而不成立", "撤回", "其他不成立情形", "無法判斷"},
 "R08": {"法院判決確定", "調處成立", "評議成立", "和解成立", "調解成立", "仲裁成立"},
}
MAIN_REQUIRED = {"document_id", "case_id", "case_count", "case_result", "document_type",
                 "dispute_category", "original_case_no", "final_r_codes", "標註狀態", "檢核狀態", *CODES}

def text(value):
    return "" if value is None else str(value).strip()

def identity(value):
    value = text(value)
    if not re.fullmatch(r"[1-9]\d{0,2}-\d+-[Cc][1-9]\d*", value):
        return None
    return re.sub(r"-c", "-C", value)

def status(value):
    return text(value) or "unknown"

def table(sheet, required):
    values = sheet.get("values")
    if not isinstance(values, list) or not values or not isinstance(values[0], list):
        raise ValueError("工作表缺少表頭")
    headers = [text(v).split("\n")[0].strip() for v in values[0]]
    nonempty = [h for h in headers if h]
    if len(set(nonempty)) != len(nonempty) or not required <= set(headers):
        raise ValueError("工作表缺少必要欄位或有重複表頭")
    rows = []
    for number, raw in enumerate(values[1:], 2):
        if not isinstance(raw, list):
            raise ValueError("資料列格式不合法")
        if any(isinstance(v, (dict, list)) for v in raw):
            raise ValueError("儲存格不可為巢狀物件")
        if not any(text(v) for v in raw):
            continue
        rows.append((number, {h:raw[i] if i<len(raw) else None for i,h in enumerate(headers) if h}))
    return rows

def temporal_issues(code, row):
    """只檢查結構與日期差；不推論或覆寫法律標籤。空白日期依來源規則保留。"""
    if code not in ("R04", "R05"):
        return []
    issues, dates = [], {}
    fields = FIELDS[code]
    if code == "R05" and text(row.get(fields[0])) not in {
        "收受申訴處理結果", "30日處理期限屆滿", "無法判斷"
    }:
        issues.append("invalid_start_type")
    for field in (fields[:2] if code == "R04" else fields[1:5]):
        value = text(row.get(field))
        if not value:
            continue
        western = re.fullmatch(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", value)
        roc = re.fullmatch(r"民國(\d{2,3})年(\d{1,2})月(\d{1,2})日", value)
        try:
            match = western or roc
            if not match:
                raise ValueError()
            year, month, day = map(int, match.groups())
            if roc:
                year += 1911
            if year < 1912:
                raise ValueError()
            dates[field] = date(year, month, day)
        except ValueError:
            issues.append("invalid_date:"+field)
    interval = text(row.get(fields[-1]))
    if interval and not re.fullmatch(r"0|[1-9]\d*", interval):
        issues.append("invalid_day_count")
    elif interval:
        start = fields[0] if code == "R04" else fields[3]
        end = fields[1] if code == "R04" else fields[4]
        if code == "R05" and text(row.get(fields[0])) != "收受申訴處理結果":
            issues.append("day_count_without_supported_start")
        elif start not in dates or end not in dates:
            issues.append("day_count_without_dates")
        elif (dates[end]-dates[start]).days != int(interval):
            issues.append("day_count_mismatch")
    return issues

def build_dataset(snapshot, digest):
    if snapshot.get("schema_version") != 1 or not isinstance(snapshot.get("sheets"), list):
        raise ValueError("不支援的快照格式")
    source = snapshot.get("source") or {}
    captured = source.get("captured_at")
    try:
        timestamp = datetime.fromisoformat(captured.replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            raise ValueError()
    except (AttributeError, ValueError, TypeError):
        raise ValueError("快照缺少含時區的來源時間") from None
    sheets = {}
    for s in snapshot["sheets"]:
        if not isinstance(s, dict) or not isinstance(s.get("title"), str) or s["title"] in sheets:
            raise ValueError("工作表名稱無效或重複")
        sheets[s["title"]] = s
    if MAIN not in sheets:
        raise ValueError("缺少主表")
    rows = table(sheets[MAIN], MAIN_REQUIRED)
    issue_counts = Counter()
    details = {}
    for code in CODES:
        new = code+"_"+NAMES[code]
        old = OLD_PREFIX[code]+"_"+new
        matches = [sheets[t] for t in (new, old) if t in sheets]
        if len(matches) != 1:
            raise ValueError("缺少五碼細表或新舊名稱重複")
        sheet = matches[0]
        required = {"案件編號", "關鍵依據原文", *FIELDS[code]}
        if code != "R08":
            required |= {"標註狀態", "檢核狀態"}
        entries = defaultdict(list)
        for number, row in table(sheet, required):
            key = identity(row.get("案件編號"))
            if key is None:
                issue_counts["invalid_detail_id"] += 1
                continue
            entries[key].append((number, row))
        details[code] = (sheet["title"], entries)
    id_counts = Counter(identity(r.get("case_id")) for _,r in rows)
    document_counts = Counter(text(r.get("document_id")) for _,r in rows)
    all_ids = {identity(r.get("case_id")) for _,r in rows}
    for _, entries in details.values():
        issue_counts["orphan_detail"] += sum(len(v) for k,v in entries.items() if k not in all_ids)
    cases, quarantine = [], []
    for number, row in rows:
        reasons = []
        key, doc = identity(row.get("case_id")), text(row.get("document_id"))
        if key is None or id_counts[key] != 1:
            reasons.append("invalid_or_duplicate_case_id")
        if key is None or key.rsplit("-C",1)[0] != doc:
            reasons.append("document_id_mismatch")
        count = text(row.get("case_count"))
        if not re.fullmatch(r"[1-9]\d*", count) or int(count) != document_counts[doc]:
            reasons.append("case_count_mismatch")
        labels = {code:text(row.get(code)) or None for code in CODES}
        if any(v not in (None, "YES", "NO", "UNCLEAR") for v in labels.values()):
            reasons.append("invalid_supported_label")
        final = {v for v in re.split(r"[;；,，、\s]+", text(row.get("final_r_codes"))) if v}
        if not final <= {f"R{i:02}" for i in range(1,10)} or final.intersection(CODES) != {c for c,v in labels.items() if v=="YES"}:
            reasons.append("final_r_codes_mismatch")
        result = text(row.get("case_result")) or None
        if result not in (None, "受理", "不受理", "部分受理"):
            reasons.append("invalid_case_result")
        annotation, review = status(row.get("標註狀態")), status(row.get("檢核狀態"))
        if any(v not in ("unknown", "已完成", "未完成") for v in (annotation, review)):
            reasons.append("invalid_status")
        if reasons:
            quarantine.append({"source_row":number, "reasons":reasons})
            issue_counts.update(reasons)
            continue
        item = dict(case_id=key, annotation_document_id=doc, source_document_id=None,
                    case_number_year=int(doc.split("-")[0]), original_case_no=text(row.get("original_case_no")) or None,
                    document_type=text(row.get("document_type")) or None,
                    dispute_category=text(row.get("dispute_category")) or None, case_result=result,
                    supported_r_labels=labels, supported_positive_r_codes=[c for c in CODES if labels[c]=="YES"],
                    annotation_status=annotation, review_status=review,
                    case_content=text(row.get("case_content")) or None, source_sheet=MAIN, source_row=number, details={})
        for code in CODES:
            title, entries = details[code]
            found = entries.get(key, [])
            detail = {"status":"not_positive", "source_sheet":None, "source_row":None, "fields":{},
                      "evidence":None, "annotation_status":"unknown", "review_status":"unknown", "quality_issues":[]}
            if labels[code] != "YES":
                if found:
                    issue_counts["detail_without_positive_label"] += len(found)
                item["details"][code] = detail
                continue
            if len(found) != 1:
                kind = "missing_detail" if not found else "duplicate_detail"
                detail.update(status="missing" if not found else "invalid", quality_issues=[kind])
                issue_counts[kind] += 1
            else:
                dnumber, drow = found[0]
                evidence = text(drow.get("關鍵依據原文")) or None
                ds, rs = status(drow.get("標註狀態")), status(drow.get("檢核狀態"))
                issues = temporal_issues(code, drow)
                if code == "R08":
                    ds = rs = "unknown"
                if not evidence:
                    issues.append("missing_evidence")
                if any(v not in ("unknown","已完成","未完成") for v in (ds,rs)):
                    issues.append("invalid_detail_status")
                if code in ENUMS and text(drow.get(FIELDS[code][0])) not in ENUMS[code]:
                    issues.append("invalid_detail_value")
                detail.update(status="invalid" if issues else "valid", source_sheet=title, source_row=dnumber,
                              fields={f:text(drow.get(f)) or None for f in FIELDS[code]}, evidence=evidence,
                              annotation_status=ds, review_status=rs, quality_issues=issues)
                issue_counts.update(issues)
            item["details"][code] = detail
        cases.append(item)
    cases.sort(key=lambda x:x["case_id"])
    manifest = {"dataset_version":digest, "source_captured_at":captured, "imported_at":utc_now(),
                "source_row_count":len(rows), "valid_case_count":len(cases), "excluded_count":len(quarantine),
                "quality_issue_counts":dict(sorted(issue_counts.items())),
                "cohort_counts":{"all":len(cases), "annotated":sum(c["annotation_status"]=="已完成" for c in cases),
                "reviewed":sum(c["annotation_status"]==c["review_status"]=="已完成" for c in cases)}}
    return {"schema_version":1, "manifest":manifest, "cases":cases, "quarantine":quarantine}

def read_snapshot(path: Path):
    path = Path(path)
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != path.with_suffix(".sha256").read_text(encoding="ascii").strip():
        raise ValueError("快照SHA-256不符")
    return build_dataset(json.loads(raw.decode("utf-8")), digest)

def import_snapshot(path: Path, root: Path, *, activate=True):
    root = Path(root).resolve()
    data = read_snapshot(path)
    digest = data["manifest"]["dataset_version"]
    with CrawlerLock(root, "annotation-import.lock"):
        versions = root/"versions"
        versions.mkdir(parents=True, exist_ok=True)
        destination = versions/digest
        if destination.exists():
            data = AnnotationStore(root).load(digest)
        else:
            staging = versions/(".staging-"+uuid.uuid4().hex)
            staging.mkdir()
            try:
                payload = json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
                (staging/"dataset.json").write_bytes(payload)
                (staging/"dataset.sha256").write_text(hashlib.sha256(payload).hexdigest(), encoding="ascii")
                staging.replace(destination)
            finally:
                if staging.exists():
                    shutil.rmtree(staging)
        if activate:
            from .annotations_updates import replace_current
            replace_current(root, digest)
    return data["manifest"]

def main():
    parser = argparse.ArgumentParser(description="匯入封存標註快照，驗證後原子切換目前版本")
    parser.add_argument("--snapshot", required=True, type=Path, help="含SHA-256旁檔的JSON快照")
    parser.add_argument("--data-root", type=Path, help="統計資料根目錄，預設使用FOI_ANNOTATION_ROOT")
    args = parser.parse_args()
    from .config import annotation_root
    try:
        manifest = import_snapshot(args.snapshot, args.data_root or annotation_root())
    except Exception as exc:
        parser.exit(1, f"匯入失敗，未切換目前版本：{exc}\n")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
