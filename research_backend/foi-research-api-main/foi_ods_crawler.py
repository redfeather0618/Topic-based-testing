from __future__ import annotations

import argparse
import calendar
import hashlib
import json
import re
import sys
import time
import urllib.robotparser
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup, Tag
from foi_crawl_lock import CrawlerLock
from foi_storage import default_data_root,snapshot_collection

from foi_ods_scope import (
    RequestedScope,
    audit_requested_scope,
    build_collection_registry,
    resolve_overlap_action,
)


BASE_URL = "https://ods.foi.org.tw/"
HELP_URL = "https://ods.foi.org.tw/help.aspx"
ROBOTS_URL = "https://ods.foi.org.tw/robots.txt"
SCHEMA_VERSION = "1.0"
PARSER_VERSION = "foi_ods_life_dual_category_v3"
VISIBLE_LIMIT = 100

# ===== 使用者可調整的預設抓取範圍 =====
# 也可在執行時用同名 CLI 參數覆蓋；民國年度請填整數，例如 115。
DEFAULT_ROC_YEAR = 115
DEFAULT_START_MONTH = 1
DEFAULT_START_DAY = 1
DEFAULT_END_MONTH = 12
DEFAULT_END_DAY = 31
DEFAULT_DOCUMENT_TYPES = "all"
DEFAULT_INDUSTRY_VALUE = "I01"
DEFAULT_SUBCATEGORY_VALUE = "001"
DEFAULT_OVERLAP_POLICY = "ask"

DECISION_CATEGORIES = {
    "inadmissible": "100",
    "decision": "I03",
}
EXPECTED_CATEGORY_LABELS = {
    "100": "不受理決定書",
    "I03": "評議決定書",
}

FIELD_DECISION_CATEGORY = "Foi$cph_content$ddlTypeID"
FIELD_PAGE_SIZE = "Foi$cph_content$ddl_page"
FIELD_DECISION_RESULT = "Foi$cph_content$ddl_ResultKind"
FIELD_RESULT_NAME = "Foi$cph_content$hResName"
FIELD_INDUSTRY = "Foi$cph_content$ddlVerticals"
FIELD_INDUSTRY_SUBCATEGORY = "Foi$cph_content$ddlSubVerticals"
FIELD_DISPUTE_TYPE = "Foi$cph_content$dll_ControversyKind"
FIELD_CASE_YEAR = "Foi$cph_content$txt_BYear"
FIELD_CASE_WORD = "Foi$cph_content$dll_BCase"
FIELD_CASE_NUMBER = "Foi$cph_content$txt_Bno"
FIELD_CONTENT = "Foi$cph_content$txt_Content"
FIELD_START_YEAR = "Foi$cph_content$txt_Syear"
FIELD_START_MONTH = "Foi$cph_content$txt_Smonth"
FIELD_START_DAY = "Foi$cph_content$txt_Sday"
FIELD_END_YEAR = "Foi$cph_content$txt_Eyear"
FIELD_END_MONTH = "Foi$cph_content$txt_Emonth"
FIELD_END_DAY = "Foi$cph_content$txt_Eday"
FIELD_INTERNAL_START_DATE = "Foi$cph_content$sdate"
FIELD_INTERNAL_END_DATE = "Foi$cph_content$edate"
FIELD_SUBMIT = "Foi$cph_content$btn_submit"
FIELD_ORDER_BY = "Foi$cph_content$ddlOrderBy"
FIELD_SORT = "Foi$cph_content$hSort"
FIELD_CURRENT_PAGE = "Foi$cph_content$HFrecCurrentPage"
FIELD_RECORD_COUNT = "Foi$cph_content$HFRecordCount"
FIELD_PAGE_COUNT = "Foi$cph_content$HFrecPageCount"

REQUIRED_FORM_IDS = {
    "cph_content_ddlTypeID",
    "cph_content_ddl_page",
    "cph_content_ddl_ResultKind",
    "cph_content_ddlVerticals",
    "cph_content_ddlSubVerticals",
    "cph_content_dll_ControversyKind",
    "cph_content_txt_Syear",
    "cph_content_txt_Eyear",
    "cph_content_btn_submit",
}


class CrawlerError(RuntimeError):
    pass


class TransientHttpError(CrawlerError):
    pass


class ScopeOverlapAbort(CrawlerError):
    pass


@dataclass(frozen=True)
class DateRange:
    start: date
    end: date

    @property
    def day_count(self) -> int:
        return (self.end - self.start).days + 1


@dataclass(frozen=True)
class SourceOption:
    value: str
    label: str


class PoliteSession:
    def __init__(self, *, delay_seconds: float, max_retries: int, backoff_seconds: float) -> None:
        self.delay_seconds = max(0.0, delay_seconds)
        self.max_retries = max(0, max_retries)
        self.backoff_seconds = max(0.0, backoff_seconds)
        self.last_request_at: float | None = None
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "FOI-ODS-Research-Crawler/1.0 (non-commercial research)",
                "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.7",
                "Referer": BASE_URL,
            }
        )

    def _pace(self) -> None:
        if self.last_request_at is None:
            return
        remaining = self.delay_seconds - (time.monotonic() - self.last_request_at)
        if remaining > 0:
            time.sleep(remaining)

    def request(
        self,
        method: str,
        url: str,
        *,
        timeout: float = 45,
        allowed_statuses: set[int] | None = None,
        **kwargs: Any,
    ) -> requests.Response:
        allowed_statuses = allowed_statuses or set()
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._pace()
            response: requests.Response | None = None
            try:
                response = self.session.request(method, url, timeout=timeout, **kwargs)
                self.last_request_at = time.monotonic()
                if response.status_code in allowed_statuses:
                    return response
                if response.status_code == 429 or response.status_code >= 500:
                    raise TransientHttpError(
                        f"Transient HTTP {response.status_code} for {method} {url}"
                    )
                response.raise_for_status()
                return response
            except (requests.RequestException, TransientHttpError) as error:
                last_error = error
                if attempt >= self.max_retries:
                    break
                retry_after = 0.0
                if response is not None:
                    raw_retry_after = response.headers.get("Retry-After", "")
                    if raw_retry_after.isdigit():
                        retry_after = float(raw_retry_after)
                time.sleep(max(retry_after, self.backoff_seconds * (2**attempt)))
        raise CrawlerError(
            f"Request failed after {self.max_retries + 1} attempts: {method} {url}: {last_error!r}"
        ) from last_error


