from foi_rcode.core import classify
H='金融消費評議中心不受理決定書【115年評字第1號】主文申請不受理。判斷理由'
def test_multiple():
 r=classify([H+'一、按金融消費者保護法第24條第2項第1款、第6款定有明文。二、本件應不予受理。'])
 assert r['r_codes']==['R01','R06']
 assert r['status']=='classified'
def test_other_law():
 r=classify([H+'一、按民法第24條第2項第1款。二、本件應不予受理。'])
 assert r['r_codes']==[] and r['status']=='needs_review'
def test_uncertain_tail():
 r=classify([H+'一、按金保法第24條第2項第3款。二、本件依第3款不受理。三、另或屬金保法第24條第2項第9款。'])
 assert r['r_codes']==['R03'] and r['uncertain_codes']==['R09']
def test_general_list():
 r=classify([H+'一、按金保法第24條第2項第1款、第2款。二、本件僅屬金保法第24條第2項第2款，應不受理。'])
 assert r['r_codes']==['R02']
def test_missing_and_other_type():
 assert classify([''])['status']=='needs_review'
 assert classify(['金融消費評議中心評議決定書'])['status']=='out_of_scope'

def test_evidence_exact_and_no_hash_answers():
 pages=[H+'一、按金保法第24條第2項第1款。\n二、本件應不予受理。']
 result=classify(pages)
 for q in result['evidence']:
  assert pages[q['page']-1][q['start']:q['end']]==q['quote']
 assert result['r_codes']==classify([pages[0].replace('115年評字第1號','115年評字第2943號')])['r_codes']

def test_quoted_enumeration_not_paragraph_boundary():
 r=classify([H+'一、按「一、申請不合程式。二、其他事項。」金保法第24條第2項第1款。二、本件應不受理。'])
 assert r['r_codes']==['R01'] and r['status']=='classified'

def test_conflicting_clauses_not_silently_selected():
 r=classify([H+'一、按金保法第24條第2項第1款。二、本件核屬金保法第24條第2項第2款，應不受理。'])
 assert r['status']=='needs_review' and r['uncertain_codes']==['R01','R02']

def test_extra_code_not_lost():
 r=classify([H+'一、按金保法第24條第2項第1款、第6款。二、本件核屬金保法第24條第2項第1款，應不受理。'])
 assert r['r_codes']==['R01'] and r['uncertain_codes']==['R06']
