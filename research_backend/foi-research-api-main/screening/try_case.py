r"""手動試跑 —— 改下面的「測試資料」區，然後執行這支檔案。

    .\.venv\Scripts\python.exe try_case.py

這不是自動化測試（那些在 tests/），只是一個把任意一組填答丟進引擎、
把十一碼結果完整印出來的入口。改壞了也不影響套件。
"""

from __future__ import annotations

import sys
import unicodedata
from datetime import date

from foi_screening import (
    ApplicationFacts,
    ApplicationReadiness,
    DisputeCategory,
    PriorEvaluation,
    Proceeding,
    ProceedingKind,
    ProceedingStatus,
    ScreeningReport,
    SubmissionMethod,
    screen,
)

# ══════════════════════════════════════════════════════════════════
#  測試資料 —— 改這裡
# ══════════════════════════════════════════════════════════════════
#
#  任何欄位填 None 代表「使用者沒填」，該規則會回 ⚪ 資料不足。
#  不要用 False 代替 None，兩者意思不同。
#
#  PriorEvaluation：NONE 未曾申請 / PENDING 尚無結果
#                   ACCEPTED 評議成立 / REJECTED 評議不成立
#
#  ProceedingKind：COURT_JUDGMENT 法院判決 / MEDIATION_FOI 調處
#                  EVALUATION 評議 / SETTLEMENT 和解
#                  MEDIATION_OTHER 調解 / ARBITRATION 仲裁
#  ProceedingStatus：PENDING 進行中 / CONCLUDED 已成立 / FAILED 不成立
#  SubmissionMethod：PAPER 紙本 / ONLINE 線上
#  DisputeCategory：DEBT_NEGOTIATION 債務協商 / INVESTMENT_PERFORMANCE 投資表現
#                   CREDIT_RATING 信用評等 / PRICING_POLICY 定價政策
#                   NONE_OF_THESE 以上皆非

FACTS = ApplicationFacts(
    # F10 預計提出評議申請日
    application_date=date(2024, 4, 1),
    # F07 是否已向金融服務業提出申訴
    has_complained=True,
    # F08 申訴提出日
    complaint_date=date(2024, 1, 1),
    # F09 業者是否已回覆申訴處理結果
    business_replied=True,
    # F09 收受處理結果之日
    reply_received_date=date(2024, 3, 1),
    # F11 曾否依本法申請過評議
    prior_evaluation=PriorEvaluation.NONE,
    # F12 其他爭議處理程序；都沒有就填 ()
    proceedings=(
        Proceeding(
            kind=ProceedingKind.MEDIATION_OTHER,
            status=ProceedingStatus.FAILED,
            date=date(2024, 3, 1),
        ),
    ),
    # F17–F21 申請書齊備情形（R01-1）。整段改成 None 代表還沒開始準備。
    readiness=ApplicationReadiness(
        submission_method=SubmissionMethod.ONLINE,
        has_legal_representative=False,
        legal_rep_applying_alone=None,
        has_appointed_agent=False,
        respondent_count=None,            # 僅紙本送件需填
        has_application_form=True,
        has_claim_stated=True,
        has_facts_and_reasons=True,
        is_signed=True,
        has_id_copy=True,
        has_legal_rep_proof=None,         # 僅有法定代理人時適用
        has_other_party_consent=None,     # 僅法定代理人單方申請時適用
        has_power_of_attorney=None,       # 僅有委任代理人時適用
        has_copies_for_respondents=None,  # 僅紙本送件時適用
    ),
    # F22 爭議標的類別（R09-1）
    dispute_category=DisputeCategory.NONE_OF_THESE,
)

# ══════════════════════════════════════════════════════════════════
#  以下不用改
# ══════════════════════════════════════════════════════════════════

RULE = "─" * 70


def _pad(text: str, width: int) -> str:
    """靠左補空白至 `width` 個半形位。

    中文為全形，佔兩個位；用 len() 對齊會歪掉。
    """
    used = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)
    return text + " " * max(width - used, 0)


def _fix_console_encoding() -> None:
    """Windows 終端機預設 cp950，印不出 🔴🟢⚪，先切成 UTF-8。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def print_facts(facts: ApplicationFacts) -> None:
    print(RULE)
    print("輸入的填答")
    print(RULE)
    labels = {
        "application_date": "F10 預計申請日",
        "has_complained": "F07 是否已申訴",
        "complaint_date": "F08 申訴提出日",
        "business_replied": "F09 業者是否已回覆",
        "reply_received_date": "F09 收受處理結果之日",
        "prior_evaluation": "F11 曾否申請過評議",
        "proceedings": "F12 其他爭議處理程序",
        "readiness": "F17–F21 申請書齊備情形",
        "dispute_category": "F22 爭議標的類別",
    }
    for field, label in labels.items():
        value = getattr(facts, field)
        if value is None:
            shown = "（未填）"
        elif field == "proceedings":
            shown = (
                "（無）"
                if not value
                else "、".join(
                    f"{p.kind.value}／{p.status.value}"
                    + (f"／{p.date.isoformat()}" if p.date else "")
                    for p in value
                )
            )
        elif isinstance(value, ApplicationReadiness):
            shown = "（已填，詳見逐款判定）"
        elif isinstance(value, DisputeCategory):
            shown = value.value
        elif isinstance(value, PriorEvaluation):
            shown = value.value
        elif isinstance(value, bool):
            shown = "是" if value else "否"
        else:
            shown = str(value)
        print(f"  {_pad(label, 26)}{shown}")
    print()


def print_report(report: ScreeningReport) -> None:
    print(RULE)
    print("逐款判定")
    print(RULE)
    for result in report.results:
        print(f"{result.icon} {result.code} {result.name}：{result.verdict.value}")
        print(f"     理由　{result.reason}")
        if result.remedy:
            print(f"     補救　{result.remedy}")
        if result.self_declared:
            print("     ⚠️ 　本項僅憑填答，本工具無從查證")
        if result.correctable:
            print("     ℹ️ 　依 §24 II 但書，本款情形可以補正")
        for key, value in result.computed.items():
            if value:
                print(f"     {key}＝{value}")
        print(f"     依據　{'、'.join(result.legal_basis)}")
        print()

    print(RULE)
    print("總結")
    print(RULE)
    print(report.summary_text)


if __name__ == "__main__":
    _fix_console_encoding()
    print_facts(FACTS)
    print_report(screen(FACTS))
