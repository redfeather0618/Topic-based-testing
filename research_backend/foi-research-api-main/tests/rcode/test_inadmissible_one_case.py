"""維護者指定：不受理文件一份一Case，多碼移往細表分工。"""
import copy
import pytest


def packet(title='不受理決定書'):
    head='財團法人金融消費評議中心'+title+'【115年評字第88號】'
    disp='本件不受理。'
    fact='申請人請求返還保費，另請求金管會懲處。'
    reason='本件非屬金融消費爭議，且未先向金融服務業申訴，不予受理。'
    sections={'document_id':'doc-test','pdf_sha256':'test','sections':[]}
    for kind,text in [('header',head),('disposition',disp),('reasons',fact+reason)]:
        start=sum(len(s['spans'][0]['text']) for s in sections['sections'])
        sections['sections'].append({'kind':kind,'spans':[{'page':1,'start':start,'end':start+len(text),'text':text}]})
    sp=sections['sections'][-1]['spans'][0]
    c={'document_id':'doc-test','pdf_sha256':'test','case_numbers':['115-88'],'analysis_case_numbers':['115-88'],
       'r_codes':['R02','R03'],'uncertain_codes':[],'review_reasons':[],'status':'classified',
       'evidence':[{'page':1,'start':sp['start'],'end':sp['end'],'quote':sp['text'],'r_codes':['R02','R03'],'role':'case_conclusion'}]}
    return c,sections


def test_multiple_requests_and_codes_are_one_case_without_model():
    from foi_cases.policy import document_case,validate_document_case,POLICY_VERSION
    c,s=packet();before=copy.deepcopy(c)
    out=document_case(c,s)
    assert len(out['cases'])==1
    case=out['cases'][0]
    assert case['case_count']==1 and case['case_id']=='115-88-C1'
    assert case['final_r_codes']==['R02','R03']
    assert case['case_result']=='不受理'
    assert out['case_policy']==POLICY_VERSION and out['new_model_calls']==0
    assert validate_document_case(out,c,s)==[]
    assert c==before and out['formal_case_mapping'] is False


@pytest.mark.parametrize('title',['評議決定書','調處決定書'])
def test_other_document_types_are_not_collapsed(title):
    from foi_cases.policy import document_case
    c,s=packet(title)
    assert document_case(c,s) is None


def test_uncertain_code_and_clause_conflict_survive_known_case_count():
    from foi_cases.policy import document_case,validate_document_case
    c,s=packet();c.update(r_codes=['R03'],uncertain_codes=['R09'],review_reasons=['BODY_CLAUSE_CONFLICT:R09'],status='needs_review')
    out=document_case(c,s);case=out['cases'][0]
    assert case['case_count']==1 and case['r_code_results']['R09']=='UNCLEAR'
    assert case['final_r_codes']==['R03']
    assert any('BODY_CLAUSE_CONFLICT' in e for e in out['validation_errors'])
    assert validate_document_case(out,c,s)==[]


def test_missing_request_description_does_not_erase_c1_or_invent_content():
    from foi_cases.policy import document_case
    c,s=packet();sp=s['sections'][-1]['spans'][0]
    sp['text']='本件未載明具體請求標的，程序資料不足。';sp['end']=sp['start']+len(sp['text'])
    c['evidence']=[{'page':1,'start':sp['start'],'end':sp['end'],'quote':sp['text'],'r_codes':['R02','R03']}]
    out=document_case(c,s)
    assert out['cases'][0]['case_id']=='115-88-C1'
    assert out['cases'][0]['case_content'] is None
    assert 'CASE_CONTENT_REVIEW_REQUIRED' in out['validation_errors']


def test_already_reviewed_human_case_is_preserved_exactly():
    from foi_cases.policy import document_case
    c,s=packet();human={'status':'human_reference','cases':[{'case_id':'115-88-C1','case_count':1,'case_content':'既有人工簡述','case_result':'不受理'}]}
    before=copy.deepcopy(human)
    out=document_case(c,s,human=human)
    assert out==human and human==before


def test_wrong_case_count_or_codes_are_rejected_by_policy_audit():
    from foi_cases.policy import document_case,validate_document_case
    c,s=packet();out=document_case(c,s);out['cases'][0]['case_count']=2
    assert validate_document_case(out,c,s)
    out=document_case(c,s);out['cases'][0]['r_code_results']['R03']='NO'
    assert validate_document_case(out,c,s)


def test_scope_audit_accepts_policy_even_when_request_summary_is_pending():
    from foi_cases.policy import document_case
    from foi_case_details.review import audit
    c,s=packet();out=document_case(c,s)
    assert audit(out,c,s,{},None)==[]


def test_policy_audit_rejects_header_as_request_and_forged_identity_or_condition():
    from foi_cases.policy import document_case,validate_document_case
    c,s=packet();out=document_case(c,s);out['pdf_sha256']='wrong'
    assert validate_document_case(out,c,s)
    out=document_case(c,s);out['cases'][0]['condition']='偽造條件'
    assert validate_document_case(out,c,s)
    out=document_case(c,s);header=s['sections'][0]['spans'][0]
    out['cases'][0]['case_content']=header['text'];out['policy_content_parts']=[header['text']]
    out['cases'][0]['evidence'].append({'field':'case_content','page':1,'start':header['start'],'end':header['end'],'quote':header['text']})
    out['validation_errors']=[];out['status']='validated_draft'
    assert validate_document_case(out,c,s)


def test_normal_csv_uses_confirmed_document_policy_without_new_columns():
    from foi_rcode.csv_export import build_row,FIELDS
    c,s=packet();row=build_row(c,sections=s)
    assert list(row)==FIELDS
    assert row['case_count']==1 and row['case_id']=='115-88-C1'
    assert row['R02']==row['R03']=='YES' and row['case_result']=='不受理'
    assert row['標註者']==row['檢核者']==''
