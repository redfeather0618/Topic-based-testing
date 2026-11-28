"""同一份QC供工作簿及API顯示；來源條件未證實不等於已證實原文缺資料。"""

SOURCE_CONDITIONS=(
    'SOURCE_OBSERVATION_UNAVAILABLE:', 'R01_FINAL_NEW_DEFECT_REVIEW:',
    'DATE_CALENDAR_UNKNOWN:', 'DATE_SOURCE_INCOMPLETE:', 'DATE_INCOMPLETE:',
    'DATE_RELATIVE_REFERENCE_UNKNOWN:', 'DATE_EVENT_AMBIGUOUS:',
    'DATE_ORDER_CONFLICT', 'R04_DAY_BOUNDARY_REVIEW',
)

def summarize(flags):
    issues=list(dict.fromkeys(f for f in flags if f!='CASE_SCOPE_UNCONFIRMED'))
    if not issues:kind='technical_pass';category='內容與引文檢核通過'
    elif all(f.startswith(SOURCE_CONDITIONS) for f in issues):kind='source_conditions_review';category='來源條件或日期歧義待確認'
    elif all(f.startswith(('MAIN_CLASSIFICATION_','DOCUMENT_SCOPE_')) for f in issues):kind='existing_main_review';category='既有主表或範圍保留'
    else:kind='workflow_review';category='模型、來源辨識或規則涵蓋待核對'
    return {'kind':kind,'category':category,'needs_review':bool(issues),'flags':issues,'human_review_performed':False}
