"""維護者核准五組／六個細情境，保留原定義與個案證據限制。"""
import pytest
from foi_details.contract import SCENARIOS,effective_rules
from foi_details.procedures import scenario_witness_ids,model_contract,check_values

NEW={
 'R02-S12':('R02','抵押／物上保證爭議','經查，就申請人請求終止物上保證人之部分，實涉最高限額抵押權所衍生之民事糾紛，核非因商品或服務所生之民事爭議。'),
 'R02-S13':('R02','保險代位求償對造','申請人係相對人依保險法第53條行使代位民事求償之對造當事人。'),
 'R02-S14':('R02','私法自治／協議意願','相對人是否與申請人協議內容、如何協議，乃為自由意思之行使，核屬私法自治範疇。'),
 'R02-S15':('R02','股東權利行使','申請人本件所爭執係以銀行之股東身分行使股東權所生爭議。'),
 'R02-S16':('R02','親權／監護財產處分','此事涉申請人及另一監護人就處分未成年子女之財產所生之糾紛，尚與相對人無涉。'),
 'R06-S07':('R06','專業客戶（法人財力門檻）','依申請人提供之資產負債表，其資產總額已達5千萬元以上，堪認申請人就本件爭議已符合上開專業客戶身分之定義，申請人非金保法第4條規定所稱之金融消費者。'),
}

def chunks(text,role='case_fact'):
 return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':role}]

@pytest.mark.parametrize('rid',NEW)
def test_new_approved_rule_reaches_loader_schema_and_evidence(rid):
 code,label,text=NEW[rid]
 assert label in SCENARIOS[code]
 assert any(row['cells'][0]==rid for row in effective_rules(code)['rows'])
 assert scenario_witness_ids(chunks(text),label)==['p1-0']
 schema,instruction=model_contract(code,chunks(text))
 assert label in str(schema)

@pytest.mark.parametrize('rid',NEW)
def test_templates_and_other_case_quotes_cannot_supply_new_scenario(rid):
 _,label,text=NEW[rid]
 assert not scenario_witness_ids(chunks(text,'statute_template'),label)
 assert not scenario_witness_ids(chunks('前案記載：「'+text+'」'),label)

@pytest.mark.parametrize('label,text',[
 ('專業客戶（法人財力門檻）','申請人資產總額535,515,221元。'),
 ('專業客戶（法人財力門檻）','堪認申請人未符合上開專業客戶身分之定義。'),
 ('專業客戶（法人財力門檻）','依申請人提供之資產負債表，其資產總額已達5千萬元，堪認申請人就本件爭議已符合上開專業客戶身分之定義。然本案僅因相對人不是本件義務主體而當事人不適格。'),
 ('股東權利行使','申請人是股東，爭執股票成交價格。'),
 ('親權／監護財產處分','申請人為未成年子女的監護人，請求保險公司給付保險金。'),
 ('私法自治／協議意願','申請人與相對人已經和解協議成立。'),
])
def test_mentions_alone_or_opposite_findings_do_not_match(label,text):
 assert not scenario_witness_ids(chunks(text),label)

def test_new_rule_requires_model_to_select_and_bind_own_evidence():
 from foi_details.contract import FIELDS
 code,label,text=NEW['R02-S14'];cs=chunks(text)
 flags=check_values(code,dict.fromkeys(FIELDS[code]),[],all_chunks=cs)
 assert 'AVAILABLE_SCENARIO_OMITTED:'+label in flags
 schema,_=model_contract(code,cs)
 assert schema['properties']['scenario_selection'].get('minItems',0)>=1
 assert schema['properties']['scenario_support'].get('minItems',0)>=1


@pytest.mark.parametrize('label,text',[
 ('股東權利行使','本件並非以銀行之股東身分行使股東權所生爭議。相對人與申請人間並無商品或服務提供關係，非屬金融消費爭議。'),
 ('抵押／物上保證爭議','本件最高限額抵押權擔保貸款之履約民事糾紛，仍屬金融消費爭議。另申請人要求主管機關行政監督裁罰，本中心不予受理。'),
 ('專業客戶（法人財力門檻）','確認申請人已符合專業客戶身分，惟申請人為自然人，本件並非依法人財力門檻排除。'),
 ('保險代位求償對造','前案認定申請人係相對人依保險法第53條行使代位民事求償之對造當事人。惟本案申請人為保戶請求理賠，前案身分不適用。'),
])
def test_negation_prior_case_and_wrong_identity_cannot_be_forced_into_new_label(label,text):
 from foi_details.procedures import validate
 from foi_details.contract import FIELDS,EXTRACTIVE
 cs=chunks(text);assert not scenario_witness_ids(cs,label)
 code='R06' if label.startswith('專業客戶') else 'R02'
 proposal={'fields':dict.fromkeys(FIELDS[code]),'evidence':{f:[] for f in FIELDS[code]},'missing':[],
  'scenario_selection':[label],'scenario_support':[{'scenario':label,'snippet_ids':['p1-0']}],
  'field_selections':{f:['p1-0'] for f in EXTRACTIVE[code]}}
 if code=='R06':proposal.update(party_selection='申請人',party_evidence=['p1-0'])
 _,_,flags=validate(code,proposal,cs)
 assert 'SCENARIO_ITEM_SUPPORT_REVIEW:'+label in flags


def test_normal_worker_queue_fingerprint_changes_with_rule_overlay(monkeypatch):
 from foi_details.worker import fingerprint
 import foi_details.contract as contract
 current=fingerprint()
 monkeypatch.setattr(contract,'overlay_digest',lambda:'f7812668f56efd9cd22eb6ac7ddb7e1f9e3099366c6bb015a9153335e7c65d4b')
 assert fingerprint()!=current
