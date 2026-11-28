"""Current requests must remain verbatim and preserve alternative conditions."""
import pytest
from foi_cases.policy import current_summary_options


def chunks(text):
    return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'kind':'reasons','context_role':'case_fact'}]


@pytest.mark.parametrize('text,expected',[
 ('本件申請人主張住院遭拒賠，相對人應給付申請人新臺幣12萬元及自申訴日起按年利率百分之十計算之利息等語。','相對人應給付申請人新臺幣12萬元及自申訴日起按年利率百分之十計算之利息'),
 ('申請人於補正函文略以：本件求償標的八百萬元、本件所涉事實與請求權基礎是相對人未履行受託契約之債務不履行等語。','本件求償標的八百萬元、本件所涉事實與請求權基礎是相對人未履行受託契約之債務不履行'),
 ('本件申請人主張相對人以話術使其誤信商品為保本商品，此申購行為應無效，為此，爰申請本件評議。','此申購行為應無效'),
 ('本件申請人主張最後一期已無保費豁免風險，系爭附約之部分不應收取豁免保費附約之保費。','系爭附約之部分不應收取豁免保費附約之保費'),
 ('申請人補正請求標的，記載「經紀人應自行向保險公司提出申訴爭取理賠金並給付本人，若經紀人不願處理，則請經紀人自行給付理賠金新臺幣15,000元」。','經紀人應自行向保險公司提出申訴爭取理賠金並給付本人，若經紀人不願處理，則請經紀人自行給付理賠金新臺幣15,000元'),
])
def test_verbatim_missing_relief_variants(text,expected):
    options=current_summary_options(chunks(text))
    assert any(expected==o['text'] or expected in o['text'] for o in options)
    assert all(o['text'] in text for o in options)


@pytest.mark.parametrize('text',[
 '經查，僅有被保險人始得向相對人請求醫療保險金之給付。',
 '本件申請人請求相對人給付本件保險金，然相對人實非保險契約當事人，自無給付保險金之義務。',
 '本件申請人請求相對人自行提出申訴並爭取保險金實與上開規定有間。',
 '本中心通知申請人補正具體請求標的，申請人迄未補正。',
 '本件申請人僅載保單號碼及保單名稱，未提出具體請求標的。',
 '前案申請人請求返還保費，業已和解。本案未提出具體請求。',
 '申請人聲明嗣後不得再請求任何權利，如有則併予拋棄。',
])
def test_legal_findings_prior_case_and_missing_claim_are_not_requests(text):
    assert not current_summary_options(chunks(text))


def test_quoted_alternative_does_not_lose_condition_or_choose_only_one_limb():
    quote='經紀人應自行向保險公司爭取保險金並給付本人，若經紀人不願處理，則請經紀人自行給付保險金'
    options=current_summary_options(chunks('申請人補正請求標的，記載「'+quote+'」。'))
    assert [o['text'] for o in options]==[quote]


def test_unclear_request_report_is_not_a_positive_request():
    assert not current_summary_options(chunks('本件申請人僅抱怨服務態度，實無從得知其請求具體為何，是難認請求已具體明確。'))


@pytest.mark.parametrize('text,expected',[
 ('本件申請人於今年申請評議，因先前住院遭拒賠，相對人應給付申請人新臺幣12萬元及利息等語。','相對人應給付申請人新臺幣12萬元及利息'),
 ('本件申請人主張債券銷售有缺失，相對人應賠償系爭債券美金30,000元，為此，爰提起評議。','相對人應賠償系爭債券美金30,000元'),
 ('本件申請人主張投保遭騙，應補還給申請人新臺幣8萬元等語。','應補還給申請人新臺幣8萬元'),
 ('本件申請人主張確認相對人逕行解除保險契約之行為無效，為此申請評議。','確認相對人逕行解除保險契約之行為無效'),
])
def test_explicit_relief_survives_non_claim_intro(text,expected):
    assert any(expected in o['text'] for o in current_summary_options(chunks(text)))


def test_complete_relief_is_not_lost_when_later_notice_crosses_page():
    text='本件申請人主張略以：相對人應給付申請人醫療費用共新臺幣31,000元等語，嗣本中心通知補正於十個工'
    assert any(o['text']=='相對人應給付申請人醫療費用共新臺幣31,000元' for o in current_summary_options(chunks(text)))


def test_claim_subject_can_appear_after_relief_on_continuation_page():
    text='因相對人有上述缺失，相對人應賠償系爭債券美金25,000元（即於申請人申請評議時的帳面損失），為此，爰提起本件評議申請。'
    assert any('相對人應賠償系爭債券美金25,000元' in o['text'] for o in current_summary_options(chunks(text)))