class CheckpointStore:
    def __init__(self, path: Path, *, resume: bool, on_batch=None) -> None:
        self.path = path
        self.on_batch = on_batch
        self.data: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "parser_version": PARSER_VERSION,
            "queries": {},
        }
        if resume and path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if loaded.get("parser_version") != PARSER_VERSION:
                raise CrawlerError(
                    "Checkpoint parser version does not match this crawler. "
                    "Use --no-resume or choose another checkpoint path."
                )
            if not isinstance(loaded.get("queries"), dict):
                raise CrawlerError("Checkpoint queries must be an object.")
            self.data = loaded

    def get(self, key: str) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
        saved = self.data["queries"].get(key)
        if not isinstance(saved, dict):
            return None
        records = saved.get("records")
        batch = saved.get("batch")
        if not isinstance(records, list) or not isinstance(batch, dict):
            raise CrawlerError(f"Malformed checkpoint entry: {key}")
        restored_batch = dict(batch)
        restored_batch["from_checkpoint"] = True
        if self.on_batch:
            self.on_batch(records)
        return records, restored_batch

    def put(self, key: str, records: list[dict[str, Any]], batch: dict[str, Any]) -> None:
        self.data["queries"][key] = {"records": records, "batch": batch}
        self.data["updated_at"] = now_iso()
        save_json_atomic(self.path, self.data)
        if self.on_batch:
            self.on_batch(records)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def roc_to_gregorian(roc_year: int) -> int:
    return roc_year + 1911


def gregorian_to_roc(gregorian_year: int) -> int:
    return gregorian_year - 1911


def roc_date_object(day: date) -> dict[str, int]:
    return {"roc_year": gregorian_to_roc(day.year), "month": day.month, "day": day.day}


def roc_label(day: date) -> str:
    return f"{gregorian_to_roc(day.year)}/{day.month}/{day.day}"


def response_text(response: requests.Response) -> str:
    if response.encoding:
        return response.content.decode(response.encoding, errors="replace")
    return response.content.decode(response.apparent_encoding or "utf-8", errors="replace")


def soup_from_response(response: requests.Response) -> BeautifulSoup:
    text = response_text(response)
    lowered = text.lower()
    if "captcha" in lowered or "驗證碼" in text:
        raise CrawlerError("The source returned a CAPTCHA; collection was stopped.")
    soup = BeautifulSoup(text, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    if "runtime error" in title.lower() or "執行階段錯誤" in title:
        raise CrawlerError("FOI ODS returned an ASP.NET runtime error.")
    return soup


def fetch_soup(client: PoliteSession) -> BeautifulSoup:
    response = client.request("GET", BASE_URL)
    return soup_from_response(response)


def post_search(client: PoliteSession, payload: dict[str, str]) -> BeautifulSoup:
    response = client.request(
        "POST",
        BASE_URL,
        data=payload,
        headers={
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Origin": "https://ods.foi.org.tw",
        },
    )
    return soup_from_response(response)


def get_json_options(
    client: PoliteSession, endpoint: str, payload: dict[str, str]
) -> list[SourceOption]:
    response = client.request(
        "POST",
        urljoin(BASE_URL, endpoint),
        json=payload,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
            "Origin": "https://ods.foi.org.tw",
        },
    )
    data = response.json()
    raw_options = data.get("d")
    if not isinstance(raw_options, list):
        raise CrawlerError(f"Unexpected dropdown response from {endpoint}: {data!r}")
    options: list[SourceOption] = []
    for item in raw_options:
        if not isinstance(item, dict) or item.get("Value") is None or item.get("Text") is None:
            continue
        options.append(SourceOption(str(item["Value"]), str(item["Text"]).strip()))
    return options


def hidden_payload(soup: BeautifulSoup) -> dict[str, str]:
    payload: dict[str, str] = {}
    for element in soup.select('input[type="hidden"][name]'):
        if isinstance(element, Tag):
            payload[str(element["name"])] = str(element.get("value") or "")
    payload.setdefault("__EVENTTARGET", "")
    payload.setdefault("__EVENTARGUMENT", "")
    payload.setdefault("__LASTFOCUS", "")
    return payload


def select_options_from_html(soup: BeautifulSoup, field_id: str) -> list[SourceOption]:
    select = soup.select_one(f"select#{field_id}")
    if not isinstance(select, Tag):
        raise CrawlerError(f"Missing select field id: {field_id}")
    return [
        SourceOption(str(option.get("value") or ""), option.get_text(" ", strip=True))
        for option in select.select("option")
    ]


def option_by_value(options: Iterable[SourceOption], value: str) -> SourceOption:
    for option in options:
        if option.value == value:
            return option
    raise CrawlerError(f"Option value {value!r} was not found in the live source options.")


def selected_option_value(soup: BeautifulSoup, field_id: str, fallback: str = "") -> str:
    select = soup.select_one(f"select#{field_id}")
    if not isinstance(select, Tag):
        return fallback
    selected = select.select_one("option[selected]") or select.select_one("option")
    return str(selected.get("value") or fallback) if isinstance(selected, Tag) else fallback


def input_value_by_id(soup: BeautifulSoup, field_id: str, fallback: str = "") -> str:
    element = soup.select_one(f"#{field_id}")
    if not isinstance(element, Tag):
        return fallback
    value = element.get("value")
    return str(value) if value is not None else fallback


def validate_live_form(soup: BeautifulSoup) -> None:
    missing = [field_id for field_id in sorted(REQUIRED_FORM_IDS) if soup.select_one(f"#{field_id}") is None]
    if missing:
        raise CrawlerError(f"Live form is missing required field ids: {', '.join(missing)}")
    form = soup.select_one("form#form1")
    if not isinstance(form, Tag) or str(form.get("method") or "").lower() != "post":
        raise CrawlerError("Expected the live FOI ODS form to use POST.")


def inspect_robots(client: PoliteSession) -> dict[str, Any]:
    try:
        response = client.request("GET", ROBOTS_URL, allowed_statuses={404})
    except CrawlerError as error:
        return {"url": ROBOTS_URL, "status": "unavailable", "allowed": None, "error": repr(error)}
    if response.status_code == 404:
        return {"url": ROBOTS_URL, "http_status": 404, "status": "not_published", "allowed": None}
    text = response_text(response)
    parser = urllib.robotparser.RobotFileParser()
    parser.set_url(ROBOTS_URL)
    parser.parse(text.splitlines())
    allowed = parser.can_fetch("FOI-ODS-Research-Crawler", BASE_URL)
    return {
        "url": ROBOTS_URL,
        "http_status": response.status_code,
        "status": "parsed",
        "allowed": allowed,
    }


def extract_site_profile(soup: BeautifulSoup, robots: dict[str, Any]) -> dict[str, Any]:
    update_element = soup.select_one(".updateTimesss")
    statement = soup.select_one("#labStated")
    form = soup.select_one("form#form1")
    return {
        "observed_at": now_iso(),
        "entry_url": BASE_URL,
        "help_url": HELP_URL,
        "form_method": str(form.get("method") or "").upper() if isinstance(form, Tag) else None,
        "form_action": urljoin(BASE_URL, str(form.get("action") or "")) if isinstance(form, Tag) else None,
        "server_state_fields": sorted(hidden_payload(soup)),
        "visible_result_limit": VISIBLE_LIMIT,
        "update_notice": update_element.get_text(" ", strip=True) if update_element else None,
        "coverage_and_use_notice": statement.get_text(" ", strip=True) if statement else None,
        "robots": robots,
    }


