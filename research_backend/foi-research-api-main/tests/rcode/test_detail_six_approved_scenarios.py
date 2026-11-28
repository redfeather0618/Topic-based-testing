"""維護者核准六項情境；主表及人工確認保持獨立。"""
import pytest
from foi_details.contract import FIELDS,EXTRACTIVE,SCENARIOS,PROJECT_RULES
from foi_details.pipeline import validate_proposal
from foi_details.procedures import model_contract

INHERIT='繼承／遺囑執行或遺產管理爭議'
NO_SERVICE='與本案相對人間無金融商品或服務關係'
UNCONFIRMED='無法確認具體金融消費爭議'
PROFESSIONAL='專業投資人，不具本項金融消費者身分'
DEATH='身故致當事人能力欠缺'
LABOUR='內部行政、經營管理或人事事項'

def chunks(text,role='case_fact'):
 return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':role}]

def proposal(code,labels):
 p={'fields':dict.fromkeys(FIELDS[code]),'evidence':{f:[] for f in FIELDS[code]},'scenario_selection':labels,'scenario_support':[{'scenario':x,'snippet_ids':['p1-0']} for x in labels],'field_selections':{f:[] if f=='適用條件' else ['p1-0'] for f in EXTRACTIVE[code]}}
 if code=='R06':p.update(party_selection='申請人',party_evidence=['p1-0'])
 return p

def test_approved_overlay_keeps_existing_names_and_ids():
 assert PROJECT_RULES['version']=='procedure-scenarios-v5'
 assert (len(SCENARIOS['R02']),len(SCENARIOS['R06']),len(SCENARIOS['R09']))==(26,8,4)
 assert next(r for r in PROJECT_RULES['rules'] if r['rule_id']=='R02-S01')['name']==LABOUR
 assert PROJECT_RULES['approval_scope']=='本機細表程序情境；不修改Google Sheet或正式映射'

@pytest.mark.parametrize('code,label,text',[
 ('R02',LABOUR,'本件爭執員工房貸條件，核其性質應屬勞資糾紛，非屬金融消費爭議。'),
 ('R02',INHERIT,'本件實為申請人是否得以遺囑執行人名義執行遺囑之爭議，並非金融商品服務所生之民事爭議。'),
 ('R02',NO_SERVICE,'相對人並非本件事故之保險人，與申請人間亦無任何商品或服務提供關係，本件非屬金融消費爭議。'),
 ('R02',UNCONFIRMED,'本件主張之保單並非有效保單，尚難認存在金融消費爭議具體情事，本中心應不予受理。'),
 ('R06',PROFESSIONAL,'申請人曾申請成為專業投資人。申請人就本件爭議之商品，即非金融消費者保護法所稱之金融消費者，而有當事人不適格之情事。'),
 ('R06',DEATH,'申請人提出評議後身故，申請人自該日起即無權利能力亦無當事人能力，實有當事人不適格之情形。'),
])
def test_six_approved_scenarios_use_real_source_not_free_text(code,label,text):
 fields,evidence,flags=validate_proposal(code,proposal(code,[label]),chunks(text))
 assert flags==[]
 assert fields['程序情境類型']==label and fields['判斷理由']==text
 assert all(text[e['start']:e['end']]==e['quote'] for e in evidence)
 schema,instruction=model_contract(code,chunks(text))
 assert label in schema['properties']['scenario_selection']['items']['enum']
 assert '六項核准' in instruction

@pytest.mark.parametrize('code,label,text',[
 ('R02',LABOUR,'申請人是員工，爭議為一般保險金給付。'),
 ('R02',INHERIT,'申請人為遺囑執行人，本件係銀行錯誤匯款之金融服務爭議。'),
 ('R02',NO_SERVICE,'相對人已向申請人提供金融商品服務，申請人爭執履約情形。'),
 ('R02',UNCONFIRMED,'本件保險事故尚未發生。'),
 ('R06',PROFESSIONAL,'商品文宣載明僅供專業投資人，未記載申請人之實際身分認定。'),
 ('R06',DEATH,'被保險人已身故，申請人係受益人，當事人適格。'),
])
def test_background_or_keywords_alone_do_not_prove_new_scenario(code,label,text):
 assert validate_proposal(code,proposal(code,[label]),chunks(text))[2]

def test_statutory_template_cannot_support_new_scenario():
 text='專業投資人非金融消費者；申請人就本件商品非金融消費者。'
 assert validate_proposal('R06',proposal('R06',[PROFESSIONAL]),chunks(text,'statute_template'))[2]

