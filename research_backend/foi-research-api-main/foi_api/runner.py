"""將已驗證API參數轉成既有CLI設定，不接受外部路徑。"""
from pathlib import Path
from foi_ods_crawler import crawl, parse_args
from .models import CrawlRequest


def run_crawl(request: CrawlRequest, data_root: Path, progress_callback) -> dict:
    args = parse_args([
        "--roc-year", str(request.roc_year), "--document-types", request.document_types,
        "--start-month", str(request.start_date.month), "--start-day", str(request.start_date.day),
        "--end-month", str(request.end_date.month), "--end-day", str(request.end_date.day),
        "--output-root", str(data_root.resolve()), "--overlap-policy", "missing-only",
        "--delay-seconds", "0.5",
    ])
    return crawl(args, progress_callback=progress_callback)
