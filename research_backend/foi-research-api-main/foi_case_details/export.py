"""Case細表工作簿資料投影；原文件細表與人工紀錄另表原樣保留。"""
import copy
from collections import Counter
from foi_cases.workbook import apply_cases
from foi_details.contract import FIELDS


def dataset(original, outcomes, records, audits=()):
    rejected = {r['document_id']: r['errors'] for r in audits if r.get('errors')}
    rejected.update({r['baseline']['document_id']: r['case_audit_errors'] for r in records if r.get('case_audit_errors')})
    safe_outcomes = copy.deepcopy(outcomes)
    rejected_rows = []
    for doc, errors in rejected.items():
        for scope in (outcomes.get(doc) or {}).get('cases', []):
            rejected_rows.append([doc, scope.get('case_id'), scope.get('case_content'),
                                  '；'.join(scope.get('final_r_codes', [])), '；'.join(errors), '未通過本輪核對；不列正式Case'])
        safe_outcomes[doc] = {'document_id': doc, 'status': 'needs_review', 'cases': [], 'validation_errors': errors}
    value = apply_cases(original, safe_outcomes)
    main = next(s for s in original['sheets'] if s['name'] == '主表_全量')
    rows = {r[main['headers'].index('PDF文件ID')]: dict(zip(main['headers'], r)) for r in main['rows']}
    proof = next(s for s in value['sheets'] if s['name'] == '原文依據')
    old_pending = next(s for s in value['sheets'] if s['name'] == '待確認清單')
    old_pending['name'] = '原文件待確認參考'
    pending = {'name': '待確認清單', 'headers': old_pending['headers'][:], 'rows': []}
    # 原文件待確認沒有因本次Case銜接解除；細表舊列僅供歷史參考。
    pending['rows'] = [copy.deepcopy(r) for r in old_pending['rows'] if r[0] in ('主表', 'Case')]
    tables = {}
    for sheet in value['sheets']:
        if sheet['name'].endswith('_細表'):
            code = sheet['name'].split('_')[0]
            sheet['name'] = code + '_原文件細表'
            headers = [h.replace('Case ID（僅既有人工參考）', 'Case ID（草稿或原人工參考）') for h in sheet['headers']]
            headers += ['Case範圍來源', '細表承接方式', '文件／範圍ID', '正式映射狀態', '來源綁定提示']
            tables[code] = {'name': code + '_細表', 'headers': headers, 'rows': []}
    linkage = []
    for record in records:
        doc = record['baseline']['document_id']; code = record['r_code']; key = record['detail_id']
        source_row = rows[doc]; number = source_row['PDF首頁案號'] if 'PDF首頁案號' in source_row else list(source_row.values())[0]
        path = source_row['原檔相對路徑']; item = record.get('item')
        scope = record['scope']; hold = record['action'].startswith('hold')
        reasons = list(record.get('case_audit_errors', []))
        if hold:
            reasons.append(record['action'])
        if item:
            reasons += [f for f in item.get('qc_flags', []) if f != 'CASE_SCOPE_UNCONFIRMED'
                        and not (record['action']=='preserve_human' and f=='HUMAN_REFERENCE_NOT_BOUND_TO_PDF_VERSION')]
        else:
            reasons.append('DETAIL_NOT_AVAILABLE')
        reasons = list(dict.fromkeys(reasons))
        bound_id = None if hold else scope.get('case_id')
        human = item and item['result_source'] == 'human_existing'
        refs = []
        for n, anchor in enumerate((item or {}).get('evidence', []), 1):
            ref = f'{key}-E{n:02}'; refs.append(ref)
            proof['rows'].append([ref, key, number, code, '；'.join(anchor.get('fields', [])), anchor['page'], anchor['start'], anchor['end'], anchor['quote'], path])
        if human and item.get('existing_evidence_text'):
            ref = key + '-原人工摘錄'; refs.append(ref)
            proof['rows'].append([ref, key, number, code, '原人工摘錄（未新增PDF批准）', None, None, None, item['existing_evidence_text'], path])
        check = '待確認' if reasons else '人工資料原樣承接，未重新檢核' if human else '內容與引文檢核通過，非人工驗收'
        mapping = {'草稿列ID': key, 'PDF首頁案號': number, 'Case ID（草稿或原人工參考）': bound_id,
                   **(item or {}).get('fields', {}), '來源類別': '既有人工資料' if human else '自動草稿',
                   '內容與引文檢核': check, '待確認原因': '；'.join(reasons),
                   '原標註狀態': (item or {}).get('existing_annotation_status') if human else '未完成',
                   '原檢核狀態': (item or {}).get('existing_review_status') if human else '未完成',
                   '原檢核者': (item or {}).get('existing_reviewer'), '原文證據編號': '；'.join(refs),
                   '原檔相對路徑': path, 'PDF SHA-256': doc[4:],
                   '生成規則版本': (item or {}).get('procedure_rule_version'),
                   '本輪重驗規則版本': record['baseline']['procedure_rule_version'],
                   'Case範圍來源': '原人工主表參考' if human else '自動Case草稿，非人工批准',
                   '細表承接方式': record['action'], '文件／範圍ID': doc + '/' + scope['draft_scope_id'],
                   '正式映射狀態': '未建立；未恢復',
                   '來源綁定提示': '既有人工原樣參考，未新增正式PDF映射；不需重做原檢核' if human else None}
        if item and item.get('date_null_reasons'):
            mapping['你的建議修正']='系統日期規則：'+'；'.join(k+'留空：'+v for k,v in item['date_null_reasons'].items())
            for event in item.get('date_events',[]):
                if event.get('validation_status')=='source_and_role_checked':mapping['你的建議修正']+='\n'+event['event_type']+'：'+event['raw_date']+'（'+event.get('statement_source','決定書記載')+'；'+event.get('centre_adoption','未明示採為起算事件')+'）'
            for event in item.get('date_policy',{}).get('application_submitted_observations',[]):
                mapping['你的建議修正']+='\n提出評議：'+event['raw_date']+'（原文定位補充，非模型新增答案）'
        # 未確認範圍的舊資料不冒充Case細表，僅留原文件參考及對齊清單。
        if not hold:
            tables[code]['rows'].append([mapping.get(h) for h in tables[code]['headers']])
        if reasons:
            pending['rows'].append(['Case細表', key, number, code, '；'.join(reasons), '保留原資料；未代簽', None])
        linkage.append([key, doc, scope.get('case_id'), code, record['action'], bound_id,
                        '；'.join(reasons), record['new_model_calls'], path])
    value['sheets'] += [*tables.values(), pending,
        {'name': 'Case待確認候選', 'headers': ['PDF文件ID', '原候選Case ID', '候選請求範圍', '原候選R Code', '本輪核對問題', '狀態'], 'rows': rejected_rows},
        {'name': 'Case細表對齊紀錄', 'headers': ['細表對齊ID', 'PDF文件ID', '候選Case ID', 'R Code', '處理方式', '已承接Case ID', '待確認原因', '封存新模型呼叫數', '原檔相對路徑'], 'rows': linkage}]
    summary = next(s for s in value['sheets'] if s['name'] == '標註總覽')
    summary['rows'] += [['Case細表配對數', len(records), '待確認不阻塞其他配對'],
                        ['Case細表列數', sum(len(t['rows']) for t in tables.values()), '未確認範圍只留原文件參考'],
                        ['本次人工批准', 0, '未代簽或建立正式映射'],
                        *[[k, n, 'Case細表處理方式'] for k, n in Counter(r['action'] for r in records).items()]]
    return value