def test_professional_companion_does_not_erase_existing_right_holder():
 text='申請人曾申請成為專業投資人。申請人並非商品之申購者，爭執他人間之法律關係。系爭商品僅限於專業投資人申購，亦非金保法所稱之金融消費者，申請人當事人不適格。'
 old='申請人不是該項請求的權利主體'
 fields,_,flags=validate_proposal('R06',proposal('R06',[old,PROFESSIONAL]),chunks(text))
 assert flags==[] and fields['程序情境類型']==old+'；'+PROFESSIONAL
 assert 'AVAILABLE_SCENARIO_OMITTED:'+PROFESSIONAL in validate_proposal('R06',proposal('R06',[old]),chunks(text))[2]
 assert 'AVAILABLE_SCENARIO_OMITTED:'+old in validate_proposal('R06',proposal('R06',[PROFESSIONAL]),chunks(text))[2]

def test_unknown_dispute_is_separate_from_future_event():
 text='因未提出足資認定之資料，本件既無從認定確屬金融消費爭議。'
 assert validate_proposal('R02',proposal('R02',['本項具體金融消費爭議尚未發生']),chunks(text))[2]
 assert validate_proposal('R02',proposal('R02',[UNCONFIRMED]),chunks(text))[2]==[]

def test_approved_inheritance_no_longer_blanket_rejected():
 text='本件實涉及管理遺產之行為，為執行遺囑衍生之糾紛，核非金融消費爭議。'
 assert validate_proposal('R02',proposal('R02',[INHERIT]),chunks(text))[2]==[]

def test_new_r02_candidate_can_span_adjacent_source_chunks():
 texts=['本件實涉及管理遺','產行為，核非金融消費爭議。'];cs=[];start=0
 for text in texts:
  cs.append({'snippet_id':f'p1-{start}','page':1,'start':start,'end':start+len(text),'text':text,'context_role':'case_fact'});start+=len(text)
 schema,_=model_contract('R02',cs)
 assert INHERIT in schema['properties']['scenario_selection']['items'].get('enum',[])

def test_independent_later_pricing_claim_does_not_block_labour_evidence():
 from foi_details.procedures import chunks_for,exclusive_other_code
 text='本件評議申請之爭議，應屬勞資糾紛，非屬金融消費爭議，本中心應不受理。另申請人主張費率過高，核屬定價政策，依金融消費者保護法第24條第2項第9款亦應不予受理。'
 span={'page':1,'start':0,'end':len(text),'text':text}
 cs=chunks_for({'sections':[{'kind':'reasons','spans':[span]}]})
 assert len(cs)==2
 assert ''.join(c['text'] for c in cs)==text
 assert not exclusive_other_code(cs[0]['text'],'R02')
 assert exclusive_other_code(cs[1]['text'],'R02')
 schema,_=model_contract('R02',cs)
 assert LABOUR in schema['properties']['scenario_selection']['items'].get('enum',[])

def test_no_split_inside_original_quote():
 from foi_details.procedures import chunks_for
 text='申請人請求記載：「另申請人主張損害賠償」，中心認定本件為一般給付爭議。'
 span={'page':1,'start':0,'end':len(text),'text':text}
 assert len(chunks_for({'sections':[{'kind':'reasons','spans':[span]}]}))==1

def test_inheritance_qualification_is_not_just_background_status():
 text='準此，本件爭議之核心乃繼承權資格是否存在及遺囑效力等情，兩造間之爭執核屬民法繼承權資格認定爭議，尚非金融商品所生之消費爭議。'
 assert validate_proposal('R02',proposal('R02',[INHERIT]),chunks(text))[2]==[]

def test_applicant_own_professional_application_title_can_support_candidate():
 text='申請人填寫「專業投資人申請/變更申請書」。從而，申請人就投資之系爭商品，即非屬金融消費者保護法所稱之金融消費者，而有當事人不適格之情事。'
 schema,_=model_contract('R06',chunks(text))
 assert PROFESSIONAL in schema['properties']['scenario_selection']['items'].get('enum',[])
 assert validate_proposal('R06',proposal('R06',[PROFESSIONAL]),chunks(text))[2]==[]

def test_other_case_professional_application_is_not_current_identity():
 text='前案申請人填寫「專業投資人申請/變更申請書」。本案申請人並非商品申購者，即非屬金融消費者保護法所稱之金融消費者，當事人不適格。'
 schema,_=model_contract('R06',chunks(text))
 assert PROFESSIONAL not in schema['properties']['scenario_selection']['items'].get('enum',[])
 assert validate_proposal('R06',proposal('R06',[PROFESSIONAL]),chunks(text))[2]
 assert not any(f.startswith('AVAILABLE_SCENARIO_OMITTED:'+PROFESSIONAL) for f in validate_proposal('R06',proposal('R06',['申請人不是該項請求的權利主體']),chunks(text))[2])

