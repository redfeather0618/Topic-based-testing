"""純函式決策；既有人工檢核優先，不以自動結果覆蓋人工資料。"""
# 維護者於2026-11-26核准事件保留／留空選值政策，歷史輸出仍保留。
DATE_HOLDS = set()


def action(case, code, prior, *, prior_valid, case_ready, document_number,
           human_case_source=False):
    if not case_ready:
        return 'hold_case'
    human = prior and prior.get('result_source') == 'human_existing'
    if human:
        if not human_case_source or prior.get('case_id') != case.get('case_id'):
            return 'hold_human_scope'
        if prior.get('existing_annotation_status') == prior.get('existing_review_status') == '已完成':
            return 'preserve_human'
        return 'hold_human_review'
    if (document_number, code) in DATE_HOLDS:
        return 'hold_date_priority'
    if case.get('case_count') != 1 or prior is None:
        return 'rerun_scope_changed'
    return 'reuse_automatic' if prior_valid else 'rerun_evidence_mismatch'
