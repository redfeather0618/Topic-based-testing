"""待確認原因分流，不從模型留白推定原文沒有資料，不替案件加新情境。"""
import re


def classify(code,flags,text,*,action='',scenario_missing=False):
    flags=[f for f in flags if f!='CASE_SCOPE_UNCONFIRMED']
    result={'category':'程式或模型仍待處理','group':'引用、欄位或Case範圍未通過','needs_maintainer_decision':False}
    if not flags and not action.startswith('hold'):
        return {**result,'category':'已確認可沿用','group':'本輪不再待確認'}
    if action=='preserve_human' and set(flags)<={'HUMAN_REFERENCE_NOT_BOUND_TO_PDF_VERSION'}:
        return {**result,'category':'既有人工資料來源提示','group':'原檢核不重做；未新增正式PDF映射'}
    if action=='hold_date_priority':
        return {**result,'category':'維護者先前指定保留','group':'兩項日期順位，不重問'}
    # 下列只辨識原文明確談及、現行分類表尚未定義的邊界；不自動新增分類。
    if scenario_missing:
        text=re.sub(r'\s','',text)
        groups=[
            ('R02',r'私法自治|自由意思之行使','R02私法自治與協議意願'),
            ('R02',r'股東身分|行使股東權','R02股東權利'),
            ('R02',r'物上保證人|實行抵押權|行使保險代位權|代位民事求償','R02一般債權物權及保險代位'),
            ('R02',r'共同監護人|處分未成年子女|法定代理人權利之行使','R02親權監護與財產處分'),
            ('R06',r'專業客戶身分|資產總額已達5千萬元','R06專業客戶是否納入專業投資人情境'),
        ]
        for target,pattern,group in groups:
            if target==code and re.search(pattern,text):
                from foi_details.contract import PROJECT_RULES
                approved_ids={r['rule_id'] for r in PROJECT_RULES.get('rules',[])}
                required={
                    'R02一般債權物權及保險代位':{'R02-S12','R02-S13'},
                    'R02私法自治與協議意願':{'R02-S14'},
                    'R02股東權利':{'R02-S15'},
                    'R02親權監護與財產處分':{'R02-S16'},
                    'R06專業客戶是否納入專業投資人情境':{'R06-S07'},
                }
                if required.get(group,set()) and required[group]<=approved_ids:
                    return {**result,'group':'已核准情境待套用或證據核對：'+group}
                return {**result,'category':'程序情境規則邊界待決定','group':group,'needs_maintainer_decision':True}
    if any(f.startswith(('BODY_FINAL_CLAUSE_CONFLICT','BODY_CLAUSE_CONFLICT','FINAL_CLAUSE_CONFLICT','COMBINED_DOCUMENT_IDENTIFIER')) for f in flags):
        return {**result,'category':'既有原文或識別矛盾保留','group':'不自動補案號或選款次'}
    if action.startswith('hold_human'):
        return {**result,'category':'既有人工資料待範圍對齊','group':'保留原人工值，不重新代簽'}
    if action=='hold_shared_scope':
        return {**result,'group':'多Case共用理由，尚不能安全分配'}
    if any(f.startswith(('DATE_EVENT_AMBIGUOUS','DATE_EVENT_ROLE_MISMATCH','DATE_SOURCE_INCOMPLETE','DATE_CALENDAR_UNKNOWN')) for f in flags):
        return {**result,'category':'日期來源或角色待釐清','group':'不強選日期，未證實缺資料'}
    return result
