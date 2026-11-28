"""回放必須沿用當時來源選項，不把舊Q編號套在新候選。"""
import json
import pytest
from foi_case_details.review import recorded_proposal
from foi_cases.requests import request_options


def test_recorded_selection_survives_new_option_order():
    chunks=[{'snippet_id':'p1-0','text':'申請人請求退還保險費。','page':1,'start':0,'end':12,'context_role':'case_fact'}]
    raw={'cases':[{'request_selection':['Q002']}],'issues':[]}
    options=[{'option_id':'Q002','text':'請求退還保險費','snippet_id':'p1-0'}]
    attempt={'raw_content':json.dumps(raw),'request':{'messages':[{'role':'user','content':json.dumps({'source':chunks,'request_options':options})}]}}
    value=recorded_proposal(attempt,chunks)
    assert value['cases'][0]['request_quote']=='請求退還保險費'


def test_recorded_options_cannot_invent_source_text():
    attempt={'raw_content':'{"cases":[{"request_selection":["Q001"]}]}',
             'request':{'messages':[{'role':'user','content':json.dumps({'request_options':[{'option_id':'Q001','snippet_id':'p1-0','text':'捏造請求'}]})}]}}
    with pytest.raises(ValueError,match='RECORDED_OPTION_NOT_IN_SOURCE'):
        recorded_proposal(attempt,[{'snippet_id':'p1-0','text':'原文'}])


@pytest.mark.parametrize('text',[
    '請求任何權利，如有前揭情形，則於簽立本同意書時起併予拋棄',
    '茲與保險公司和解，立書人同意嗣後不得再申請理賠或請求任何權利，並拋棄之',
    '請求無法確切得知本案申請人欲主張之請求標的具體內容究竟為何',
])
def test_non_current_request_is_not_offered(text):
    chunks=[{'snippet_id':'p1-0','text':text,'context_role':'case_fact'}]
    assert not any(o['kind']=='request' for o in request_options(chunks))


def test_actual_dispute_over_settlement_validity_is_still_request():
    chunks=[{'snippet_id':'p1-0','text':'申請人請求確認和解契約無效並給付保險金。','context_role':'case_fact'}]
    assert any('確認和解契約無效' in o['text'] for o in request_options(chunks))


def test_early_filing_correction_does_not_hide_later_current_claim():
    text='申請人向本中心提起評議申請並補正資料，申請人主張於數年前投保保單號碼甲號「某失能照護終身健康保險」，嗣因病況加重，向相對人請求給付失能保險金，申請人不服，遂請求相對人應再給付差額及遲延利息。'
    options=request_options([{'snippet_id':'p1-0','text':text,'context_role':'case_fact'}])
    assert any('請求相對人應再給付差額' in o['text'] for o in options)
    assert not any(o['text']=='某失能照護終身健康保險' for o in options)


@pytest.mark.parametrize('text',[
    '本中心通知申請人補正資料，嗣申請人請求給付保險金。',
    '本中心通知申請人補正請求標的，後申請人請求給付失能保險金。',
])
def test_later_applicant_subject_ends_notice_scope(text):
    assert any('請求給付' in o['text'] for o in request_options([{'snippet_id':'p1-0','text':text,'context_role':'case_fact'}]))


def test_claim_sufficiency_comment_does_not_replace_procedural_request():
    text='申請人提出評議申請。尚難認其已為具體、明確、特定之請求，及已為具體、明確、特定之請求標的。'
    options=request_options([{'snippet_id':'p1-0','text':text,'context_role':'case_fact'}])
    assert all(o['kind']=='procedure' for o in options)


@pytest.mark.parametrize('text',['申請人投保某保單，其請求標的僅記載：「還我應有公道」。','申請人於前日投保，主張本次評議請求「還我應有公道」。'])
def test_vague_actual_request_is_kept_even_when_policy_is_mentioned_before_it(text):
    options=request_options([{'snippet_id':'p1-0','text':text,'context_role':'case_fact'}])
    assert any(o['text']=='還我應有公道' for o in options)


def test_statutory_label_quote_is_not_a_request():
    text='申請人主張「非屬金融消費爭議」，並提出評議申請。'
    assert not any(o['text']=='非屬金融消費爭議' for o in request_options([{'snippet_id':'p1-0','text':text,'context_role':'case_fact'}]))


@pytest.mark.parametrize('claim',['恢復原保單','繼續承保原保單'])
def test_explicit_request_introduction_overrides_product_name_suffix(claim):
    text='申請人投保某保單，其請求標的僅記載：「'+claim+'」。'
    assert any(o['text']==claim for o in request_options([{'snippet_id':'p1-0','text':text,'context_role':'case_fact'}]))
