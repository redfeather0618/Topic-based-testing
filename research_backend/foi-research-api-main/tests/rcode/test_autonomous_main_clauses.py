"""Generic scope boundaries must not erase true clause conflicts."""
import pytest
from foi_rcode.core import classify,VERSION
H='金融消費評議中心不受理決定書【999年評字第77號】主文申請不受理。判斷理由'

def run(body):return classify([H+body])

@pytest.mark.parametrize('intro,body,codes',[
 ('第1款、第6款','本件未補正繼承資料，尚難確認當事人是否適格，故本件申請不合程式，依金保法第24條第2項第1款，本中心應不予受理。',['R01']),
 ('第3款、第6款','本件未檢附必要資料，依現有卷證尚難認為適格，核有申請不合程式及當事人不適格，依金保法第24條第2項第1款及第6款，本中心應不予受理。',['R01','R06']),
 ('第1款、第2款','本件請求不明確且逾期未補正，核屬金保法第24條第2項第1款，本中心應不予受理。',['R01']),
])
def test_quoted_general_enumeration_is_not_a_competing_case_conclusion(intro,body,codes):
    r=run('一、按「金融消費者申請評議有下列各款情形之一者，應不受理。一、申請不合程式。六、當事人不適格。」金保法第24條第2項'+intro+'定有明文。二、'+body+'三、依金保法第24條第2項規定，決定如主文。')
    assert r['r_codes']==codes and r['uncertain_codes']==[]
    assert r['status']=='classified'


def test_hypothetical_refiling_by_other_party_is_not_current_ground():
    r=run('一、按「金融消費者申請評議有下列各款情形之一者，應不受理。六、當事人不適格。」金保法第24條第2項第6款、第7款定有明文。二、本件申請人非要保人，核屬金保法第24條第2項第6款，本中心應不予受理。三、另查，要保人前曾評議不成立，是倘要保人就同一事實再次提起評議申請，亦屬金保法第24條第2項第7款所列不受理事由，併予敘明。四、綜上所述，本件依金保法第24條第2項第6款不予受理。')
    assert r['r_codes']==['R06'] and r['uncertain_codes']==[]
    assert any(e['role']=='future_advice' and e['r_codes']==['R07'] for e in r['evidence'])


def test_request_explicitly_replaced_after_correction_does_not_retain_prior_ground():
    r=run('一、按「金融消費者申請評議有下列各款情形之一者，應不受理。」金保法第24條第2項第3款、第7款定有明文。二、申請人原請求甲事故保險金，惟該次事故前案評議不成立，屬金保法第24條第2項第7款所定本中心應不予受理之情。經申請人提出補正資料，記載請求乙事故保險金。是依現有資料，本中心尚難認定申請人就本件評議申請（經補正為乙事故之保險理賠爭議）已踐行申訴程序。三、綜上所述，本件未先申訴，依金保法第24條第2項第3款，本中心應不予受理。')
    assert r['r_codes']==['R03'] and r['uncertain_codes']==[]
    assert any(e['role']=='party_argument' and e['r_codes']==['R07'] for e in r['evidence'])


@pytest.mark.parametrize('body',[
 '一、按「金融消費者申請評議有下列各款情形之一者，應不受理。」金保法第24條第2項第1款、第6款定有明文。二、本件申請不合程式及當事人不適格。三、綜上所述，本件申請不合程式及當事人不適格，核屬金保法第24條第2項第2款、第6款，本中心應不予受理。',
 '一、按金保法第24條第2項第6款。二、本件依金保法第24條第2項第6款，本中心應不受理。三、據上論結，本件依金保法第24條第2項第2款不受理。',
])
def test_true_citation_conflicts_remain_review_pending(body):
    r=run(body)
    assert r['status']=='needs_review' and r['uncertain_codes']


@pytest.mark.parametrize('qualifier',['或屬','或有'])
def test_conditional_additional_ground_is_still_uncertain(qualifier):
    r=run('一、按金保法第24條第2項第3款。二、本件未先申訴，依金保法第24條第2項第3款，本中心應不予受理。三、申請人要求改費率，'+qualifier+'金保法第24條第2項第9款之情形，併予敘明。')
    assert r['r_codes']==['R03'] and r['uncertain_codes']==['R09']
    assert r['version']==VERSION=='rcode-full-reasons-10'


def test_first_paragraph_current_fact_is_not_discarded_as_generic_template():
    r=run('一、按「金融消費者申請評議有下列各款情形之一者，應不受理。」金保法第24條第2項第1款、第6款定有明文。本件申請人未取得全體繼承人同意，且未補正申請書。二、本件依金保法第24條第2項第1款，本中心應不予受理。')
    assert r['status']=='needs_review' and 'R06' in r['uncertain_codes']
