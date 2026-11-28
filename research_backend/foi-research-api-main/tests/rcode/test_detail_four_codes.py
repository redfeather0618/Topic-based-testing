"""新四碼獨立契約、來源承接與嚴格原文驗證。"""
import json
from pathlib import Path
import pytest
from foi_details.pipeline import build,validate_proposal
from foi_details.source import load_source,RuleSource

def source_chunks(text):
 return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]

def test_all_nine_codes_without_changing_human_annotation_api():
 from foi_details.contract import FIELDS
 from foi_api.annotations_import import FIELDS as legacy
 assert set(FIELDS)=={f'R{i:02}' for i in range(1,10)}
 assert set(legacy)=={'R03','R04','R05','R07','R08'}

def test_r01_human_rows_loaded_and_kept_without_model(synthetic_rule_snapshot):
 src=load_source();cases=[c for c in src.cases if c.get('details',{}).get('R01',{}).get('source_row')]
 assert len(cases)==1
 for case in cases:
  text='本案程序事實。';doc='doc-'+'a'*64
  result={'document_id':doc,'pdf_sha256':'a'*64,'version':'rcode-full-reasons-10','r_codes':['R01'],'uncertain_codes':[],'case_numbers':[case['annotation_document_id']],'status':'classified'}
  sections={'document_id':doc,'pdf_sha256':'a'*64,'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]}
  def forbidden(*args):raise AssertionError('人工資料不能重跑模型')
  item=build(result,sections,src,forbidden)['items'][0]
  assert item['result_source']=='human_existing' and item['fields']==case['details']['R01']['fields']
  assert item['attempts']==[] and item['formal_case_mapping'] is False
  assert item['source_review_completed']==(case['details']['R01']['annotation_status']==case['details']['R01']['review_status']=='已完成')

def test_local_rule_authority_does_not_rewrite_sheet_status(synthetic_rule_snapshot):
 src=load_source()
 for code in ['R02','R06','R09']:
  assert src.rules[code]['authority']=='maintainer_approved_project_overlay'
  assert src.rules[code]['source_sheet_status']=='尚未定版'
  assert src.rules[code]['rule_version'].startswith('procedure-scenarios-v5:')
  assert src.conflicts[code]['blocking'] is False

def proposal_r01(initial,correction,final):
 fields={'初始程式缺失':initial,'補正結果':correction,'最終剩餘缺失':final}
 return {'fields':fields,'evidence':{k:['p1-0'] for k in fields},'missing':[]}

def test_r01_partial_requires_removed_defect_and_remaining_defect():
 text='申請人請求標的不明確，欠缺身分證明文件；補正後已提供身分證，仍未具體說明請求金額。'
 good=proposal_r01('請求標的不明確；欠缺身分證明文件','部分補正','請求標的不明確')
 assert validate_proposal('R01',good,source_chunks(text))[2]==[]
 bad=proposal_r01('請求標的不明確','部分補正','請求標的不明確')
 assert 'R01_CORRECTION_CONFLICT:補正結果' in validate_proposal('R01',bad,source_chunks(text))[2]

@pytest.mark.parametrize('field,value',[('補正結果','補正完成'),('初始程式缺失','沒有資料'),('最終剩餘缺失','無法判斷')])
def test_r01_rejects_invented_enums(field,value):
 p=proposal_r01('請求標的不明確','未補正','請求標的不明確');p['fields'][field]=value
 assert any('ENUM' in f for f in validate_proposal('R01',p,source_chunks('本件請求標的不明確，申請人未補正。'))[2])

def test_new_code_missing_source_stays_review():
 from foi_details.contract import FIELDS
 p={'fields':dict.fromkeys(FIELDS['R02']),'evidence':{k:[] for k in FIELDS['R02']},'missing':[],'field_selections':{},'scenario_support':[]}
 assert validate_proposal('R02',p,source_chunks('資料不足。'))[2]

@pytest.mark.parametrize('code',['R01','R02','R06','R09'])
def test_api_models_allow_new_codes(code):
 from foi_details.review_models import Filters
 assert Filters(r_code=code).r_code==code


def scenario_proposal(code,text,label):
 from foi_details.contract import FIELDS,EXTRACTIVE
 fields=dict.fromkeys(FIELDS[code])
 if code=='R06':fields['不適格對象']='申請人'
 return {'fields':fields,'evidence':{f:['p1-0'] for f in fields},'missing':[],'scenario_selection':[label],'scenario_support':[{'scenario':label,'snippet_ids':['p1-0']}],'field_selections':{f:[] if f=='適用條件' else ['p1-0'] for f in EXTRACTIVE[code]}}

@pytest.mark.parametrize('code,text,label',[
 ('R02','本件請求裁罰，實係主管機關行政監督權限。','要求主管機關行政監督或裁罰'),
 ('R06','本件申請人並非身故保險金受益人，其請求不適格。','申請人不是該項請求的權利主體'),
 ('R09','本件費率爭執核屬定價政策，應不受理。','定價政策範圍')])
def test_new_scenario_roundtrip_and_per_item_support(code,text,label):
 p=scenario_proposal(code,text,label);fields,evidence,flags=validate_proposal(code,p,source_chunks(text))
 assert flags==[] and fields['程序情境類型']==label and fields['判斷理由']==text
 assert all(text[e['start']:e['end']]==e['quote'] for e in evidence)
 p['scenario_support']=[]
 assert 'SCENARIO_ITEM_SUPPORT_MISSING:程序情境類型' in validate_proposal(code,p,source_chunks(text))[2]


def test_statute_template_cannot_support_case_scenario():
 text='定價政策應不受理。';p=scenario_proposal('R09',text,'定價政策範圍');chunks=source_chunks(text);chunks[0]['context_role']='statute_template'
 assert validate_proposal('R09',p,chunks)[2]


def test_condition_cannot_be_dropped():
 text='縱認申請人主張成立，本件仍屬定價政策。';p=scenario_proposal('R09',text,'定價政策範圍')
 assert 'CONDITION_SCOPE_MISSING:適用條件' in validate_proposal('R09',p,source_chunks(text))[2]


def test_no_free_rewrite_of_source_fields():
 text='本件費率爭執屬定價政策。';p=scenario_proposal('R09',text,'定價政策範圍');p['fields']['判斷理由']='完全不同的說法'
 assert 'FIELD_MUST_USE_SELECTION:判斷理由' in validate_proposal('R09',p,source_chunks(text))[2]


def test_unknown_scenario_is_rejected():
 text='本案資料不足。';p=scenario_proposal('R09',text,'不明原因全部歸此類')
 assert validate_proposal('R09',p,source_chunks(text))[2]


def test_r01_unnotified_requires_positive_evidence():
 p=proposal_r01('請求標的不明確','未通知補正','請求標的不明確')
 assert 'CORRECTION_EVIDENCE_REVIEW:補正結果' in validate_proposal('R01',p,source_chunks('本件請求標的不明確，未載通知日期。'))[2]


def test_paragraph_roles_preserve_exact_positions():
 from foi_details.procedures import chunks_for
 text='一、按定價政策應不受理。二、本件費率爭執屬定價政策。'
 sections={'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}],'paragraphs':[{'spans':[{'page':1,'start':0,'end':14,'text':text[:14]}]},{'spans':[{'page':1,'start':14,'end':len(text),'text':text[14:]}]}]}]}
 chunks=chunks_for(sections)
 assert chunks[0]['context_role']=='statute_template'
 assert all(text[c['start']:c['end']]==c['text'] for c in chunks)


def test_project_overlay_changes_job_fingerprint(monkeypatch):
 from foi_details import worker,contract
 before=worker.fingerprint();monkeypatch.setattr(contract,'overlay_digest',lambda:'changed')
 assert worker.fingerprint()!=before


def test_new_rules_reject_silent_runtime_edit(monkeypatch):
 from foi_details import contract
 monkeypatch.setattr(contract,'overlay_digest',lambda:'changed')
 with pytest.raises(ValueError,match='RESTART_REQUIRED'):contract.effective_rules('R02')


def test_model_schema_keeps_extractive_fields_null_and_multi_subject():
 from foi_details.procedures import model_contract
 schema,prompt=model_contract('R06',source_chunks('申請人非事故受害人，相對人未提供本案服務，申請人及相對人均有當事人不適格。'))
 assert schema['properties']['fields']['properties']['判斷理由']=={'type':'null'}
 assert '雙方' in schema['properties']['party_selection']['enum']
 assert schema['properties']['scenario_selection']['maxItems']>1
 assert 'scenario_support' in schema['required']


def test_statute_can_support_legal_basis_but_not_case_decision():
 from foi_details.contract import EXTRACTIVE
 text='本件保費爭執核屬定價政策。';law='第24條第2項第9款規定。'
 chunks=source_chunks(text)+[{'snippet_id':'p2-0','page':2,'start':0,'end':len(law),'text':law,'context_role':'statute_template'}]
 p=scenario_proposal('R09',text,'定價政策範圍');p['field_selections']['適用依據']=['p2-0'];p['evidence']['適用依據']=['p2-0']
 assert validate_proposal('R09',p,chunks)[2]==[]


def test_r01_request_list_missing_support_not_limited_to_exact_phrase():
 text='本件申請人未提出具體、明確且適於強制執行之請求標的、身分證明文件，通知後逾期未補正。'
 p=proposal_r01('請求標的不明確；欠缺身分證明文件','未補正','請求標的不明確；欠缺身分證明文件')
 assert validate_proposal('R01',p,source_chunks(text))[2]==[]


def test_pdf_header_number_prevents_wrong_human_case_reuse(synthetic_rule_snapshot):
 src=load_source();case=next(c for c in src.cases if c.get('details',{}).get('R01',{}).get('fields'));src.cases=[case]
 doc='doc-'+'a'*64;text='本件請求標的不明確，申請人未補正。'
 result={'document_id':doc,'pdf_sha256':'a'*64,'version':'rcode-full-reasons-10','r_codes':['R01'],'uncertain_codes':[],'case_numbers':[case['annotation_document_id']],'analysis_case_numbers':['999-999'],'status':'classified'}
 sections={'document_id':doc,'pdf_sha256':'a'*64,'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]}
 item=build(result,sections,src,lambda *a:proposal_r01('請求標的不明確','未補正','請求標的不明確'))['items'][0]
 assert item['result_source']=='automatic_draft' and item['case_id'] is None


@pytest.mark.parametrize('code',['R01','R02','R06','R09'])
def test_model_selects_facts_before_declaring_missing(code):
 from foi_details.procedures import model_contract
 schema,_=model_contract(code,source_chunks('本件程序事實。'))
 keys=list(schema['properties'])
 assert (keys[-1]=='missing') if code=='R01' else ('missing' not in keys)
 assert keys[0] in ('initial_defects','scenario_selection')


def test_r06_cannot_drop_opponent_when_source_says_both():
 text='申請人非事故受害人，相對人未提供本案服務，申請人及相對人均有當事人不適格。'
 p=scenario_proposal('R06',text,'申請人不是該項請求的權利主體')
 assert 'PARTY_SCOPE_CONFLICT:不適格對象' in validate_proposal('R06',p,source_chunks(text))[2]


def test_revision_accepts_legal_absence_and_law_basis_only_for_new_codes():
 from foi_details.review_validation import validate_revision
 text='本件費率爭執核屬定價政策。';law='第24條第2項第9款規定。';doc='doc-'+'a'*64
 fields={'程序情境類型':'定價政策範圍','本次請求範圍':text,'判斷理由':text,'適用條件':None,'適用依據':law}
 sections={'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text},{'page':2,'start':0,'end':len(law),'text':law}]}]}
 evidence=[{'document_id':doc,'pdf_sha256':'a'*64,'section_sha256':'b'*64,'page':page,'start':0,'end':len(quote),'quote':quote,'field_names':names,'context_role':role} for page,quote,names,role in [(1,text,['程序情境類型','本次請求範圍','判斷理由'],'current_basis'),(2,law,['適用依據'],'statute_template')]]
 body={'proposed_fields':fields,'evidence':evidence,'null_reasons':{'適用條件':'legal_absence'},'change_reasons':{},'unresolved_reasons':[],'scope_notes':'僅本項費率請求'}
 baseline={'r_code':'R09','document_id':doc,'pdf_sha256':'a'*64,'section_sha256':'b'*64}
 assert validate_revision(body,baseline,{'sections':sections},fields)[1]==[]


def test_r01_candidates_do_not_offer_defects_without_factual_source():
 from foi_details.procedures import model_contract
 text='本件未提出具體請求標的及身分證明文件，通知後未補正。'
 schema,_=model_contract('R01',source_chunks(text))
 choices=set(v for branch in schema.get('oneOf',[schema]) for v in (branch['properties']['initial_defects'].get('items',{}).get('enum',[]) or branch['properties']['initial_defects'].get('enum',[[]])[0]))
 assert '欠缺評議申請書' not in choices and '欠缺簽名或蓋章' not in choices
 assert '請求標的不明確' in choices and '欠缺身分證明文件' in choices


def test_source_scope_choices_exclude_statute_but_basis_retains_it():
 from foi_details.procedures import model_contract
 chunks=source_chunks('本案費率爭執。')+[{'snippet_id':'p2-0','page':2,'start':0,'end':7,'text':'法條模板文字。','context_role':'statute_template'}]
 schema,_=model_contract('R09',chunks)
 assert 'p2-0' not in schema['properties']['field_selections']['properties']['本次請求範圍']['items']['enum']
 assert 'p2-0' in schema['properties']['field_selections']['properties']['適用依據']['items']['enum']


def test_projection_completeness_has_one_source_of_truth():
 text='本件費率爭執屬定價政策。';p=scenario_proposal('R09',text,'定價政策範圍');p.pop('missing')
 assert validate_proposal('R09',p,source_chunks(text))[2]==[]
 p['field_selections']['判斷理由']=[]
 assert 'FIELD_UNRESOLVED:判斷理由' in validate_proposal('R09',p,source_chunks(text))[2]


def test_r01_does_not_silently_omit_explicit_initial_defect():
 text='本件未提出具體請求標的及身分證明文件。本中心通知補正，惟申請人逾期未補正。'
 p=proposal_r01('欠缺身分證明文件','未補正','欠缺身分證明文件')
 assert any(f.startswith('R01_AVAILABLE_DEFECT_OMITTED:') for f in validate_proposal('R01',p,source_chunks(text))[2])


def test_r06_party_choices_follow_explicit_case_subject():
 from foi_details.procedures import model_contract
 text='本件應由全體繼承人共同請求。職故，申請人提起本件評議申請，核屬當事人不適格。'
 schema,_=model_contract('R06',source_chunks(text))
 assert schema['properties']['party_selection']['enum']==['申請人']


def test_r01_identity_documents_do_not_imply_other_procedure_materials():
 text='本件請求標的尚非具體明確，亦未檢附除戶戶籍資料、全體繼承人之身分證明文件、繼承系統表。本中心通知補正，申請人逾期未補正。'
 p=proposal_r01('請求標的不明確；欠缺身分證明文件','未補正','請求標的不明確；欠缺身分證明文件')
 assert validate_proposal('R01',p,source_chunks(text))[2]==[]


def test_quoted_prior_case_does_not_force_current_party():
 from foi_details.procedures import model_contract
 text='前案記載：「職故，申請人提起本件評議申請，核屬當事人不適格。」本案當事人範圍另待確認。'
 schema,_=model_contract('R06',source_chunks(text))
 assert None in schema['properties']['party_selection']['enum']


def test_prior_case_role_cannot_remove_current_opponent_choice():
 from foi_details.procedures import model_contract
 text='前案記載：「職故，申請人提起本件評議申請，核屬當事人不適格。」本案相對人未提供本項金融服務，其並非適格對象。'
 schema,_=model_contract('R06',source_chunks(text))
 assert '相對人' in schema['properties']['party_selection']['enum']


R06_BOTH_TEXT='本件申請人亦非系爭事故之受害人，相對人亦未提供金融商品或服務予申請人，故申請人及相對人均有當事人不適格之情形。'


def test_r06_model_candidates_require_current_factual_support():
 from foi_details.procedures import model_contract
 schema,_=model_contract('R06',source_chunks(R06_BOTH_TEXT))
 candidates=schema['properties']['scenario_selection']['items']['enum']
 assert '必要共同權利人未全體申請' not in candidates
 assert set(candidates)=={'申請人不是該項請求的權利主體','相對人不是該項爭議的適格對象'}
 assert schema['properties']['party_evidence']['minItems']==1
 assert schema['properties']['party_evidence']['items']['enum']==['p1-0']
 assert list(schema['properties']).index('party_evidence')==list(schema['properties']).index('party_selection')+1


def test_r06_explicit_party_evidence_projects_only_model_selected_source():
 p=scenario_proposal('R06',R06_BOTH_TEXT,'申請人不是該項請求的權利主體')
 p['scenario_selection'].append('相對人不是該項爭議的適格對象')
 p['scenario_support'].append({'scenario':'相對人不是該項爭議的適格對象','snippet_ids':['p1-0']})
 p['fields']['不適格對象']=None;p['party_selection']='雙方';p['evidence']['不適格對象']=[];p['party_evidence']=['p1-0']
 fields,evidence,flags=validate_proposal('R06',p,source_chunks(R06_BOTH_TEXT))
 assert flags==[] and fields['不適格對象']=='雙方'
 assert any(e['fields']==['不適格對象'] and e['quote']==R06_BOTH_TEXT for e in evidence)
 p['party_evidence']=[]
 assert 'FIELD_EVIDENCE_MISSING:不適格對象' in validate_proposal('R06',p,source_chunks(R06_BOTH_TEXT))[2]
 p['party_evidence']=['made-up']
 assert 'INVALID_EVIDENCE_REFERENCE:不適格對象' in validate_proposal('R06',p,source_chunks(R06_BOTH_TEXT))[2]


def test_r06_prior_quote_does_not_offer_inheritance_scenario():
 from foi_details.procedures import model_contract
 text='前案記載：「須由全體繼承人共同請求。」'+R06_BOTH_TEXT
 schema,_=model_contract('R06',source_chunks(text))
 assert '必要共同權利人未全體申請' not in schema['properties']['scenario_selection']['items']['enum']


def test_r06_prompt_revision_participates_in_job_fingerprint(monkeypatch):
 import foi_details.procedures as procedures
 from foi_details.worker import fingerprint
 before=fingerprint()
 monkeypatch.setattr(procedures,'R06_CONTRACT_VERSION','test-changed')
 assert before!=fingerprint()


def test_r06_role_proof_cannot_bypass_total_anchor_limit():
 chunks=[{'snippet_id':f'p1-{n}','page':1,'start':n*200,'end':n*200+len(R06_BOTH_TEXT),'text':R06_BOTH_TEXT,'context_role':'case_fact'} for n in range(11)]
 p=scenario_proposal('R06',R06_BOTH_TEXT,'申請人不是該項請求的權利主體')
 ids=[c['snippet_id'] for c in chunks]
 p['evidence']={f:ids[:5] for f in p['fields']}
 p['field_selections']['本次請求範圍']=ids[5:10]
 p['field_selections']['判斷理由']=ids[:5]
 p['fields']['不適格對象']=None;p['party_selection']='雙方';p['party_evidence']=ids[10:]
 assert 'EVIDENCE_LIMIT' in validate_proposal('R06',p,chunks)[2]


def test_scenario_name_internal_punctuation_is_not_a_separator():
 p=scenario_proposal('R02','本件涉及公司內部人事管理。','內部行政、經營管理或人事事項')
 assert validate_proposal('R02',p,source_chunks('本件涉及公司內部人事管理。'))[2]==[]


def test_mixed_law_and_case_paragraph_keeps_exact_fact_offsets():
 from foi_details.procedures import chunks_for
 t='三、次按父母共同行使權利。經查，本案僅由母親代理，通知補正同意書，迄未補正。'
 sec={'sections':[{'kind':'reasons','paragraphs':[{'spans':[{'page':1,'start':30,'end':30+len(t),'text':t}]}]}]}
 chunks=chunks_for(sec);facts=[c for c in chunks if c['context_role']=='case_fact']
 assert facts and facts[0]['text'].startswith('經查，本案')
 assert facts[0]['start']==30+t.index('經查')
 assert ''.join(c['text'] for c in chunks)==t
 assert chunks[0]['context_role']=='statute_template'


def test_no_contract_subject_and_private_dispute_are_existing_scenarios():
 from foi_details.procedures import model_contract
 t='本件申請人與相對人間並無何契約關係，即無請求評議之資格，應由保戶主張。'
 schema,_=model_contract('R06',source_chunks(t))
 assert '申請人不是該項請求的權利主體' in schema['properties']['scenario_selection']['items']['enum']
 assert schema['properties']['party_selection']['enum']==['申請人']
 p=scenario_proposal('R02','本件係與業務員間之私人糾紛，未購買任何金融商品。','私人往來且非金融業職務行為')
 assert validate_proposal('R02',p,source_chunks('本件係與業務員間之私人糾紛，未購買任何金融商品。'))[2]==[]


def test_general_consent_duty_is_not_actual_missing_consent():
 from foi_details.procedures import model_contract
 t='受輔助人應以自己名義提出評議申請，並獲共同輔助人同意。是輔助人以自己名義代替受輔助人提出評議申請，有當事人不適格之情事。'
 schema,_=model_contract('R06',source_chunks(t))
 assert '未具備法定必要同意要件' not in schema['properties']['scenario_selection']['items'].get('enum',[])
 assert schema['properties']['party_selection']['enum']==['申請人']


def test_explicit_applicant_role_does_not_offer_projection_null():
 from foi_details.procedures import model_contract
 schema,_=model_contract('R06',source_chunks('本件申請人僅一人提出評議申請，非以全體繼承人申請，本件申請人有當事人不適格。'))
 assert schema['properties']['party_selection']['enum']==['申請人']


def test_conditional_tail_cannot_drop_its_antecedent():
 from foi_details.procedures import check_values
 text='本件未以全體繼承人為申請人提起評議，亦屬當事人不適格。'
 p=scenario_proposal('R06',text,'必要共同權利人未全體申請')
 fields,evidence,_=validate_proposal('R06',p,source_chunks(text));fields['適用條件']=text
 evidence.append({'quote':text,'fields':['適用條件'],'context_role':'case_fact'})
 chunks=source_chunks('倘若申請人係欲主張亡者身故後之權利義務，')+source_chunks(text)
 assert 'CONDITION_ANTECEDENT_MISSING:適用條件' in check_values('R06',fields,evidence,all_chunks=chunks)


def test_actual_consent_contrast_remains_supported():
 from foi_details.procedures import model_contract
 t='申請人應以自己名義提出評議，並獲輔助人同意，始為適格之當事人。惟申請人僅以自己名義提出評議申請，核有當事人不適格。'
 schema,_=model_contract('R06',source_chunks(t))
 assert '未具備法定必要同意要件' in schema['properties']['scenario_selection']['items']['enum']


def test_correction_evidence_choices_exclude_summary_without_correction():
 from foi_details.procedures import model_contract
 chunks=source_chunks('經查本案未獲申請人補正。')+[{'snippet_id':'p2-0','page':2,'start':0,'end':len('本件申請不合程式。'),'text':'本件申請不合程式。','context_role':'case_fact'}]
 schema,_=model_contract('R01',chunks)
 assert schema['properties']['evidence']['properties']['補正結果']['items']['enum']==['p1-0']
 assert schema['properties']['evidence']['properties']['補正結果']['maxItems']==1


@pytest.mark.parametrize('text',[
 '被保險人方為慰問金請求權人，亦無第三人直接請求權之適用，是第三人即申請人直接請求給付，核屬當事人不適格。',
 '申請人係為保單之被保險人，故申請人請求退還保險費及給付解約金，核屬當事人不適格。',
 '申請人要非接受相對人提供金融商品或服務之人，核有當事人不適格。'])
def test_r06_existing_rights_category_covers_different_claims(text):
 from foi_details.procedures import model_contract
 schema,_=model_contract('R06',source_chunks(text))
 assert '申請人不是該項請求的權利主體' in schema['properties']['scenario_selection']['items'].get('enum',[])
 assert schema['properties']['party_selection']['enum']==['申請人']


def test_r02_administrative_payment_and_r01_unsigned_notice():
 p=scenario_proposal('R02','本案如何給付理賠支票等行政事項。','內部行政、經營管理或人事事項')
 assert validate_proposal('R02',p,source_chunks('本案如何給付理賠支票等行政事項。'))[2]==[]
 from foi_details.procedures import PATTERNS
 import re
 assert re.search(PATTERNS['欠缺簽名或蓋章'],'本件未簽署姓名。')
 assert re.search(PATTERNS['請求標的不明確'],'本中心通知補正具體之請求標的。')


def test_role_candidate_can_cross_contiguous_source_chunks():
 from foi_details.procedures import model_contract
 a='申請人係為系爭保單之被保險人，於事故時享有請求權。';b='故申請人請求退還保險費及給付解約金，核屬當事人不適格。'
 cs=source_chunks(a)+[{'snippet_id':f'p1-{len(a)}','page':1,'start':len(a),'end':len(a)+len(b),'text':b,'context_role':'case_fact'}]
 schema,_=model_contract('R06',cs)
 assert '申請人不是該項請求的權利主體' in schema['properties']['scenario_selection']['items'].get('enum',[])


def test_notice_alone_does_not_prove_partial_correction():
 t='本件請求不明確，欠缺簽名，本中心通知補正，申請人迄今仍未補正。'
 p=proposal_r01('請求標的不明確；欠缺簽名或蓋章','部分補正','請求標的不明確')
 assert 'CORRECTION_RESPONSE_MISSING:補正結果' in validate_proposal('R01',p,source_chunks(t))[2]


def test_witness_window_never_marks_unmatched_neighbor_as_support():
 from foi_details.procedures import witness_ids
 a='未簽署姓名。';b='本中心通知補正具體請求標的。'
 chunks=source_chunks(a)+[{'snippet_id':f'p1-{len(a)}','page':1,'start':len(a),'end':len(a)+len(b),'text':b,'context_role':'case_fact'}]
 assert witness_ids(chunks,r'未簽署姓名')==['p1-0']


def test_reverse_subject_and_scenario_party_must_agree():
 from foi_details.procedures import model_contract
 text='系爭保單之要、被保險人均為甲○○，並非申請人，申請人有當事人不適格。'
 schema,_=model_contract('R06',source_chunks(text))
 assert '申請人不是該項請求的權利主體' in schema['properties']['scenario_selection']['items'].get('enum',[])
 p=scenario_proposal('R06','相對人未提供本案金融商品，故非適格對象。','相對人不是該項爭議的適格對象')
 assert 'PARTY_SCENARIO_CONFLICT:不適格對象' in validate_proposal('R06',p,source_chunks('相對人未提供本案金融商品，故非適格對象。'))[2]


def test_r01_no_response_cannot_choose_partial_from_notice():
 from foi_details.procedures import model_contract
 schema,_=model_contract('R01',source_chunks('申請人未檢附身分證，本中心通知補正，申請人逾期未補正。'))
 allowed=set(v for branch in schema.get('oneOf',[schema]) for v in branch['properties']['fields']['properties']['補正結果']['enum'])
 assert '部分補正' not in allowed and '補正不足' not in allowed and '未補正' in allowed


def test_r01_uncorrected_arrays_are_joint_choices_not_server_overwrite():
 from foi_details.procedures import model_contract
 schema,_=model_contract('R01',source_chunks('本件請求不明確，未簽名，通知後未補正。'))
 assert schema['oneOf']
 for variant in schema['oneOf']:
  p=variant['properties']
  assert p['initial_defects']['enum']==p['remaining_defects']['enum']


def test_prior_case_cannot_force_r01_defects_or_support_them():
 from foi_details.procedures import model_contract
 t='前案記載：「申請人未簽名，通知後未補正。」本件未檢附身分證明文件，經通知後未補正。'
 schema,_=model_contract('R01',source_chunks(t))
 for branch in schema.get('oneOf',[schema]):
  choices=branch['properties']['initial_defects']
  assert '欠缺簽名或蓋章' not in choices.get('items',{}).get('enum',[]) and all('欠缺簽名或蓋章' not in v for v in choices.get('enum',[]))
 p=proposal_r01('欠缺簽名或蓋章；欠缺身分證明文件','未補正','欠缺簽名或蓋章；欠缺身分證明文件')
 assert any('欠缺簽名或蓋章' in f for f in validate_proposal('R01',p,source_chunks(t))[2])


def test_named_agent_as_opponent_and_full_authority_name():
 from foi_details.procedures import model_contract
 t='申請人請求業務員甲君賠償，惟業務員甲君並非銀行業、保險業及其他公告金融服務業，核屬當事人不適格。'
 s,_=model_contract('R06',source_chunks(t))
 assert '相對人不是該項爭議的適格對象' in s['properties']['scenario_selection']['items'].get('enum',[])
 assert s['properties']['party_selection']['enum']==['相對人']
 t='本件請求懲處，實為金融監督管理委員會行政督導、裁罰之行政手段。'
 p=scenario_proposal('R02',t,'要求主管機關行政監督或裁罰')
 assert validate_proposal('R02',p,source_chunks(t))[2]==[]


def test_actual_reply_with_unchanged_single_defect_is_not_partial():
 from foi_details.procedures import model_contract
 t='本件請求不明確，經通知，雖申請人提出補正資料，仍未補正具體請求標的。'
 s,_=model_contract('R01',source_chunks(t));assert '部分補正' not in s['properties']['fields']['properties']['補正結果']['enum']
 p=proposal_r01('請求標的不明確','未補正','請求標的不明確')
 assert 'CORRECTION_RESPONSE_CONFLICT:補正結果' in validate_proposal('R01',p,source_chunks(t))[2]
 p['fields']['補正結果']='補正不足'
 assert validate_proposal('R01',p,source_chunks(t))[2]==[]


def test_mixed_law_qualifier_does_not_hide_current_applicant():
 from foi_details.procedures import chunks_for
 t='五、再按保險法說明。惟本件申請人均非系爭契約之要、被保險人，核屬當事人不適格。'
 sec={'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(t),'text':t}]}]}
 cs=chunks_for(sec)
 assert any(c['context_role']=='case_fact' and c['text'].startswith('惟本件') for c in cs)


def test_response_schema_excludes_no_response_and_transaction_party_is_supported():
 from foi_details.procedures import model_contract
 t='本件請求不明確，雖申請人提出補正資料，仍未補正具體請求標的。'
 s,_=model_contract('R01',source_chunks(t))
 assert '未補正' not in s['properties']['fields']['properties']['補正結果']['enum']
 t='申請人並非系爭商品之申購者，據以爭執他人間之法律關係，並非適格之當事人。'
 s,_=model_contract('R06',source_chunks(t))
 assert '申請人不是該項請求的權利主體' in s['properties']['scenario_selection']['items'].get('enum',[])


def test_known_rights_reason_does_not_hide_approved_professional_companion():
 text='申請人曾申請成為專業投資人。本案申請人並非商品之申購者。系爭商品僅限於專業投資人申購，亦非金保法所稱之金融消費者，核屬當事人不適格。'
 p=scenario_proposal('R06',text,'申請人不是該項請求的權利主體')
 assert 'AVAILABLE_SCENARIO_OMITTED:專業投資人，不具本項金融消費者身分' in validate_proposal('R06',p,source_chunks(text))[2]


def test_notification_absence_cannot_be_invented_after_actual_notice():
 from foi_details.procedures import model_contract
 t='本中心通知補正，申請人提出補正資料，仍未補正具體請求標的。'
 s,_=model_contract('R01',source_chunks(t))
 assert '未通知補正' not in s['properties']['fields']['properties']['補正結果']['enum']


def test_claim_uncertainty_is_not_applicant_intent_and_personal_data_is_not_person_party():
 from foi_details.procedures import model_contract
 t='相對人無法提出核對明細，故請求確認申請人與第三人間和解與理賠不重疊，申請人請求不明確，通知後未補正。'
 s,_=model_contract('R01',source_chunks(t))
 choices=set(x for b in s.get('oneOf',[s]) for x in (b['properties']['initial_defects'].get('items',{}).get('enum',[]) or b['properties']['initial_defects'].get('enum',[[]])[0]))
 assert '申請意思表示不明確' not in choices
 t='本件涉及相對人經營管理、企業文化、內部檢討及個人資料保護處理依據等事項。'
 s,_=model_contract('R02',source_chunks(t));choices=s['properties']['scenario_selection']['items'].get('enum',[])
 assert '相對人為個人、非金融服務業之爭議' not in choices
 assert '內部行政、經營管理或人事事項' in choices


def test_r02_scenario_proof_is_bound_to_its_matching_fact():
 from foi_details.procedures import model_contract
 a='本件爭執公司內部人事管理。';b='本件另請求給付醫療費用。'
 cs=source_chunks(a)+[{'snippet_id':'p2-0','page':2,'start':0,'end':len(b),'text':b,'context_role':'case_fact'}]
 s,_=model_contract('R02',cs)
 variants=s['properties']['scenario_support']['items']['oneOf']
 assert variants[0]['properties']['snippet_ids']['enum']==[['p1-0']]


def test_concrete_other_defect_and_unobserved_correction_are_not_invented():
 from foi_details.procedures import model_contract
 t='本件提出申請時已死亡，因欠缺評議申請之當事人能力而不合程式。'
 s,_=model_contract('R01',source_chunks(t));p=s['properties']
 assert p['initial_defects']['items']['enum']==['其他程式缺失']
 assert '未補正' not in p['fields']['properties']['補正結果']['enum']


def test_explicit_claim_and_required_records_cannot_be_omitted():
 t='申請書未記載具體請求標的及提出相關證據資料，本中心通知補正，迄未補正。'
 p=proposal_r01('欠缺簽名或蓋章','未補正','欠缺簽名或蓋章')
 flags=validate_proposal('R01',p,source_chunks(t))[2]
 assert 'R01_AVAILABLE_DEFECT_OMITTED:初始程式缺失:請求標的不明確' in flags
 assert 'R01_AVAILABLE_DEFECT_OMITTED:初始程式缺失:欠缺其他必要佐證資料' in flags


def test_legal_representation_alone_is_not_missing_consent_document():
 from foi_details.procedures import model_contract
 t='尚未提出法定代理人之委任文件，尚難確認本人提出評議申請之意思。'
 s,_=model_contract('R01',source_chunks(t))
 assert '欠缺必要同意文件' not in s['properties']['initial_defects']['items']['enum']


def test_unknown_correction_is_valid_draft_but_never_verified_completion():
 from foi_details.procedures import model_contract
 t='本件因欠缺評議申請之當事人能力而不合程式。'
 p=proposal_r01('其他程式缺失','無法判斷','其他程式缺失')
 assert 'SOURCE_OBSERVATION_UNAVAILABLE:補正結果' in validate_proposal('R01',p,source_chunks(t))[2]
 s,_=model_contract('R01',source_chunks(t))
 assert s['properties']['evidence']['properties']['補正結果']['minItems']==1


def test_five_explicit_unremedied_defects_keep_joint_schema():
 from foi_details.procedures import model_contract
 t='申請書未簽名、未檢附身分證，無法確認申請人評議意思，未記載具體請求標的及提出相關證據資料。本中心通知補正，迄未補正。'
 s,_=model_contract('R01',source_chunks(t))
 assert 'oneOf' in s
 assert all(len(v['properties']['initial_defects']['enum'][0])==5 for v in s['oneOf'])


def test_explicit_unresolved_application_intent_after_reply_is_not_omitted():
 t='本中心通知補正，嗣申請人提出補正資料，尚難確認乙君提起本件評議之意思。'
 p=proposal_r01('欠缺代理或授權文件','補正不足','欠缺代理或授權文件')
 flags=validate_proposal('R01',p,source_chunks(t))[2]
 assert 'R01_AVAILABLE_DEFECT_OMITTED:最終剩餘缺失:申請意思表示不明確' in flags
 assert 'R01_AVAILABLE_DEFECT_OMITTED:初始程式缺失:申請意思表示不明確' not in flags


@pytest.mark.parametrize('notice_text',['通知申請人提出補正資料','函請申請人提供補正文件','要求申請人提出補正資料','通知申請人於○年○月○日回文'])
def test_request_to_submit_is_not_actual_correction_response(notice_text):
 from foi_details.procedures import has_correction_response,model_contract
 t='本件申請人未檢附身分證明文件。本中心'+notice_text+'，惟申請人迄今仍未補正。'
 assert not has_correction_response(t)
 p=proposal_r01('欠缺身分證明文件','補正不足','欠缺身分證明文件')
 assert 'CORRECTION_RESPONSE_MISSING:補正結果' in validate_proposal('R01',p,source_chunks(t))[2]
 s,_=model_contract('R01',source_chunks(t))
 variants=s.get('oneOf',[s])
 assert all('未補正' in v['properties']['fields']['properties']['補正結果']['enum'] for v in variants)


def test_shouan_is_statute_template_not_case_fact():
 from foi_details.procedures import chunks_for
 t='一、首按，金融消費者申請評議有下列各款情形之一者。'
 cs=chunks_for({'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(t),'text':t}]}]})
 assert cs[0]['context_role']=='statute_template'


def test_r06_explicit_non_right_holder_cannot_be_omitted():
 t='申請人係身故保險金受益人，就生存保險金之給付，即非有請求權之人。甲死亡後應以全體繼承人為申請人。'
 p=scenario_proposal('R06',t,'必要共同權利人未全體申請')
 assert 'AVAILABLE_SCENARIO_OMITTED:申請人不是該項請求的權利主體' in validate_proposal('R06',p,source_chunks(t))[2]


def test_r09_cannot_bind_exclusive_r02_claim_reason():
 t='本項入帳時間涉及內部行政作業，依金融消費者保護法第24條第2項第2款，就此部分應不予受理。'
 p=scenario_proposal('R09',t,'定價政策範圍')
 assert 'OTHER_CODE_EVIDENCE:本次請求範圍' in validate_proposal('R09',p,source_chunks(t))[2]


def test_own_name_instead_of_assisted_party_is_right_holder_scenario():
 from foi_details.procedures import model_contract
 t='輔助人之一甲以自己名義代替受輔助宣告人乙提出評議申請，有當事人不適格之情事，依金融消費者保護法第24條第2項第6款不予受理。'
 s,_=model_contract('R06',source_chunks(t))
 assert '申請人不是該項請求的權利主體' in s['properties']['scenario_selection']['items'].get('enum',[])


@pytest.mark.parametrize('reply',['申請人雖於109年2月3日提出申訴狀補充說明','雖然申請人於○年○月○日回文'])
def test_actual_reply_without_word_correction_is_response(reply):
 from foi_details.procedures import has_correction_response
 t='本中心通知補正具體請求，'+reply+'，惟仍未補正請求標的。'
 assert has_correction_response(t)
 p=proposal_r01('請求標的不明確','未補正','請求標的不明確')
 assert 'CORRECTION_RESPONSE_CONFLICT:補正結果' in validate_proposal('R01',p,source_chunks(t))[2]


@pytest.mark.parametrize('negative',['未回文','尚未回函','不曾回文','未提出申訴狀補充說明','未回文補正'])
def test_negative_reply_is_not_actual_response(negative):
 from foi_details.procedures import has_correction_response
 t='本件未檢附身分證明文件。本中心通知補正，申請人於期限內'+negative+'，迄未補正。'
 assert not has_correction_response(t)
 p=proposal_r01('欠缺身分證明文件','補正不足','欠缺身分證明文件')
 assert 'CORRECTION_RESPONSE_MISSING:補正結果' in validate_proposal('R01',p,source_chunks(t))[2]


def test_reminder_to_submit_is_not_actual_correction_response():
 from foi_details.procedures import has_correction_response
 t='申請人來電詢問補正事項，本中心致電申請人提醒提出補正資料，惟申請人逾期並未補正。'
 assert not has_correction_response(t)


def test_unremedied_explicit_procedural_requests_are_all_initial_defects():
 from foi_details.procedures import model_contract
 t='請求未具體明確，本中心通知申請人於函到十日內補正具體請求標的及提出身分證正反面影本和相關佐證資料，惟申請人迄未補正，核屬申請不合程式。'
 s,_=model_contract('R01',source_chunks(t))
 assert 'oneOf' in s
 wanted={'請求標的不明確','欠缺身分證明文件','欠缺其他必要佐證資料'}
 assert all(wanted<=set(v['properties']['initial_defects']['enum'][0]) for v in s['oneOf'])


def test_optional_agent_instruction_is_not_actual_missing_authorization():
 from foi_details.procedures import model_contract
 t='本件未具體說明請求，本中心通知補正，如有委任代理人之需求，請檢附委任書。惟未補正。'
 s,_=model_contract('R01',source_chunks(t));variants=s.get('oneOf',[s])
 for v in variants:
  spec=v['properties']['initial_defects']
  assert not any('欠缺代理或授權文件' in values for values in spec.get('enum',[]))
  assert '欠缺代理或授權文件' not in spec.get('items',{}).get('enum',[])


def test_optional_agent_clause_preserves_following_independent_fact():
 from foi_details.procedures import r01_fact_view
 t='如有委任代理人之需求，請檢附委任書，另申請人未檢附身分證明文件。'
 assert '未檢附身分證明文件' in r01_fact_view(t)
 assert '委任書' not in r01_fact_view(t)


def test_missing_signed_copy_is_not_missing_application_itself():
 from foi_details.procedures import model_contract
 t='申請人提出線上申請，未提出經其簽名或蓋章之評議申請書，嗣申請人提出補充資料，仍未於評議申請書簽名。'
 s,_=model_contract('R01',source_chunks(t))
 assert '欠缺評議申請書' not in s['properties']['initial_defects']['items']['enum']


@pytest.mark.parametrize('t',['嗣申請人提出補充資料，惟仍未補正。','然申請人補正資料記載請求標的，仍未明確。'])
def test_actual_supplement_and_recorded_reply_are_response(t):
 from foi_details.procedures import has_correction_response
 assert has_correction_response(t)


def test_explicit_absence_of_received_correction_allows_unremedied():
 from foi_details.procedures import model_contract
 t='申請人請求標的不明確，本中心通知補正，惟仍未收受申請人補正之資料。'
 s,_=model_contract('R01',source_chunks(t));variants=s.get('oneOf',[s])
 assert any('未補正' in v['properties']['fields']['properties']['補正結果']['enum'] for v in variants)


@pytest.mark.parametrize('t',['申請人未提出具體請求事項，本中心通知補正，迄未補正。','請求標的亦非具體、明確，本中心通知補正，迄未補正。'])
def test_explicit_claim_defect_cannot_be_omitted_from_initial_schema(t):
 from foi_details.procedures import model_contract
 s,_=model_contract('R01',source_chunks(t));variants=s.get('oneOf',[s])
 assert all(all('請求標的不明確' in v for v in variant['properties']['initial_defects']['enum']) for variant in variants)


def test_generic_request_for_supporting_material_does_not_prove_necessary_defect():
 from foi_details.procedures import model_contract
 t='申請人之請求不明確，本中心通知補正具體請求標的及相關佐證資料，惟未獲補正，故因請求標的不明確而不受理。'
 s,_=model_contract('R01',source_chunks(t));variants=s.get('oneOf',[s])
 for v in variants:
  spec=v['properties']['initial_defects']
  assert '欠缺其他必要佐證資料' not in spec.get('items',{}).get('enum',[])
  assert not any('欠缺其他必要佐證資料' in row for row in spec.get('enum',[]))


def test_no_submission_through_applicant_is_not_response():
 from foi_details.procedures import has_correction_response
 assert not has_correction_response('本中心通知申請人補正，惟未經申請人提出補正資料。')
