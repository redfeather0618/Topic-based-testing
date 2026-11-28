from foi_rcode.core import classify
H="金融消費評議中心不受理決定書【115年評字第1號】\n主文\n申請不受理。\n判斷理由\n"
def test_later_addition_without_repeated_subject():
 r=classify([H+"一、按金保法第24條定有明文。\n二、本件依金保法第24條第2項第1款不受理。\n三、又細繹本件爭執為定價政策。依金保法第24條第2項第9款，亦應不予受理。"])
 assert r['r_codes']==['R01','R09'] and r['status']=='classified'
def test_same_law_cross_page():
 r=classify([H+"一、按金融消費者保護法第13條。又同法第24條第2項第5款。\n二、本件逾期，依同法第24條第2項第5款應不予受理。\n三、據上論結，本件不受理，依金融消費者保護法第24條", "-第2頁，共2頁-\n第2項第5款決定如主文。"])
 assert r['r_codes']==['R05'] and r['status']=='classified'
def test_closing_not_used():
 r=classify([H+"一、按金保法第24條第2項第1款。\n二、本件不受理。\n中華民國115年1月1日\n金保法第24條第2項第9款，本中心不受理。"])
 assert r['r_codes']==['R01']
def test_same_law_cannot_cross_other_law():
 r=classify([H+"一、按金融消費者保護法第13條。\n二、民法第24條。依同法第24條第2項第9款，本件不受理。"])
 assert 'R09' not in r['r_codes']


def test_claim_description_before_explicit_center_adoption():
 r=classify([H+"一、按金保法第24條第2項第1款、第2款及第6款。\n二、本件核有金保法第24條第2項第1款及第6款之情，本中心應不予受理。\n三、另就申請人主張調查行政事項，核其性質非屬金融消費爭議，準此，依金保法第24條第2項第2款之規定，本中心亦應不予受理。"])
 assert r['r_codes']==['R01','R02','R06'] and r['status']=='classified'
 assert any('第2款' in q['quote'] and q['role']=='case_conclusion' for q in r['evidence'])

def test_party_quote_cannot_supply_center_adoption():
 r=classify([H+"一、按金保法第24條第2項第1款。\n二、申請人主張「準此，依金保法第24條第2項第2款之規定，本中心亦應不予受理。」\n三、本件依金保法第24條第2項第1款應不予受理。"])
 assert 'R02' not in r['r_codes']

def test_conflicting_current_reason_and_final_conclusion_preserved():
 r=classify([H+"一、按金保法第24條第2項第3款。\n二、本件未先申訴，核屬金保法第24條第2項第7款，應不予受理。\n三、據上論結，本件屬金保法第24條第2項第3款之情形。"])
 assert r['status']=='needs_review' and r['uncertain_codes']==['R03','R07']