def test_center_expressly_adopts_same_event_prior_identity_for_current_case():
 text='申請人曾以相同事實及理由提出評議。細繹前案與本案評議申請書，前後爭議之商品同為系爭保單，且前案因申請人成為專業投資人，故申請人即非金保法所稱之金融消費者。綜上，本件評議申請核有當事人不適格之情事。'
 schema,_=model_contract('R06',chunks(text))
 assert PROFESSIONAL in schema['properties']['scenario_selection']['items'].get('enum',[])
 assert validate_proposal('R06',proposal('R06',[PROFESSIONAL]),chunks(text))[2]==[]

def test_center_case_analysis_after_legal_template_is_not_discarded():
 from foi_details.procedures import chunks_for
 text='三、按民法規定。經查，本中心細繹申請人所提卷附資料，本件爭議之核心為繼承權資格是否存在。'
 span={'page':1,'start':0,'end':len(text),'text':text}
 cs=chunks_for({'sections':[{'kind':'reasons','spans':[span]}]})
 assert any(c['context_role']=='case_fact' and '繼承權資格' in c['text'] for c in cs)

def test_other_case_quoted_analysis_does_not_end_statutory_template():
 from foi_details.procedures import chunks_for
 text='三、按最高法院判決：「經查，本中心細繹申請人資料，本件涉及繼承爭議。」意旨參照。'
 span={'page':1,'start':0,'end':len(text),'text':text}
 assert all(c['context_role']=='statute_template' for c in chunks_for({'sections':[{'kind':'reasons','spans':[span]}]}))