def build_label_value_map(options: Iterable[SourceOption]) -> dict[str, str]:
    grouped: dict[str, list[str]] = {}
    for option in options:
        if option.value != "0" and option.label:
            grouped.setdefault(option.label, []).append(option.value)
    return {label: values[0] for label, values in grouped.items() if len(values) == 1}


def build_payload(
    soup: BeautifulSoup,
    *,
    target_range: DateRange,
    category: SourceOption,
    dispute_filter: SourceOption,
) -> dict[str, str]:
    payload = hidden_payload(soup)
    payload.update(
        {
            FIELD_DECISION_CATEGORY: category.value,
            FIELD_PAGE_SIZE: str(VISIBLE_LIMIT),
            FIELD_DECISION_RESULT: "0",
            FIELD_RESULT_NAME: "全部",
            FIELD_INDUSTRY: "I01",
            FIELD_INDUSTRY_SUBCATEGORY: "001",
            FIELD_DISPUTE_TYPE: dispute_filter.value,
            FIELD_CASE_YEAR: "",
            FIELD_CASE_WORD: selected_option_value(soup, "cph_content_dll_BCase", "評"),
            FIELD_CASE_NUMBER: "",
            FIELD_CONTENT: "",
            FIELD_START_YEAR: str(gregorian_to_roc(target_range.start.year)),
            FIELD_START_MONTH: str(target_range.start.month),
            FIELD_START_DAY: str(target_range.start.day),
            FIELD_END_YEAR: str(gregorian_to_roc(target_range.end.year)),
            FIELD_END_MONTH: str(target_range.end.month),
            FIELD_END_DAY: str(target_range.end.day),
            FIELD_INTERNAL_START_DATE: "",
            FIELD_INTERNAL_END_DATE: "",
            FIELD_SUBMIT: input_value_by_id(soup, "cph_content_btn_submit", "送出查詢"),
            FIELD_ORDER_BY: "1",
            FIELD_SORT: "1",
            FIELD_CURRENT_PAGE: "1",
            FIELD_RECORD_COUNT: "1",
            FIELD_PAGE_COUNT: "1",
        }
    )
    return payload


def parse_int(value: str | None) -> int | None:
    if value is None:
        return None
    stripped = value.strip()
    return int(stripped) if stripped.isdigit() else None


def field_value(soup: BeautifulSoup, name: str) -> str | None:
    element = soup.select_one(f'input[name="{name}"]')
    if not isinstance(element, Tag):
        return None
    value = element.get("value")
    return str(value) if value is not None else None


def detect_batch_status(soup: BeautifulSoup) -> dict[str, Any]:
    over_limit = soup.select_one("#cph_content_result_msg.results-msg")
    no_results = soup.select_one("#cph_content_noShow.results-msg")
    record_count = parse_int(field_value(soup, FIELD_RECORD_COUNT))
    page_count = parse_int(field_value(soup, FIELD_PAGE_COUNT))
    if isinstance(over_limit, Tag):
        message = over_limit.get_text(" ", strip=True)
        numbers = [int(value) for value in re.findall(r"\d+", message)]
        if not numbers:
            return {
                "status": "failed_over_limit_message_parse",
                "message": message,
                "visible_limit": VISIBLE_LIMIT,
                "result_count_reported": record_count,
                "page_count_reported": page_count,
                "records_created": 0,
            }
        return {
            "status": "needs_split",
            "message": message,
            "visible_limit": numbers[0],
            "result_count_reported": numbers[-1] if len(numbers) > 1 else record_count,
            "page_count_reported": page_count,
            "records_created": 0,
        }
    if isinstance(no_results, Tag):
        return {
            "status": "no_results",
            "message": no_results.get_text(" ", strip=True),
            "visible_limit": VISIBLE_LIMIT,
            "result_count_reported": 0,
            "page_count_reported": page_count,
            "records_created": 0,
        }
    return {
        "status": "ok",
        "message": None,
        "visible_limit": VISIBLE_LIMIT,
        "result_count_reported": record_count,
        "page_count_reported": page_count,
        "records_created": 0,
    }


def normalize_pdf_link(href: str) -> tuple[str, str | None]:
    absolute = urljoin(BASE_URL, href.strip())
    parsed = urlparse(absolute)
    query = parse_qs(parsed.query, keep_blank_values=True)
    article_values = query.get("article")
    article = article_values[0].strip() if article_values else None
    if article is not None:
        query["article"] = [article]
        absolute = urlunparse(parsed._replace(query=urlencode(query, doseq=True)))
    return absolute, article


def next_summary_text(row: Tag) -> str | None:
    sibling = row.find_next_sibling("tr")
    if not isinstance(sibling, Tag) or "summary" not in (sibling.get("class") or []):
        return None
    text = sibling.get_text(" ", strip=True)
    return text or None


WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


