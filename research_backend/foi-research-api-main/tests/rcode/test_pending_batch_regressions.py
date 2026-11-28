"""全量待確認的去識別化句型；不使用案件編號決定答案。"""
import pytest
from foi_details.procedures import has_correction_response,PATTERNS
import re
from foi_details.guards import semantic_flags
from foi_details.summaries import summary_candidates


@pytest.mark.parametrize('text',[
 '本中心通知補正，嗣於某日收受申請人之補正資料，仍無具體請求。',
 '申請人雖於某日提出補充理由書，惟請求仍不明確。',
 '並經申請人提供補充資料，惟仍未提出具體請求標的。',
 '雖申請人於某日再次提出補充資料，惟仍未具體說明其請求標的。',
 '本中心至某日始收受申請人補充之文書，仍未敘明具體請求。',
 '本中心通知補正，嗣接獲本件申請人之代理人來電，說明尚難及時補正前揭資料。',
])
def test_actual_response_wording_is_not_missed(text):
 assert has_correction_response(text)


@pytest.mark.parametrize('text',[
 '本中心通知申請人提出補充理由書，惟未獲回應。',
 '本中心尚未收受申請人之補正資料。',
 '申請人未提供補充資料。',
 '函請申請人再次提出補充資料，惟未提出。',
 '本中心接獲代理人來電詢問補正事項，惟迄未補正。',
 '本中心未接獲代理人來電說明補正情形。',
])
def test_request_negation_or_inquiry_is_not_submission(text):
 assert not has_correction_response(text)


def test_explicit_enumerated_same_contract_is_supported():
 fields={'本案新增／差異事項':None,'同一事件判斷基礎':'金融商品或服務／法律關係相同','前案終結情形':'無法判斷'}
 evidence=[{'quote':'本件當事人、保險契約、事實及請求實與前案無明顯不同。','fields':['同一事件判斷基礎']}]
 assert 'SAME_EVENT_BASIS_SUPPORT_REVIEW:同一事件判斷基礎' not in semantic_flags('R07',fields,evidence,[])


def test_same_event_alone_does_not_prove_same_contract():
 fields={'本案新增／差異事項':None,'同一事件判斷基礎':'金融商品或服務／法律關係相同','前案終結情形':'無法判斷'}
 evidence=[{'quote':'本案與前案係同一事件，申請人提出保險契約。','fields':['同一事件判斷基礎']}]
 assert 'SAME_EVENT_BASIS_SUPPORT_REVIEW:同一事件判斷基礎' in semantic_flags('R07',fields,evidence,[])


@pytest.mark.parametrize('text',[
 '經查，本件兩造已就要保人、受益人變更問題達成和解。',
 '經查，申請人主張相對人行銷系爭商品違反保險法令，兩造已成立和解。',
])
def test_concrete_change_or_marketing_scope_is_retrievable(text):
 chunks=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text}]
 assert any(c['scope_hint'] for c in summary_candidates(chunks))


@pytest.mark.parametrize('text',[
 '本件申請人雖為要保人，惟非保險金適格之請求權人。',
 '申請人要非保險金給付請求權之主體。',
])
def test_explicit_ineligible_right_holder_wording(text):
 assert re.search(PATTERNS['申請人不是該項請求的權利主體'],text)


def test_administrative_supervision_of_industry_is_retrievable():
 assert re.search(PATTERNS['要求主管機關行政監督或裁罰'],'申請人請求撤銷業務員資格，專屬主管機關對金融服務業及其所屬業務員之行政督導權責。')


@pytest.mark.parametrize('text',[
 '欲致電其代理人確認，惟未獲取得聯繫。因申請人未補正請求，本中心接獲代理人來電。',
 '申請人未獲理賠，委任代理人提出評議。',
])
def test_contact_or_payment_failure_is_not_missing_authorization(text):
 assert not re.search(PATTERNS['欠缺代理或授權文件'],text)


@pytest.mark.parametrize('text',['申請人未檢附代理委任書。','未提出經本人簽署之授權文件。','欠缺委任書。'])
def test_actual_missing_authorization_remains_detectable(text):
 assert re.search(PATTERNS['欠缺代理或授權文件'],text)


@pytest.mark.parametrize('text',[
 '經申請人提出補正，本中心收文，惟請求標的仍不明確。',
 '本中心收受申請人補充資料，其上就請求標的載明。',
 '本中心收受申請人之補正文件，觀該文件仍未具體記載請求。',
 '申請人於某日補正評議申請書，然請求仍不明確。',
 '申請人雖有補充保單首頁、條款及醫療單據，惟未就請求標的為補正。',
 '經本中心細繹申請人之二次補正，其請求仍未具體。',
])
def test_recorded_supplement_variants_are_response(text):
 assert has_correction_response(text)


@pytest.mark.parametrize('text',[
 '本中心通知申請人於某日補正評議申請書，惟尚無回應。',
 '請申請人提出補正，本中心將待收文後再行處理。',
 '本中心未收受申請人之補正文件。',
])
def test_supplement_requests_are_not_recorded_supplements(text):
 assert not has_correction_response(text)


def test_case_fact_after_legal_template_is_not_hidden():
 from foi_details.procedures import chunks_for
 text='一、按金融消費者保護法規定。經查，申請人未提出具體請求，嗣補正仍未明確。'
 span={'page':1,'start':0,'end':len(text),'text':text}
 chunks=chunks_for({'sections':[{'kind':'reasons','paragraphs':[{'spans':[span]}],'spans':[span]}]})
 assert any(c['context_role']=='case_fact' and '申請人未提出具體請求' in c['text'] for c in chunks)


def test_explicit_non_receipt_without_word_materials_is_recognized():
 from foi_details.procedures import model_contract
 text='申請人之請求標的不明確。本中心通知補正，然迄今仍未收受申請人補正。'
 chunks=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]
 schema,_=model_contract('R01',chunks)
 variants=schema.get('oneOf',[schema])
 assert any('未補正' in s['properties']['fields']['properties']['補正結果']['enum'] for s in variants)


@pytest.mark.parametrize('text',[
 '本中心未收受申請人補正後之資料。',
 '前案申請人提出補充資料；本案經通知仍未補正。',
 '申請人表示其可於某日前提出補正資料等語。惟本中心迄未收受申請人所提出之補正資料。',
 '申請人並無提出補充資料。',
 '申請人拒絕提供補充資料。',
 '申請人表示將提出補充資料。',
 '申請人無法提出補充資料。',
 '申請人並非提出補充理由書。',
 '申請人並非已補正，而是僅來電詢問補正事項。',
])
def test_negative_receipt_prior_case_or_future_promise_is_not_actual_response(text):
 assert not has_correction_response(text)
