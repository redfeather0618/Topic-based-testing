import pytest
from foi_rcode.core import classify,citations
H="金融消費評議中心不受理決定書【115年評字第1號】\n主文\n申請不受理。\n判斷理由\n"
@pytest.mark.parametrize('ref',[
 '金保法第24條第2項第1、6款',
 '金融消費者保護法第24條第2項第1款「申請不合程式」及第6款「當事人不適格」',
 '金融消費者保護法24條2項第1款及第6款',
 '金融消費者保護法（下稱本法）第24條第2項第1款、第6款'])
def test_clause_layouts(ref):
 assert citations(ref)=={'R01','R06'}
def test_substantive_claim_background_does_not_hide_center():
 r=classify([H+'一、按金保法第24條第2項第2款。\n二、申請人主張計算錯誤，惟經查此事實屬行政事項，故依金保法第24條第2項第2款，應予不受理。'])
 assert r['r_codes']==['R02'] and r['status']=='classified'
def test_new_multi_code_final_not_conflict_with_partial_intro():
 r=classify([H+'一、按金保法第24條第2項第2款。\n二、本件核屬金保法第24條第2項第2款，本中心不予受理。\n三、綜上所述，本件非屬金融消費爭議且屬定價政策，核屬金保法第24條第2項第2款及第9款，應不予受理。'])
 assert r['r_codes']==['R02','R09'] and r['status']=='classified'
def test_original_conflict_not_hidden():
 r=classify([H+'一、按金保法第24條第2項第3款。\n二、本件未先申訴，依金保法第24條第2項第7款，應不予受理。\n三、據上論結，本件屬金保法第24條第2項第3款。'])
 assert r['status']=='needs_review' and r['uncertain_codes']==['R03','R07']
def test_multiple_header_numbers_preserved():
 r=classify([H.replace('【115年評字第1號】','【115年評字第0001、0002號】')+'一、按金保法第24條第2項第1款。\n二、本件應不予受理。'])
 assert r['case_numbers']==['115-1','115-2'] and r['status']=='classified'
def test_short_title():
 r=classify([H.replace('不受理決定書','不受理決定')+'一、按金保法第24條第2項第1款。\n二、本件應不予受理。'])
 assert r['r_codes']==['R01'] and r['status']=='classified'


def test_body_and_final_conflict_cannot_be_unioned():
 r=classify([H+'一、按金保法第24條第2項第2款。\n二、本件依金保法第24條第2項第2款應不予受理。\n三、綜上所述，本件非屬金融消費爭議，核屬金保法第24條第2項第1款應不予受理。'])
 assert r['status']=='needs_review' and r['uncertain_codes']==['R01','R02']
def test_article5_negation_not_article24_negation():
 r=classify([H+'一、按金保法第24條第2項第2款。\n二、本件不符合金保法第5條金融消費爭議之定義，是依金保法第24條第2項第2款應不予受理。'])
 assert r['r_codes']==['R02'] and r['status']=='classified'
def test_named_law_ref_context():
 assert citations('依同法第24條第2項第2款為不受理之決定','應認非屬金融消費者保護法第5條所指金融消費爭議。')=={'R02'}


def test_inline_reason_labels_and_same_article():
 assert citations('金保法第24條第2項第1款申請不合程式、第3款未先向金融服務業申訴')=={'R01','R03'}
 assert citations('金保法第24條第2項第7款、同條項第8款及同條項第9款')=={'R07','R08','R09'}
def test_quote_alias():
 assert citations('金融消費者保護法(以下簡稱「金保法」)第24條第2項第2款')=={'R02'}
def test_subject_in_previous_sentence_center_decides():
 r=classify([H+'一、按金保法第24條定有明文。\n二、申請人主張差額，本中心核對卷證。依金保法第24條第2項第8款之規定，應予不受理。'])
 assert r['r_codes']==['R08'] and r['status']=='classified'


def test_final_decision_as_main_text_is_explicit():
 r=classify([H+'一、按金保法第24條定有明文。\n二、本件申請不合程式，依法不受理。\n三、據上論結，爰依金保法第24條第2項第1款規定，決定如主文。'])
 assert r['r_codes']==['R01'] and r['status']=='classified'

def test_long_tentative_reason_is_not_definite_conflict():
 r=classify([H+'一、按金保法第24條第2項第3款。\n二、本件或屬對費用計算方式之定價政策為爭執而為本中心應不予受理事由（金保法第24條第2項第9款），併予敘明。\n三、綜上所述，本件依金保法第24條第2項第3款應不予受理。'])
 assert r['r_codes']==['R03'] and r['uncertain_codes']==['R09']


def test_quoted_number_and_label_without_repeated_item_number():
 r=classify([H+'一、按「金融消費者申請評議有下列情形：一、申請不合程式。…」金保法第24條定有明文。\n二、本件申請不合程式，應不予受理。'])
 assert r['r_codes']==['R01'] and r['status']=='classified'

def test_future_avoidance_advice_is_retained_not_current_ground():
 r=classify([H+'一、按金保法第24條第2項第1款。\n二、本件申請不合程式，應不受理。\n三、如欲另提申請，應由全體繼承人共同提起，方免因當事人不適格而為本中心應不予受理事由（金保法第24條第2項第6款），併附敘明。\n四、綜上所述，本件依金保法第24條第2項第1款應不予受理。'])
 assert r['r_codes']==['R01'] and r['status']=='classified'
 assert any(e['role']=='future_advice' and e['r_codes']==['R06'] for e in r['evidence'])


