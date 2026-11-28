from foi_cases.policy import current_summary_options

def chunks(text):return [dict(text=text,snippet_id='a',page=1,start=0,end=len(text),context_role='case_fact')]

def test_explicit_claim_request_can_be_vague_without_inventing_amount():
    opts=current_summary_options(chunks('本件申請人於請求標的欄位僅記載：「保險理賠」，惟未敘明金額，應通知補正。'))
    assert [o['text'] for o in opts]==['保險理賠']

def test_declared_death_claim_is_not_replaced_by_inferred_relief():
    opts=current_summary_options(chunks('本件請求標的欄位僅載明「申請意外身故，保險公司不受理」，未載明具體金額。'))
    assert [o['text'] for o in opts]==['申請意外身故，保險公司不受理']

def test_document_number_policy_name_and_blank_are_not_financial_requests():
    for value in ['○○字第○○號','○○住院醫療保險附約','']:
        assert not current_summary_options(chunks('請求標的欄位記載：「'+value+'」，請求仍未具體。'))
