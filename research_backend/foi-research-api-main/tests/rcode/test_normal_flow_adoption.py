"""依原文可重現的語境回歸，使用去識別化文字，不載入案件自審答案。"""
import pytest
from foi_rcode.core import classify
H='金融消費評議中心不受理決定書【115年評字第999999號】\n主文\n申請不受理。\n判斷理由\n'
@pytest.mark.parametrize('ground',[
 '本件屬勞資糾紛，非屬金融消費爭議，本中心應不受理。',
 '本件核非屬金保法第5條規定所指金融消費者與金融服務業間因商品或服務所生之民事爭議，本中心應不予受理。',
 '其性質與前揭金融消費者保護法第5條所稱之金融商品或服務所生民事爭議未合，本中心亦應不予受理。',
 '核其性質與金融商品或服務所生民事爭議無涉，難認係屬金融消費爭議，本中心應不受理。'])
def test_definition_reference_adopted_with_verified_intro(ground):
 r=classify([H+'一、按金保法第24條第2項第2款、第8款。\n二、'+ground+'\n三、本件依金保法第24條第2項第8款應不予受理。'])
 assert r['status']=='classified' and r['r_codes']==['R02','R08']
 assert any(e['role']=='case_conclusion' and 'R02' in e['r_codes'] and ground in e['quote'] for e in r['evidence'])

def test_final_summary_adopts_formal_reason_labels():
 r=classify([H+'一、按金保法第24條第2項第1款、第2款。\n二、本件依金保法第24條第2項第2款應不予受理。\n三、據上論結，本件非屬金融消費爭議且申請不合程式，爰依金保法第24條第2項決定如主文。'])
 assert r['status']=='classified' and r['r_codes']==['R01','R02']

def test_local_claim_conclusion_does_not_conflict_with_other_claim():
 r=classify([H+'一、按金保法第24條第2項第2款、第3款。\n二、申請人就此部分之評議申請，依金保法第24條第2項第3款應不予受理。\n三、另就資料管理部分，本件依金保法第24條第2項第2款應不予受理。\n四、據上論結，本件非屬金融消費爭議，依金保法第24條第2項第2款應不予受理。'])
 assert r['status']=='classified' and r['r_codes']==['R02','R03']

def test_pricing_summary_links_to_document_explicit_definition():
 r=classify([H+'一、按「金融消費者申請評議有下列各款情形…」金保法第24條第2項第2款、第9款。前述第9款，依評議程序辦法第15條第1項第9款規定，係指定價政策。\n二、本件因涉及定價政策，依金保法第24條第2項第9款應不予受理。\n三、據上論結，本件申請評議事件因涉及定價政策，爰依金保法第24條第2項規定決定如主文。'])
 assert r['status']=='classified' and r['r_codes']==['R09']

@pytest.mark.parametrize('bad',[
 '申請人主張本件非屬金融消費爭議，本中心應不受理等語。',
 '相對人表示「本件非屬金融消費爭議，本中心應不受理」。',
 '本件並非非屬金融消費爭議，不應不受理。'])
def test_party_or_negation_cannot_adopt_definition(bad):
 r=classify([H+'一、按金保法第24條第2項第2款、第8款。\n二、'+bad+'\n三、本件依金保法第24條第2項第8款應不予受理。'])
 assert 'R02' not in r['r_codes']

def test_no_invented_clause_without_formal_intro():
 r=classify([H+'一、按民法第5條規定。\n二、本件非屬金融消費爭議，本中心應不予受理。'])
 assert r['r_codes']==[] and r['status']=='needs_review'


def test_own_case_bare_article_after_other_law_in_previous_sentence():
 r=classify([H+'一、按金保法第24條第2項第2款、第7款。\n二、本件依金保法第24條第2項第7款應不予受理。另申請人追加個資法第41條之請求，核其性質與民事爭議無涉。準此，本件依第24條第2項第2款及第7款之規定，本中心應為不受理之決定。'])
 assert r['r_codes']==['R02','R07'] and r['status']=='classified'

