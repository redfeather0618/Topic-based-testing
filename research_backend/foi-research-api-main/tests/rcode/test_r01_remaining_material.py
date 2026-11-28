from foi_details.procedures import defect_source_supported


def test_material_submitted_is_not_a_remaining_document_defect():
    text = '申請人提出補充理由書，仍未補正具體請求標的，僅敘明補充理由及提出相關資料。'
    chunk = dict(text=text, page=1, start=0, end=len(text),
                 snippet_id='p1-0', context_role='case_fact')
    assert not defect_source_supported([chunk], '欠缺其他必要佐證資料', 'remaining')


def test_explicit_missing_material_remains_a_defect():
    text = '申請人提出補充理由書，但仍未提出相關佐證資料。'
    chunk = dict(text=text, page=1, start=0, end=len(text),
                 snippet_id='p1-0', context_role='case_fact')
    assert defect_source_supported([chunk], '欠缺其他必要佐證資料', 'remaining')