def test_normal_build_receives_approved_rules_and_preserves_multicode_main(synthetic_rule_snapshot):
 import copy
 from foi_details.pipeline import build
 from foi_details.source import load_source,RuleSource
 from foi_details.provider import Candidate
 src=load_source();src=RuleSource(src.fingerprint,src.snapshot,src.rules,[],src.conflicts)
 text='本件實涉及管理遺產之行為，核非金融消費爭議。另一項爭執核屬定價政策。'
 doc='doc-'+'a'*64
 result={'document_id':doc,'pdf_sha256':'a'*64,'version':'rcode-full-reasons-10','r_codes':['R02','R09'],'uncertain_codes':[],'case_numbers':['999-999'],'status':'classified'}
 before=copy.deepcopy(result)
 sections={'document_id':doc,'pdf_sha256':'a'*64,'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]}
 seen=[]
 def provider(code,cs,rules):
  assert rules['rule_version'].startswith('procedure-scenarios-v5:')
  if code=='R02':assert any(r['cells'][0]=='R02-S09' for r in rules['rows'])
  seen.append(code)
  return Candidate(proposal(code,[INHERIT] if code=='R02' else ['定價政策範圍']),[])
 outcome=build(result,sections,src,provider)
 assert seen==['R02','R09'] and result==before
 assert all(not [f for f in i['qc_flags'] if f!='CASE_SCOPE_UNCONFIRMED'] for i in outcome['items'])
 assert all(i['human_review_status']=='not_performed' and i['formal_case_mapping'] is False for i in outcome['items'])

@pytest.mark.parametrize('text',[
 '申請人並非專業投資人。惟申請人亦非系爭商品之申購者，即非屬金融消費者保護法所稱之金融消費者，本件當事人不適格。',
 '申請人曾以相同事實及理由提出評議。細繹前案與本案評議申請書，前後爭議之商品同為系爭保單。前案因申請人成為專業投資人，故申請人即非金保法所稱之金融消費者。惟前案身分認定不適用於本案，本件僅因申請人並非受益人而有當事人不適格之情事。',
])
def test_denied_or_not_adopted_professional_identity_cannot_pass(text):
 schema,_=model_contract('R06',chunks(text))
 assert PROFESSIONAL not in schema['properties']['scenario_selection']['items'].get('enum',[])
 assert validate_proposal('R06',proposal('R06',[PROFESSIONAL]),chunks(text))[2]
 assert not any(f.startswith('AVAILABLE_SCENARIO_OMITTED:'+PROFESSIONAL) for f in validate_proposal('R06',proposal('R06',['申請人不是該項請求的權利主體']),chunks(text))[2])

@pytest.mark.parametrize('subject',[
 '申請人之父為被保險人，身故後即無權利能力。',
 '申請人主張其父身故後即無權利能力。',
 '申請人於其父身故後提出申請，其父死亡即無權利能力。',
])
def test_relative_death_is_not_applicant_death(subject):
 text=subject+'申請人並非受益人，故本件申請人當事人不適格。'
 schema,_=model_contract('R06',chunks(text))
 assert DEATH not in schema['properties']['scenario_selection']['items'].get('enum',[])
 assert validate_proposal('R06',proposal('R06',[DEATH]),chunks(text))[2]

def test_product_restriction_without_applicant_identity_does_not_force_companion():
 text='申請人並非商品之申購者，爭執他人間之法律關係。系爭商品僅限於專業投資人申購，亦非金保法所稱之金融消費者，申請人當事人不適格。'
 assert validate_proposal('R06',proposal('R06',[PROFESSIONAL]),chunks(text))[2]
 assert not any(f.startswith('AVAILABLE_SCENARIO_OMITTED:'+PROFESSIONAL) for f in validate_proposal('R06',proposal('R06',['申請人不是該項請求的權利主體']),chunks(text))[2])

@pytest.mark.parametrize('subject',['申請人之父已申請成為專業投資人。','申請人稱其父已申請成為專業投資人。'])
def test_relative_professional_status_is_not_applicant_status(subject):
 text=subject+'申請人並非商品申購者，即非金保法所稱之金融消費者，當事人不適格。'
 assert PROFESSIONAL not in model_contract('R06',chunks(text))[0]['properties']['scenario_selection']['items'].get('enum',[])

def test_same_applicant_professional_application_after_comma_is_valid():
 text='申請人投保系爭保單前，即向相對人申請成為專業投資人，故申請人就本件商品非金保法所稱之金融消費者。'
 assert PROFESSIONAL in model_contract('R06',chunks(text))[0]['properties']['scenario_selection']['items'].get('enum',[])

def test_small_reference_pools_use_finite_unique_sets_for_model_grammar():
 text='本件無從認定確屬金融消費爭議，依第24條第2項第2款不受理。'
 schema,_=model_contract('R02',chunks(text))
 for field in ('本次請求範圍','判斷理由','適用條件'):
  spec=schema['properties']['field_selections']['properties'][field]
  assert spec.get('enum') is not None
  assert ['p1-0'] in spec['enum']
  assert all(len(v)==len(set(v)) for v in spec['enum'])
  assert ['p1-0','p1-0'] not in spec['enum']
 # 原文驗證本身仍拒絕重複，不在回答後去重或改答案。
 bad=proposal('R02',[UNCONFIRMED]);bad['field_selections']['本次請求範圍']=['p1-0','p1-0']
 assert 'INVALID_EVIDENCE_REFERENCE:本次請求範圍' in validate_proposal('R02',bad,chunks(text))[2]

def test_professional_proof_options_include_applicant_identity_context():
 from foi_details.procedures import scenario_witness_ids
 texts=['申請人於','108年7月12日填寫「專業投資人申請/變更申請書」。從而，申請人就系爭商品非金保法所稱之金融消費者，當事人不適格。']
 cs=[];start=0
 for t in texts:cs.append({'snippet_id':f'p1-{start}','page':1,'start':start,'end':start+len(t),'text':t,'context_role':'case_fact'});start+=len(t)
 schema,_=model_contract('R06',cs);variants=schema['properties']['scenario_support']['items']['oneOf'];mapping={c['snippet_id']:c for c in cs}
 options=next(v['properties']['snippet_ids']['enum'] for v in variants if v['properties']['scenario']['enum']==[PROFESSIONAL])
 assert options
 assert all(scenario_witness_ids([mapping[s] for s in ids],PROFESSIONAL) for ids in options)

@pytest.mark.parametrize('bound',[0,3,True])
def test_provider_attempt_bound_cannot_be_unlimited(bound):
 from foi_details.provider import OllamaProvider
 with pytest.raises(ValueError):OllamaProvider(max_attempts=bound)

def test_one_extra_attempt_does_not_silently_make_two_model_calls(monkeypatch):
 import json
 import foi_details.provider as mod
 calls=[]
 class Response:
  def __init__(self,value):self.value=value
  def __enter__(self):return self
  def __exit__(self,*args):pass
  def read(self,*args):return json.dumps(self.value).encode()
 def fake(request,**kwargs):
  if isinstance(request,str):return Response({'models':[{'name':'qwen3.5:9b','digest':'a'*64}]})
  calls.append(request)
  return Response({'message':{'content':'{}'},'done':True})
 monkeypatch.setattr(mod,'urlopen',fake)
 candidate=mod.OllamaProvider(max_attempts=1)('R02',chunks('本案尚難認存在金融消費爭議具體情事。'),{'title':'單元測試規則','rows':[]})
 assert len(calls)==len(candidate.attempts)==1
