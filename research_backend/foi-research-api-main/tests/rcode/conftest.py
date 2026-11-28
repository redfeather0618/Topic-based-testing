"""合成規則快照，讓測試不依賴維護者的人工資料。"""
import hashlib
import json

import pytest


@pytest.fixture
def synthetic_rule_snapshot(tmp_path, monkeypatch):
    from foi_api.annotations_import import MAIN, MAIN_REQUIRED, NAMES, FIELDS
    from foi_details.contract import FIELDS as DETAIL_FIELDS

    sheets = []

    def add(title, headers, *rows):
        sheets.append({'title': title, 'values': [headers, *rows]})

    main = dict.fromkeys(MAIN_REQUIRED | {'R01', 'R02', 'R06', 'R09'}, '')
    main.update(document_id='999-101', case_id='999-101-C1', case_count=1,
                case_result='不受理', document_type='不受理決定書',
                final_r_codes='R01', R01='YES')
    main.update({'標註狀態': '已完成', '檢核狀態': '已完成'})
    add(MAIN, list(main), list(main.values()))
    for code, name in NAMES.items():
        add(f'{code}_{name}', ['案件編號', *FIELDS[code], '關鍵依據原文', '標註狀態', '檢核狀態'])
    add('R01_申請不合程式',
        ['案件編號', '初始程式缺失', '補正結果', '最終剩餘缺失', '關鍵依據原文',
         '標註狀態', '檢核狀態', '標註者', '檢核者'],
        ['999-101-C1', '請求標的不明確', '未補正', '請求標的不明確',
         '合成測試原文', '已完成', '已完成', '測試標註者', '測試檢核者'])
    for code in DETAIL_FIELDS:
        add(f'規則_{code}_測試', ['規則代碼', '內容'], [f'{code}-TEST', '合成測試規則'])
    path = tmp_path / 'snapshot.json'
    raw = json.dumps({'schema_version': 1, 'source': {'captured_at': '2000-01-01T00:00:00Z'},
                      'sheets': sheets}, ensure_ascii=False).encode('utf8')
    path.write_bytes(raw)
    path.with_suffix('.sha256').write_text(hashlib.sha256(raw).hexdigest(), encoding='ascii')
    monkeypatch.setenv('FOI_DETAIL_SOURCE_SNAPSHOT', str(path))
    return path