def test_no_number_final_summary_does_not_conflict_with_two_body_codes():
 r=classify([H+'一、按「六、當事人不適格。」金保法第24條第2項第6款。\n二、本件依金保法第24條第2項第6、9款應不予受理。\n三、據上論結，本件當事人不適格、定價政策，應不予受理，爰依金保法第24條第2項規定決定如主文。'])
 assert r['r_codes']==['R06','R09'] and r['status']=='classified'

def test_opponent_argument_not_center_negative():
 r=classify([H+'一、按金保法第24條第2項第1款。\n二、相對人則以兩造並無任何契約關係，依金保法第24條第2項第6款，本件應不受理等語置辯。\n三、本件申請不合程式，依金保法第24條第2項第1款，應不予受理。'])
 assert r['r_codes']==['R01'] and r['status']=='classified'


def test_generic_list_does_not_force_unapplied_codes():
 r=classify([H+'一、按「金融消費者申請評議有下列各款情形…」金保法第24條第2項第1款及第6款定有明文。\n二、本件依金保法第24條第2項第1款應不予受理。\n三、據上論結，本件依金保法第24條第2項第1款決定如主文。'])
 assert r['r_codes']==['R01'] and r['status']=='classified'
 assert any(e['role']=='first_paragraph' and e['r_codes']==['R01','R06'] for e in r['evidence'])


def test_no_difference_between_cases_not_negation_of_ground():
 r=classify([H+'一、按金保法第24條第2項第7款。\n二、本件與前案並無二致，依金保法第24條第2項第7款應不予受理。'])
 assert r['r_codes']==['R07'] and r['status']=='classified'

def test_literal_introduction_not_overridden_by_partial_label_match():
 r=classify([H+'一、按「一、申請不合程式。六、當事人不適格。」金保法第24條第2項第1款及第6款。\n二、申請人逾期未補正，應認本件評議申請不合程式及當事人為不適格，其評議申請應不予受理。'])
 assert r['r_codes']==['R01','R06'] and r['status']=='classified'

def test_case_ground_without_repeated_inadmissibility_word():
 r=classify([H+'一、按金保法第24條第2項第2款及第9款。\n二、本件係定價政策，核屬金保法第24條第2項第9款之情形。\n三、本件非屬金融消費爭議，核屬金保法第24條第2項第2款，應不予受理。'])
 assert r['r_codes']==['R02','R09'] and r['status']=='classified'

def test_quoted_eighth_item_when_later_number_is_masked():
 r=classify([H+'一、按「八、申請評議事件已經法院判決確定。」金保法第24條第2項第○○○款定有明文。\n二、本件業經法院判決確定，應不予受理。'])
 assert r['r_codes']==['R08'] and r['status']=='classified'


def test_overprinted_section_headings_preserve_all_raw_text():
 from foi_rcode.sections import split_sections
 text='金融消費評議中心不受理決定書【105年評字第212號】\n主文主文主文主文\n申請不受理。\n判斷判斷判斷判斷理由理由理由理由\n一、按金保法第24條第2項第8款。\n二、本件和解成立應不予受理。'
 section=split_sections([text])
 assert section['status']=='segmented'
 assert [s['kind'] for s in section['sections']]==['header','disposition','reasons']
 assert ''.join(sp['text'] for s in section['sections'] for sp in s['spans'])==text
 assert classify([text])['r_codes']==['R08']


def test_bare_article_only_in_trusted_named_law_context():
 assert citations('準此，本件依第24條第2項第2款及第7款不受理。','按金融消費者保護法第24條第2項第7款。')=={'R02','R07'}
 assert citations('依第24條第2項第2款。','民法第23條規定。')==set()

def test_center_scope_adopts_explicit_clause_even_when_discussing_claim():
 r=classify([H+'一、按金保法第24條第2項第2款及第9款。\n二、細繹申請人之主張，無非係爭執利率，核屬定價政策，為首揭金保法第24條第2項第9款之情形。\n三、本件依金保法第24條第2項第2款應不予受理。'])
 assert r['r_codes']==['R02','R09'] and r['status']=='classified'


def test_first_paragraph_can_also_contain_individual_case_application():
 r=classify([H+'一、按金保法第24條第2項第8款。依據申請人評議申請書，主張有二張保單。據此，就第一張保單雙方已和解，核屬金保法第24條第2項第8款之情形，應不予受理。\n二、本件第二張保單依金保法第24條第2項第3款應不予受理。'])
 assert r['r_codes']==['R03','R08'] and r['status']=='classified'

def test_scoped_final_does_not_cancel_other_claim_ground():
 r=classify([H+'一、按金保法第24條第2項第2款及第7款。\n二、本件請求標的一依金保法第24條第2項第2款不受理。\n三、綜上所述，本件請求標的二依金保法第24條第2項第7款應不予受理。'])
 assert r['r_codes']==['R02','R07'] and r['status']=='classified'


def test_adjacent_numbered_items_without_separator():
 assert citations('金保法第24條第2項第1款、第2款第6款')=={'R01','R02','R06'}