def safe_path_component(value: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip().rstrip(".")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return "unknown"
    if cleaned.upper() in WINDOWS_RESERVED_NAMES:
        return f"_{cleaned}"
    return cleaned


def safe_filename(value: str) -> str:
    return safe_path_component(value)


def planned_local_files(
    *,
    case_number: str,
    roc_year: int,
    category_label: str,
    dispute_type_label: str,
    pdf_root: Path,
    record_id: str | None = None,
) -> dict[str, str | None]:
    stem = safe_filename(case_number)
    if record_id is not None:
        stem += '--' + safe_filename(record_id)
    category_directory = safe_path_component(category_label)
    dispute_directory = safe_path_component(dispute_type_label)
    return {
        "pdf_path": None,
        "planned_pdf_path": str(
            pdf_root
            / f"roc{roc_year}"
            / category_directory
            / dispute_directory
            / f"{stem}.pdf"
        ),
    }


def batch_key(target_range: DateRange, category: SourceOption, dispute_filter: SourceOption) -> str:
    return "|".join(
        [category.value, target_range.start.isoformat(), target_range.end.isoformat(), dispute_filter.value]
    )


def make_batch_context(
    *,
    target_range: DateRange,
    category: SourceOption,
    dispute_filter: SourceOption,
    split_reason: str,
) -> dict[str, Any]:
    return {
        "batch_key": batch_key(target_range, category, dispute_filter),
        "roc_year": gregorian_to_roc(target_range.start.year),
        "date_format": "ROC_SPLIT_FIELDS",
        "date_from": roc_date_object(target_range.start),
        "date_to": roc_date_object(target_range.end),
        "date_from_label": roc_label(target_range.start),
        "date_to_label": roc_label(target_range.end),
        "decision_category_filter": {"value": category.value, "label": category.label},
        "dispute_type_filter": {
            "value": dispute_filter.value if dispute_filter.value != "0" else None,
            "label": dispute_filter.label if dispute_filter.value != "0" else None,
        },
        "split_reason": split_reason,
    }


def parse_records(
    soup: BeautifulSoup,
    *,
    category: SourceOption,
    query_context: dict[str, Any],
    batch_context: dict[str, Any],
    crawled_at: str,
    dispute_filter: SourceOption,
    dispute_label_values: dict[str, str],
    pdf_root: Path,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    roc_year = batch_context["roc_year"]
    for row in soup.select("#cph_content_PnShowResult tr"):
        if not isinstance(row, Tag) or "summary" in (row.get("class") or []):
            continue
        cells = row.select(":scope > td")
        if len(cells) < 5:
            continue
        link = cells[2].select_one("a[href]")
        if not isinstance(link, Tag):
            continue
        source_category_label = cells[1].get_text(" ", strip=True)
        if source_category_label != category.label:
            raise CrawlerError(
                f"Returned category {source_category_label!r} did not match filter {category.label!r}."
            )
        dispute_label = cells[4].get_text(" ", strip=True)
        if dispute_filter.value != "0" and dispute_label != dispute_filter.label:
            raise CrawlerError(
                f"Returned dispute type {dispute_label!r} did not match filter {dispute_filter.label!r}."
            )
        case_number = link.get_text(" ", strip=True)
        pdf_url, article = normalize_pdf_link(str(link.get("href") or ""))
        if not article:
            raise CrawlerError(f"Missing article id for case {case_number!r}: {pdf_url}")
        records.append(
            {
                "record_id": article,
                "case_number": case_number,
                "decision_category": {"value": category.value, "label": source_category_label},
                "decision_result": query_context["decision_result"],
                "decision_date": cells[3].get_text(" ", strip=True),
                "industry": query_context["industry"],
                "industry_subcategory": query_context["industry_subcategory"],
                "dispute_type": {
                    "value": dispute_filter.value
                    if dispute_filter.value != "0"
                    else dispute_label_values.get(dispute_label),
                    "label": dispute_label,
                },
                "source": {
                    "result_url": BASE_URL,
                    "pdf_url": pdf_url,
                    "download_article": article,
                },
                "result_row": {
                    "row_index": parse_int(cells[0].get_text(" ", strip=True)),
                    "keyword_context": next_summary_text(row),
                },
                "crawl_batch": batch_context,
                "local_files": planned_local_files(
                    case_number=case_number,
                    roc_year=roc_year,
                    category_label=category.label,
                    dispute_type_label=dispute_label,
                    pdf_root=pdf_root,
                    record_id=article,
                ),
                "crawl": {
                    "crawled_at": crawled_at,
                    "status": "metadata_ok",
                    "error": None,
                    "parser_version": PARSER_VERSION,
                },
            }
        )
    return records


def date_range_chunks(target_range: DateRange, chunk_days: int) -> list[DateRange]:
    if chunk_days <= 0:
        raise ValueError("chunk_days must be positive")
    chunks: list[DateRange] = []
    current = target_range.start
    while current <= target_range.end:
        chunk_end = min(current + timedelta(days=chunk_days - 1), target_range.end)
        chunks.append(DateRange(current, chunk_end))
        current = chunk_end + timedelta(days=1)
    return chunks


def month_ranges(start: date, end: date) -> list[DateRange]:
    ranges: list[DateRange] = []
    current = date(start.year, start.month, 1)
    while current <= end:
        last_day = calendar.monthrange(current.year, current.month)[1]
        ranges.append(
            DateRange(max(current, start), min(date(current.year, current.month, last_day), end))
        )
        current = date(current.year + (current.month == 12), (current.month % 12) + 1, 1)
    return ranges


def query_batch(
    *,
    client: PoliteSession,
    checkpoint: CheckpointStore,
    query_context: dict[str, Any],
    target_range: DateRange,
    category: SourceOption,
    dispute_filter: SourceOption,
    split_reason: str,
    dispute_label_values: dict[str, str],
    pdf_root: Path,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    key = batch_key(target_range, category, dispute_filter)
    cached = checkpoint.get(key)
    if cached is not None:
        # 舊checkpoint路徑不可悄悄蓋過本次指定的儲存根。
        for record in cached[0]:
            planned=(record.get('local_files') or {}).get('planned_pdf_path')
            if not planned or not Path(planned).resolve().is_relative_to(pdf_root.resolve()):
                raise CrawlerError('checkpoint 儲存根與本次pdf_root不符；請使用 --no-resume')
        return cached
    soup = fetch_soup(client)
    payload = build_payload(
        soup, target_range=target_range, category=category, dispute_filter=dispute_filter
    )
    result_soup = post_search(client, payload)
    status = detect_batch_status(result_soup)
    batch = make_batch_context(
        target_range=target_range,
        category=category,
        dispute_filter=dispute_filter,
        split_reason=split_reason,
    ) | status
    records: list[dict[str, Any]] = []
    if status["status"] not in {"needs_split", "failed_over_limit_message_parse"}:
        records = parse_records(
            result_soup,
            category=category,
            query_context=query_context,
            batch_context=make_batch_context(
                target_range=target_range,
                category=category,
                dispute_filter=dispute_filter,
                split_reason=split_reason,
            ),
            crawled_at=now_iso(),
            dispute_filter=dispute_filter,
            dispute_label_values=dispute_label_values,
            pdf_root=pdf_root,
        )
    if status["status"] == "ok" and status["result_count_reported"] is not None:
        if len(records) != status["result_count_reported"]:
            batch["status"] = "partial"
            batch["message"] = (
                f"Parsed {len(records)} records but source reported "
                f"{status['result_count_reported']} records."
            )
    batch["records_created"] = len(records)
    batch["from_checkpoint"] = False
    checkpoint.put(key, records, batch)
    return records, batch


def terminal_batches_are_complete(batches: Iterable[dict[str, Any]]) -> bool:
    for batch in batches:
        status = batch.get("status")
        if status == "needs_split":
            if not batch.get("resolved_by_children"):
                return False
        elif status not in {"ok", "no_results"}:
            return False
    return True


def collect_batches(
    *,
    client: PoliteSession,
    checkpoint: CheckpointStore,
    query_context: dict[str, Any],
    target_range: DateRange,
    category: SourceOption,
    dispute_filter: SourceOption,
    split_reason: str,
    dispute_split_options: list[SourceOption],
    dispute_label_values: dict[str, str],
    pdf_root: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    try:
        records, batch = query_batch(
            client=client,
            checkpoint=checkpoint,
            query_context=query_context,
            target_range=target_range,
            category=category,
            dispute_filter=dispute_filter,
            split_reason=split_reason,
            dispute_label_values=dispute_label_values,
            pdf_root=pdf_root,
        )
    except Exception as error:
        failed_batch = make_batch_context(
            target_range=target_range,
            category=category,
            dispute_filter=dispute_filter,
            split_reason=split_reason,
        ) | {
            "status": "request_or_parse_failed",
            "message": repr(error),
            "result_count_reported": None,
            "records_created": 0,
            "from_checkpoint": False,
        }
        return [], [failed_batch]

    if batch["status"] != "needs_split":
        return records, [batch]

    child_jobs: list[tuple[DateRange, SourceOption, str]] = []
    if target_range.day_count > 7:
        child_jobs = [
            (child_range, dispute_filter, "parent_range_exceeded_visible_limit")
            for child_range in date_range_chunks(target_range, 7)
        ]
    elif dispute_filter.value == "0":
        child_jobs = [
            (target_range, child_filter, "week_exceeded_limit_dispute_type_split")
            for child_filter in dispute_split_options
        ]
    elif target_range.day_count > 1:
        child_jobs = [
            (child_range, dispute_filter, "dispute_batch_exceeded_limit_daily_split")
            for child_range in date_range_chunks(target_range, 1)
        ]
    else:
        batch["status"] = "failed_needs_manual_split"
        batch["message"] = "A single-day, single-dispute batch exceeded the visible limit."
        return [], [batch]

    all_records: list[dict[str, Any]] = []
    child_batches: list[dict[str, Any]] = []
    for child_range, child_filter, child_reason in child_jobs:
        records_for_child, batches_for_child = collect_batches(
            client=client,
            checkpoint=checkpoint,
            query_context=query_context,
            target_range=child_range,
            category=category,
            dispute_filter=child_filter,
            split_reason=child_reason,
            dispute_split_options=dispute_split_options,
            dispute_label_values=dispute_label_values,
            pdf_root=pdf_root,
        )
        all_records.extend(records_for_child)
        child_batches.extend(batches_for_child)
    batch["resolved_by_children"] = terminal_batches_are_complete(child_batches)
    return all_records, [batch, *child_batches]


def dedupe_records(records: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    deduped: dict[str, dict[str, Any]] = {}
    duplicates = 0
    for record in records:
        key = str(record.get("record_id") or "")
        if not key:
            source = record.get("source") or {}
            key = "|".join(
                [
                    str((record.get("decision_category") or {}).get("value") or ""),
                    str(record.get("case_number") or ""),
                    str(source.get("pdf_url") or ""),
                ]
            )
        if key in deduped:
            duplicates += 1
            continue
        deduped[key] = record
    return sorted(
        deduped.values(),
        key=lambda item: (
            str((item.get("decision_category") or {}).get("value") or ""),
            str(item.get("decision_date") or ""),
            str(item.get("case_number") or ""),
        ),
    ), duplicates


def has_suspicious_text(value: str) -> bool:
    return "\ufffd" in value or any("\u0400" <= char <= "\u04ff" for char in value)


def expected_leaf_record_count(batches: Iterable[dict[str, Any]]) -> int:
    return sum(
        int(batch.get("result_count_reported") or 0)
        for batch in batches
        if batch.get("status") == "ok"
    )


def validate_metadata(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    records = data.get("records")
    if not isinstance(records, list):
        return ["Top-level records must be a list."]
    seen_ids: set[str] = set()
    for index, record in enumerate(records, start=1):
        prefix = f"record {index}"
        for field_name in ("record_id", "case_number", "decision_date"):
            if not record.get(field_name):
                errors.append(f"{prefix}: missing {field_name}")
        record_id = str(record.get("record_id") or "")
        if record_id in seen_ids:
            errors.append(f"{prefix}: duplicate record_id {record_id}")
        seen_ids.add(record_id)
        for field_name in ("case_number", "decision_date"):
            value = str(record.get(field_name) or "")
            if has_suspicious_text(value):
                errors.append(f"{prefix}: suspicious text in {field_name}: {value!r}")
        category = record.get("decision_category") or {}
        if category.get("value") not in EXPECTED_CATEGORY_LABELS:
            errors.append(f"{prefix}: unexpected decision category {category!r}")
        dispute = record.get("dispute_type") or {}
        if not dispute.get("label"):
            errors.append(f"{prefix}: missing dispute_type.label")
        elif has_suspicious_text(str(dispute["label"])):
            errors.append(f"{prefix}: suspicious dispute_type.label {dispute['label']!r}")
        source = record.get("source") or {}
        pdf_url = str(source.get("pdf_url") or "")
        if not pdf_url.startswith(urljoin(BASE_URL, "download.aspx")):
            errors.append(f"{prefix}: unexpected source.pdf_url {pdf_url!r}")
        if not source.get("download_article"):
            errors.append(f"{prefix}: missing source.download_article")
        local_files = record.get("local_files") or {}
        if not local_files.get("planned_pdf_path"):
            errors.append(f"{prefix}: missing local_files.planned_pdf_path")

    batches = data.get("batches") or []
    for batch in batches:
        status = batch.get("status")
        key = batch.get("batch_key", "<unknown>")
        if status == "needs_split" and not batch.get("resolved_by_children"):
            errors.append(f"batch {key}: unresolved over-limit batch")
        elif status not in {"ok", "no_results", "needs_split"}:
            errors.append(f"batch {key}: unresolved status {status!r}")
    validation = data.get("validation") or {}
    if validation.get("raw_record_count") != validation.get("expected_records_from_leaf_batches"):
        errors.append(
            "Raw record count does not reconcile with the source-reported leaf batch counts: "
            f"raw={validation.get('raw_record_count')}, "
            f"expected={validation.get('expected_records_from_leaf_batches')}"
        )
    return errors


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_pdf(path: Path) -> bool:
    if not path.exists() or path.stat().st_size <= 4:
        return False
    with path.open("rb") as stream:
        return stream.read(5) == b"%PDF-"


def download_pdf(
    *,
    client: PoliteSession,
    record: dict[str, Any],
    overwrite: bool,
) -> dict[str, Any]:
    source = record.get("source") or {}
    local_files = record.get("local_files") or {}
    url = str(source.get("pdf_url") or "")
    path = Path(str(local_files.get("planned_pdf_path") or ""))
    if not url or not str(path):
        raise CrawlerError(f"Missing PDF URL or path for {record.get('case_number')!r}")
    if path.exists() and not overwrite:
        if not is_pdf(path):
            raise CrawlerError(f"Existing file is not a valid PDF: {path}")
        return {
            "status": "skipped_existing",
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "content_type": None,
            "downloaded_at": None,
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    try:
        response = client.request(
            "GET",
            url,
            timeout=90,
            stream=True,
            headers={"Accept": "application/pdf,text/html;q=0.5,*/*;q=0.2"},
        )
        digest = hashlib.sha256()
        byte_count = 0
        with temporary.open("wb") as stream:
            for chunk in response.iter_content(chunk_size=1024 * 128):
                if chunk:
                    stream.write(chunk)
                    digest.update(chunk)
                    byte_count += len(chunk)
        if not is_pdf(temporary):
            raise CrawlerError(
                f"Download is not a PDF: content-type={response.headers.get('content-type')!r}, url={url}"
            )
        if path.exists() and sha256_file(path)!=digest.hexdigest():
            # 重下載是新版本，不覆寫既有原始bytes。
            prior={'path':str(path),'sha256':sha256_file(path)}
            if prior not in record.setdefault('file_versions',[]):record['file_versions'].append(prior)
            path=path.with_name(path.stem+'--'+digest.hexdigest()+path.suffix)
            record['local_files']['planned_pdf_path']=str(path)
        if path.exists():
            if sha256_file(path)!=digest.hexdigest():raise CrawlerError('PDF版本目的檔衝突')
        else:
            temporary.replace(path)
        return {
            "status": "downloaded",
            "bytes": byte_count,
            "sha256": digest.hexdigest(),
            "content_type": response.headers.get("content-type"),
            "downloaded_at": now_iso(),
        }
    finally:
        if temporary.exists():
            temporary.unlink()


def download_all_pdfs(
    *,
    client: PoliteSession,
    data: dict[str, Any],
    metadata_path: Path,
    overwrite: bool,
    progress_every: int,
    repair_record_ids: set[str] | None = None,
    progress_callback=None,
) -> dict[str, Any]:
    records = data["records"]
    destinations={}
    for record in records:
        planned=(record.get('local_files') or {}).get('planned_pdf_path')
        if not planned:raise CrawlerError('缺少PDF目的路徑')
        dest=str(Path(planned).resolve()).casefold()
        rid=str(record.get('record_id'))
        if dest in destinations and destinations[dest]!=rid:
            raise CrawlerError('PDF destination collision：不同record_id指向同一檔案')
        destinations[dest]=rid
    repair_record_ids = repair_record_ids or set()
    successes = 0
    failures: list[dict[str, Any]] = []
    for index, record in enumerate(records, start=1):
        try:
            info = download_pdf(
                client=client,
                record=record,
                overwrite=overwrite or str(record.get("record_id")) in repair_record_ids,
            )
            planned = str((record.get("local_files") or {})["planned_pdf_path"])
            record["local_files"]["pdf_path"] = planned
            record["pdf_download"] = info | {"error": None}
            record["crawl"]["status"] = "ok"
            successes += 1
        except Exception as error:
            message = repr(error)
            record["pdf_download"] = {
                "status": "error",
                "bytes": 0,
                "sha256": None,
                "content_type": None,
                "downloaded_at": None,
                "error": message,
            }
            record["crawl"]["status"] = "pdf_download_error"
            record["crawl"]["error"] = message
            failures.append(
                {
                    "record_id": record.get("record_id"),
                    "case_number": record.get("case_number"),
                    "error": message,
                }
            )
        if progress_callback:
            progress_callback(downloads_processed=index, download_failures=len(failures))
        if progress_every and (index % progress_every == 0 or index == len(records)):
            print(f"PDF progress: {index}/{len(records)}; failures={len(failures)}", flush=True)
            save_json_atomic(metadata_path, data)
    return {
        "record_count": len(records),
        "success_count": successes,
        "failure_count": len(failures),
        "failures": failures,
        "completed_at": now_iso(),
    }


def validate_pdf_files(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for record in data.get("records", []):
        label = record.get("case_number") or record.get("record_id")
        value = (record.get("local_files") or {}).get("pdf_path")
        if not value:
            errors.append(f"{label}: missing local_files.pdf_path")
            continue
        path = Path(str(value))
        if not is_pdf(path):
            errors.append(f"{label}: missing or invalid PDF: {path}")
    return errors


def sample_document_evidence(data: dict[str, Any], per_category: int = 3) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for category_value in EXPECTED_CATEGORY_LABELS:
        category_records = [
            record
            for record in data.get("records", [])
            if (record.get("decision_category") or {}).get("value") == category_value
        ]
        if not category_records:
            continue
        indexes = sorted({0, len(category_records) // 2, len(category_records) - 1})[:per_category]
        for index in indexes:
            record = category_records[index]
            path_value = (record.get("local_files") or {}).get("pdf_path")
            path = Path(str(path_value)) if path_value else None
            samples.append(
                {
                    "record_id": record.get("record_id"),
                    "case_number": record.get("case_number"),
                    "decision_category": record.get("decision_category"),
                    "source_pdf_url": (record.get("source") or {}).get("pdf_url"),
                    "local_pdf_path": str(path) if path else None,
                    "pdf_magic_valid": bool(path and is_pdf(path)),
                    "bytes": path.stat().st_size if path and path.exists() else None,
                    "sha256": sha256_file(path) if path and is_pdf(path) else None,
                }
            )
    return samples


def save_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def resolve_category_values(document_types: str) -> list[str]:
    if document_types == "all":
        return [DECISION_CATEGORIES["inadmissible"], DECISION_CATEGORIES["decision"]]
    return [DECISION_CATEGORIES[document_types]]


def run_scope_preflight(
    args: argparse.Namespace, *, start: date, end: date
) -> dict[str, Any]:
    if (
        args.industry_value != DEFAULT_INDUSTRY_VALUE
        or args.subcategory_value != DEFAULT_SUBCATEGORY_VALUE
    ):
        raise CrawlerError(
            "目前實作只支援保險業（I01）／人壽保險（001）；"
            "產業與子分類仍會納入重疊檢核鍵，但尚未開放跨產業爬取。"
        )
    requested = RequestedScope(
        roc_year=args.roc_year,
        start=start,
        end=end,
        category_values=tuple(resolve_category_values(args.document_types)),
        industry_value=args.industry_value,
        subcategory_value=args.subcategory_value,
    )
    metadata_dir = args.output_root / "metadata"
    build_collection_registry(
        metadata_dir=metadata_dir,
        registry_path=args.registry,
        project_root=Path.cwd(),
    )
    audit = audit_requested_scope(
        metadata_dir=metadata_dir,
        requested=requested,
        project_root=Path.cwd(),
    )
    args.repair_record_ids = set(audit.pop("_invalid_record_ids", []))
    if audit["has_overlap"]:
        categories = ", ".join(requested.category_values)
        print(
            (
                "已偵測到先前蒐集範圍重疊："
                f"民國 {requested.roc_year} 年、產業 {requested.industry_value}/"
                f"{requested.subcategory_value}、案件類型 {categories}；"
                f"既有有效 PDF {audit['valid_existing_pdf_count']} 份，"
                f"缺少或無效 {audit['missing_or_invalid_pdf_count']} 份。"
            ),
            flush=True,
        )
    action = resolve_overlap_action(
        policy=args.overlap_policy,
        audit=audit,
        interactive=sys.stdin.isatty(),
    )
    audit["overlap_policy"] = args.overlap_policy
    audit["selected_action"] = action
    if action == "abort":
        raise ScopeOverlapAbort(
            "已中止，未連線或下載。若要重新查詢網站並只補新增/缺少文件，請加上 "
            "--overlap-policy missing-only；若確定要重抓全部 PDF，請加上 "
            "--overlap-policy redownload。"
        )
    if action == "missing-only":
        # 不使用舊 checkpoint，才能發現網站後續新增的文件；既有有效 PDF 由下載器跳過。
        args.resume = False
        args.overwrite = False
    elif action == "redownload":
        args.resume = False
        args.overwrite = True
    return audit


def crawl(args: argparse.Namespace, *, progress_callback=None) -> dict[str, Any]:
    """API與CLI共同入口，同資料根目錄一次只允許一個寫入者。"""
    root=args.output_root.resolve()
    if args.pdf_root.resolve()!=root/'pdfs':
        raise CrawlerError('pdf_root須為output_root/pdfs，禁止跨資料根寫入以免繞過鎖')
    for name in ('output','checkpoint','validation_report','registry'):
        path=getattr(args,name,None)
        if path is not None and Path(path).resolve().parent!=root/'metadata':
            raise CrawlerError(f'{name}須位於output_root/metadata，禁止跨根寫入')
    with CrawlerLock(args.output_root):
        last_progress = {}
        def forward(value):
            last_progress.update(value)
            if progress_callback:
                progress_callback(dict(last_progress))
        data = _crawl_unlocked(args, progress_callback=forward)
        if not args.metadata_only:
            forward({"stage": "classifying"})
            from foi_rcode.integration import process_records
            data["classification"] = process_records(root, data.get("records", []))
        forward({"stage": "finished"})
        return data


def _crawl_unlocked(args: argparse.Namespace, *, progress_callback=None) -> dict[str, Any]:
    snapshot_collection(args.output,args.output_root)
    progress = dict(stage="preflight", query_batches_completed=0, records_discovered=0,
                    downloads_processed=0, downloads_total=None, download_failures=0)
    discovered = set()

    def emit(**changes):
        progress.update(changes)
        if progress_callback:
            progress_callback(dict(progress))

    def queried(records):
        discovered.update(str(r["record_id"]) for r in records)
        emit(query_batches_completed=progress["query_batches_completed"] + 1,
             records_discovered=len(discovered))

    emit()
    start = date(roc_to_gregorian(args.roc_year), args.start_month, args.start_day)
    end = date(roc_to_gregorian(args.roc_year), args.end_month, args.end_day)
    if start > end:
        raise CrawlerError("Start date must not be later than end date.")
    preflight = run_scope_preflight(args, start=start, end=end)
    client = PoliteSession(
        delay_seconds=args.delay_seconds,
        max_retries=args.max_retries,
        backoff_seconds=args.backoff_seconds,
    )
    initial_soup = fetch_soup(client)
    validate_live_form(initial_soup)
    robots = inspect_robots(client)
    if robots.get("allowed") is False:
        raise CrawlerError("robots.txt disallows collection of the FOI ODS entry URL.")
    site_profile = extract_site_profile(initial_soup, robots)

    category_options = select_options_from_html(initial_soup, "cph_content_ddlTypeID")
    categories = [
        option_by_value(category_options, value)
        for value in resolve_category_values(args.document_types)
    ]
    for category in categories:
        expected_label = EXPECTED_CATEGORY_LABELS[category.value]
        if category.label != expected_label:
            raise CrawlerError(
                f"Live category label changed for {category.value}: {category.label!r}; "
                f"expected {expected_label!r}."
            )
    decision_result = option_by_value(
        select_options_from_html(initial_soup, "cph_content_ddl_ResultKind"), "0"
    )
    industry = option_by_value(
        select_options_from_html(initial_soup, "cph_content_ddlVerticals"), args.industry_value
    )
    subcategories = get_json_options(
        client, "ddlUse.aspx/GetSubVerticals", {"IndID": industry.value}
    )
    subcategory = option_by_value(subcategories, args.subcategory_value)
    if subcategory.label != "人壽保險":
        raise CrawlerError(f"Live subcategory 001 is not 人壽保險: {subcategory.label!r}")

    query_context: dict[str, Any] = {
        "roc_year": args.roc_year,
        "date_format": "ROC_SPLIT_FIELDS",
        "date_range": {"date_from": roc_date_object(start), "date_to": roc_date_object(end)},
        "decision_categories": [
            {"value": category.value, "label": category.label} for category in categories
        ],
        "decision_result": {"value": decision_result.value, "label": decision_result.label},
        "industry": {"value": industry.value, "label": industry.label},
        "industry_subcategory": {
            "parent_value": industry.value,
            "parent_label": industry.label,
            "value": subcategory.value,
            "label": subcategory.label,
        },
    }

    emit(stage="querying")
    checkpoint = CheckpointStore(args.checkpoint, resume=args.resume, on_batch=queried)
    all_records: list[dict[str, Any]] = []
    all_batches: list[dict[str, Any]] = []
    live_dispute_options: dict[str, list[dict[str, str]]] = {}
    for category in categories:
        raw_disputes = get_json_options(
            client,
            "ddlUse.aspx/GetControversyKind1",
            {
                "BType": category.value,
                "ResID": category.value,
                "ResSubID": "0",
                "IndID": industry.value,
                "IndSubID": subcategory.value,
            },
        )
        dispute_options = [
            option for option in raw_disputes if option.value != "0" and option.label
        ]
        if not dispute_options:
            raise CrawlerError(f"No live dispute-type options returned for category {category.label}.")
        live_dispute_options[category.value] = [
            {"value": option.value, "label": option.label} for option in dispute_options
        ]
        dispute_label_values = build_label_value_map(dispute_options)
        for month_range in month_ranges(start, end):
            records, batches = collect_batches(
                client=client,
                checkpoint=checkpoint,
                query_context=query_context,
                target_range=month_range,
                category=category,
                dispute_filter=SourceOption("0", "請選擇"),
                split_reason="month_query",
                dispute_split_options=dispute_options,
                dispute_label_values=dispute_label_values,
                pdf_root=args.pdf_root,
            )
            all_records.extend(records)
            all_batches.extend(batches)

    records, duplicate_count = dedupe_records(all_records)
    emit(records_discovered=len(records))
    expected_count = expected_leaf_record_count(all_batches)
    data: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "parser_version": PARSER_VERSION,
        "source": {
            "name": "Financial Ombudsman Institution ODS",
            "system_url": BASE_URL,
            "help_url": HELP_URL,
        },
        "site_profile": site_profile,
        "preflight": preflight,
        "scope": {
            "purpose": "Local, non-commercial research dataset for insurance dispute analysis.",
            "included": [
                f"ROC {args.roc_year} records within the requested decision-date range",
                "insurance industry / life insurance",
                *[category.label for category in categories],
            ],
            "excluded": [
                "Other industries and insurance subcategories",
                "Public republication of copyrighted full documents",
                "Records not yet published by the source site",
            ],
            "completeness_rule": (
                "Every terminal batch must be at or below the 100-record source limit; "
                "raw parsed counts must reconcile with source-reported leaf counts; "
                "all required fields and requested PDFs must validate."
            ),
            "deduplication_key": {
                "primary": "source.download_article (also stored as record_id)",
                "fallback": "decision_category.value + case_number + source.pdf_url",
            },
        },
        "query": query_context | {"live_dispute_type_options": live_dispute_options},
        "storage": {
            "metadata_path": str(args.output),
            "checkpoint_path": str(args.checkpoint),
            "validation_report_path": str(args.validation_report),
            "pdf_root": str(args.pdf_root),
            "pdf_layout": (
                "roc{year}/{decision_category.label}/"
                "{sanitized_dispute_type.label}/{case_number}[--{record_id}][--{sha256}].pdf"
            ),
            "pdf_download_requested": not args.metadata_only,
        },
        "records": records,
        "batches": all_batches,
        "validation": {
            "validated_at": now_iso(),
            "raw_record_count": len(all_records),
            "unique_record_count": len(records),
            "duplicate_record_count": duplicate_count,
            "expected_records_from_leaf_batches": expected_count,
            "metadata_errors": [],
            "pdf_errors": [],
            "complete": False,
        },
    }
    data["validation"]["metadata_errors"] = validate_metadata(data)
    save_json_atomic(args.output, data)

    if not args.metadata_only:
        emit(stage="downloading", downloads_total=len(records))
        data["pdf_collection"] = download_all_pdfs(
            client=client,
            data=data,
            metadata_path=args.output,
            overwrite=args.overwrite,
            progress_every=args.progress_every,
            repair_record_ids=args.repair_record_ids,
            progress_callback=emit,
        )
        emit(stage="validating")
        data["validation"]["pdf_errors"] = validate_pdf_files(data)
    else:
        emit(stage="validating")
    data["validation"]["sample_documents"] = sample_document_evidence(data)
    data["validation"]["complete"] = not (
        data["validation"]["metadata_errors"] or data["validation"]["pdf_errors"]
    )
    data["validation"]["scope_status"] = (
        "complete_for_currently_published_source_range"
        if data["validation"]["complete"]
        else "partial_or_failed"
    )
    save_json_atomic(args.output, data)
    report = {
        "generated_at": now_iso(),
        "metadata": str(args.output),
        "source_update_notice": site_profile.get("update_notice"),
        "source_coverage_and_use_notice": site_profile.get("coverage_and_use_notice"),
        "query": query_context,
        "record_counts_by_category": {
            category.label: sum(
                1
                for record in records
                if (record.get("decision_category") or {}).get("value") == category.value
            )
            for category in categories
        },
        "validation": data["validation"],
        "pdf_collection": data.get("pdf_collection"),
    }
    save_json_atomic(args.validation_report, report)
    build_collection_registry(
        metadata_dir=args.output_root / "metadata",
        registry_path=args.registry,
        project_root=Path.cwd(),
    )
    emit(stage="finished")
    return data


def default_paths(
    roc_year: int,
    output_root: Path,
    *,
    document_types: str = DEFAULT_DOCUMENT_TYPES,
    start_month: int = DEFAULT_START_MONTH,
    start_day: int = DEFAULT_START_DAY,
    end_month: int = DEFAULT_END_MONTH,
    end_day: int = DEFAULT_END_DAY,
) -> tuple[Path, Path, Path, Path]:
    metadata_dir = output_root / "metadata"
    type_stem = {
        "all": "all_decisions",
        "decision": "decision_documents",
        "inadmissible": "inadmissible_decisions",
    }[document_types]
    stem = f"foi_ods_life_roc{roc_year}_{type_stem}"
    if (start_month, start_day, end_month, end_day) != (1, 1, 12, 31):
        stem += f"_{start_month:02d}{start_day:02d}_{end_month:02d}{end_day:02d}"
    return (
        metadata_dir / f"{stem}.json",
        metadata_dir / f"{stem}.checkpoint.json",
        metadata_dir / f"{stem}.validation.json",
        output_root / "pdfs",
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Collect FOI ODS ROC-year life-insurance decision and inadmissibility documents, "
            "with resumable batching and completeness validation."
        )
    )
    parser.add_argument(
        "--roc-year",
        type=int,
        default=DEFAULT_ROC_YEAR,
        help=f"民國年度（預設：{DEFAULT_ROC_YEAR}）",
    )
    parser.add_argument("--start-month", type=int, default=DEFAULT_START_MONTH)
    parser.add_argument("--start-day", type=int, default=DEFAULT_START_DAY)
    parser.add_argument("--end-month", type=int, default=DEFAULT_END_MONTH)
    parser.add_argument("--end-day", type=int, default=DEFAULT_END_DAY)
    parser.add_argument(
        "--document-types",
        choices=("all", "decision", "inadmissible"),
        default=DEFAULT_DOCUMENT_TYPES,
        help="all=兩類、decision=評議決定書、inadmissible=不受理決定書",
    )
    parser.add_argument(
        "--industry-value",
        default=DEFAULT_INDUSTRY_VALUE,
        help="網站產業代碼；目前實作僅支援 I01（保險業）",
    )
    parser.add_argument(
        "--subcategory-value",
        default=DEFAULT_SUBCATEGORY_VALUE,
        help="網站產業子分類代碼；目前實作僅支援 001（人壽保險）",
    )
    parser.add_argument("--output-root", type=Path, default=default_data_root())
    parser.add_argument("--output", type=Path)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--validation-report", type=Path)
    parser.add_argument("--pdf-root", type=Path)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--metadata-only", action="store_true")
    parser.add_argument("--delay-seconds", type=float, default=0.5)
    parser.add_argument("--max-retries", type=int, default=3)
    parser.add_argument("--backoff-seconds", type=float, default=1.0)
    parser.add_argument("--progress-every", type=int, default=25)
    parser.add_argument(
        "--overlap-policy",
        choices=("ask", "missing-only", "abort", "redownload"),
        default=DEFAULT_OVERLAP_POLICY,
        help=(
            "重疊範圍處理：ask=互動詢問、missing-only=重查來源但只補缺、"
            "abort=中止、redownload=全部重抓"
        ),
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="相容舊指令；等同 --overlap-policy redownload",
    )
    parser.add_argument("--no-resume", dest="resume", action="store_false")
    parser.set_defaults(resume=True)
    args = parser.parse_args(argv)
    if args.overwrite:
        if args.overlap_policy not in {"ask", "redownload"}:
            parser.error("--overwrite 不可與 missing-only 或 abort 同時使用")
        args.overlap_policy = "redownload"
    output, checkpoint, report, pdf_root = default_paths(
        args.roc_year,
        args.output_root,
        document_types=args.document_types,
        start_month=args.start_month,
        start_day=args.start_day,
        end_month=args.end_month,
        end_day=args.end_day,
    )
    args.output = args.output or output
    args.checkpoint = args.checkpoint or checkpoint
    args.validation_report = args.validation_report or report
    args.pdf_root = args.pdf_root or pdf_root
    args.registry = args.registry or args.output_root / "metadata" / "collection_registry.json"
    return args


def main() -> None:
    args = parse_args()
    try:
        data = crawl(args)
    except ScopeOverlapAbort as exc:
        print(str(exc), file=sys.stderr, flush=True)
        raise SystemExit(2) from exc
    print(
        json.dumps(
            {
                "metadata": str(args.output),
                "validation_report": str(args.validation_report),
                "unique_records": data["validation"]["unique_record_count"],
                "duplicates_removed": data["validation"]["duplicate_record_count"],
                "metadata_errors": len(data["validation"]["metadata_errors"]),
                "pdf_errors": len(data["validation"]["pdf_errors"]),
                "complete": data["validation"]["complete"],
                "scope_status": data["validation"]["scope_status"],
                "overlap_action": data["preflight"]["selected_action"],
                "collection_registry": str(args.registry),
                "classification": data.get("classification"),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
