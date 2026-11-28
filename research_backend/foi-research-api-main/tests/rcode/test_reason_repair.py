import pytest
from foi_rcode.core import classify
H="金融消費評議中心不受理決定書【115年評字第1號】判斷理由"
@pytest.mark.parametrize("citation",[
 "金融消費者保護法（下稱金保法）第24條第2項第8款",
 "金融消費者保護法第5條、第24條第1項、第2項第8款",
 "金融消費者保護法第13條第2項、第24條第2項第8款",
 "金融消費者保護法第5條、24條第2項第8款"])
def test_combined_citations(citation):
 r=classify([H+"一、按"+citation+"定有明文。二、本件已和解，應不予受理。"])
 assert r["r_codes"]==["R08"] and r["status"]=="classified"
def test_future_possible_is_not_uncertain_adoption():
 r=classify([H+"一、按金保法第24條第2項第1款。二、請求未來可能發生之理賠，核有金保法第24條第2項第1款，本中心應不予受理。"])
 assert r["r_codes"]==["R01"] and r["status"]=="classified"
def test_later_explicit_reason_when_intro_only_article():
 r=classify([H+"一、按金保法第24條定有明文。二、本件核屬金保法第24條第2項第1款，本中心應不予受理。"])
 assert r["r_codes"]==["R01"] and r["status"]=="classified"
def test_conditional_additional_code():
 r=classify([H+"一、按金保法第24條第2項第1款及第9款。二、本件核屬金保法第24條第2項第1款，本中心應不予受理。三、縱以公司名義申請，本件亦屬金保法第24條第2項第9款，本中心應不予受理。"])
 assert r["r_codes"]==["R01","R09"]
def test_true_negation_and_uncertainty():
 r=classify([H+"一、按金保法第24條第2項第1款。二、本件並無金保法第24條第2項第1款情事。三、本件或屬金保法第24條第2項第9款。"])
 assert r["r_codes"]==[] and r["uncertain_codes"]==["R01","R09"]
def test_other_law_not_inherited():
 r=classify([H+"一、按金融消費者保護法第5條、民法第24條第2項第1款。二、本件不受理。"])
 assert not r["r_codes"]