def test_bare_article_cannot_inherit_another_law_in_same_sentence():
 r=classify([H+'一、按金保法第24條第2項第2款、第7款。\n二、依民法第5條，本件依第24條第2項第2款之規定不受理。\n三、本件依金保法第24條第2項第7款應不予受理。'])
 assert 'R02' not in r['r_codes']


def test_partial_word_alone_cannot_erase_same_scope_conflict():
 r=classify([H+'一、按金保法第24條第2項第2款、第3款。\n二、本件僅有同一請求，就此部分之評議申請，依金保法第24條第2項第3款應不予受理。\n三、據上論結，本件依金保法第24條第2項第2款應不予受理。'])
 assert r['status']=='needs_review' and 'BODY_FINAL_CLAUSE_CONFLICT' in r['review_reasons']


@pytest.mark.parametrize('ground',['本件並非申請不合程式，本中心應不受理。','本件不能認定為申請不合程式，本中心應不受理。'])
def test_negated_definition_is_not_an_adopted_ground(ground):
 r=classify([H+'一、按金保法第24條第2項第1款、第2款。\n二、'+ground+'\n三、本件依金保法第24條第2項第2款應不予受理。'])
 assert 'R01' not in r['r_codes']


@pytest.mark.parametrize('intro,ground,expected',[
 ('第2款、第3款','非屬金融消費爭議、未先向金融服務業申訴',['R02','R03']),
 ('第1款、第6款','申請不合程式及當事人為不適格',['R01','R06']),
 ('第2款、第6款','非屬金融消費爭議及當事人不適格',['R02','R06'])])
def test_all_formally_defined_grounds_in_summary_are_retained(intro,ground,expected):
 r=classify([H+'一、按金保法第24條第2項'+intro+'。\n二、綜上所述，本件'+ground+'，依金保法第24條第2項決定如主文。'])
 assert r['r_codes']==expected and r['status']=='classified'

def test_explicit_supplemental_current_ground_is_retained():
 r=classify([H+'一、按金保法第24條第2項第1款。\n二、依卷內資料可見，申請人以自己名義請求，亦有金保法第24條第2項第6款所稱當事人不適格之不受理事由之情，併附敘明。\n三、綜上所述，本件依金保法第24條第2項第1款不受理。'])
 assert r['r_codes']==['R01','R06'] and r['status']=='classified'

def test_party_reported_citation_not_an_independent_ground():
 r=classify([H+'一、按金保法第24條第2項第1款。\n二、相對人依金保法第24條第2項第9款主張應為不受理之決定等語。\n三、本件依金保法第24條第2項第1款應不予受理。'])
 assert r['r_codes']==['R01'] and r['uncertain_codes']==[]


def test_partial_definition_does_not_discard_existing_composite_intro():
 r=classify([H+'一、按金保法第24條第2項第1款及第6款。\n二、未補正申請書及具體請求標的。\n三、本件有當事人不適格之情事，本中心應不予受理。\n四、據上論結，本件依金保法第24條第2項決定如主文。'])
 assert r['status']=='classified' and r['r_codes']==['R01','R06']

def test_reported_party_does_not_become_center_by_using_therefore():
 r=classify([H+'一、按金保法第24條第2項第1款。\n二、相對人認為屬額外要求，故依金保法第24條第2項第9款應為不受理之決定等語。\n三、本件依金保法第24條第2項第1款應不予受理。'])
 assert r['status']=='classified' and r['r_codes']==['R01'] and r['uncertain_codes']==[]


def test_two_global_summaries_cannot_hide_their_clause_conflict():
 r=classify([H+'一、按金保法第24條第2項第1款。\n二、綜上所述，本件申請不合程式，依金保法第24條第2項第1款應不予受理。\n三、據上論結，本件依金保法第24條第2項第2款決定如主文。'])
 assert r['status']=='needs_review' and r['r_codes']==[] and r['uncertain_codes']==['R01','R02']
