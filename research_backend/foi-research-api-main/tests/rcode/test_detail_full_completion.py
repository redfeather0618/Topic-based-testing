"""全量銜接發現的Schema形狀相容性，不引入案件答案。"""
import pytest
from foi_details.tasks import task_schema,tasks_for,schema_errors

@pytest.mark.parametrize('index,key,field,expected',[
 (0,'initial_defects','初始程式缺失',['請求標的不明確']),
 (-1,'remaining_defects','最終剩餘缺失',['請求標的不明確','欠缺身分證明文件']),
])
def test_enum_only_defect_array_survives_temporal_projection(index,key,field,expected):
 text='本中心通知申請人補正具體請求標的，嗣經申請人提出補充資料，惟請求標的仍不明確，亦未檢附身分證正反面影本。'
 chunks=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]
 schema={'properties':{'fields':{'properties':{field:{'type':'null'}}},key:{'type':'array','enum':[['請求標的不明確'],['請求標的不明確','欠缺身分證明文件']]}}}
 spec=task_schema('R01',tasks_for('R01')[index],schema,chunks)
 answer={'fields':{field:None},'evidence':{field:['p1-0']},key:expected}
 assert not schema_errors(answer,spec)
from foi_details.contract import FIELDS
from foi_details.pipeline import validate_proposal
from foi_details.procedures import model_contract

BOTH='經查，相對人僅為招攬行為，並無保險理賠給付義務，自非本件理賠爭議適格之當事人。又申請人自陳受益人為其弟弟，申請人亦非保險理賠適格之請求權人，併附敘明。'
def role_chunks(text):return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]
def role_raw(labels,party):
 return {'fields':dict.fromkeys(FIELDS['R06']),'evidence':{f:[] for f in FIELDS['R06']},'scenario_selection':labels,'scenario_support':[{'scenario':label,'snippet_ids':['p1-0']} for label in labels],'field_selections':{'本次請求範圍':['p1-0'],'判斷理由':['p1-0'],'適用條件':[]},'party_selection':party,'party_evidence':['p1-0']}

def test_separate_adopted_role_findings_preserve_both_parties():
 labels=['申請人不是該項請求的權利主體','相對人不是該項爭議的適格對象']
 raw=role_raw(labels,'雙方');cs=role_chunks(BOTH)
 assert not validate_proposal('R06',raw,cs)[2]
 schema,_=model_contract('R06',cs)
 assert '雙方' in schema['properties']['party_selection']['enum']
 assert schema['properties']['party_evidence']['minItems']==1

def test_incomplete_scenario_cannot_hide_explicit_both_role_findings():
 raw=role_raw([],'申請人')
 assert 'PARTY_SCOPE_CONFLICT:不適格對象' in validate_proposal('R06',raw,role_chunks(BOTH))[2]

def test_one_party_finding_and_two_party_names_do_not_prove_both():
 text='經查，相對人並無保險理賠給付義務，自非本件理賠爭議適格之當事人，應不予受理。申請人為本案保險受益人。'
 raw=role_raw(['相對人不是該項爭議的適格對象'],'雙方')
 assert 'PARTY_EVIDENCE_REVIEW:不適格對象' in validate_proposal('R06',raw,role_chunks(text))[2]
@pytest.mark.parametrize('claimed',[
 '相對人主張申請人亦非保險理賠適格之請求權人，惟本中心認定申請人為受益人，得請求保險金。',
 '前案認定申請人亦非保險理賠適格之請求權人；本案申請人已成為受益人，得請求保險金。',
])
def test_unadopted_or_prior_role_is_not_current_both(claimed):
 text='經查，相對人並無保險理賠給付義務，自非本件理賠爭議適格之當事人。'+claimed
 raw=role_raw(['申請人不是該項請求的權利主體','相對人不是該項爭議的適格對象'],'雙方')
 assert validate_proposal('R06',raw,role_chunks(text))[2]
 schema,_=model_contract('R06',role_chunks(text))
 assert schema['properties']['party_selection']['enum']!=['雙方']

def test_both_role_evidence_covers_each_separate_finding():
 first='經查，相對人均有當事人不適格。';second='又申請人亦非保險理賠適格之請求權人。'
 cs=[{'snippet_id':'a','page':1,'start':0,'end':len(first),'text':first,'context_role':'case_fact'},
     {'snippet_id':'b','page':1,'start':100,'end':100+len(second),'text':second,'context_role':'case_fact'}]
 schema,_=model_contract('R06',cs)
 assert schema['properties']['party_selection']['enum']==['雙方']
 from foi_details.tasks import schema_errors
 assert not schema_errors(['a','b'],schema['properties']['party_evidence'])

def test_stage_tasks_do_not_inherit_whole_table_cross_field_branches():
 text='本件申請人未檢附委任書，本中心通知補正，嗣經申請人提出補充資料，惟難以確認申請人本人提起評議之意思。'
 cs=role_chunks(text);schema,_=model_contract('R01',cs)
 spec=task_schema('R01',tasks_for('R01')[0],schema,cs)
 answer={'fields':{'初始程式缺失':None},'evidence':{'初始程式缺失':['p1-0']},'initial_defects':['欠缺代理或授權文件']}
 assert not schema_errors(answer,spec)
 fields={'初始程式缺失':'欠缺代理或授權文件','最終剩餘缺失':'申請意思表示不明確','補正結果':'無法判斷'}
 from foi_details.procedures import check_values
 flags=check_values('R01',fields,[{**cs[0],'quote':text,'fields':list(fields)}],all_chunks=cs)
 assert not any(f.startswith('R01_AVAILABLE_DEFECT_OMITTED:初始程式缺失:申請意思') for f in flags)
def test_prior_role_context_across_snippets_cannot_become_current_finding():
 from foi_details.procedures import scenario_witness_ids
 a='經查，相對人並無保險理賠給付義務，自非本件理賠爭議適格之當事人。前案認定：'
 b='申請人亦非保險理賠適格之請求權人；本案申請人已成為受益人，得請求保險金。'
 cs=[{'snippet_id':'a','page':1,'start':0,'end':len(a),'text':a,'context_role':'case_fact'},
     {'snippet_id':'b','page':1,'start':len(a),'end':len(a+b),'text':b,'context_role':'case_fact'}]
 assert not scenario_witness_ids(cs,'申請人不是該項請求的權利主體')
def test_mixed_source_and_workflow_errors_are_not_reported_as_pure_missing_data():
 from foi_details.validation_summary import summarize
 flags=['CASE_SCOPE_UNCONFIRMED','DATE_SOURCE_INCOMPLETE:center_received','FIELD_EVIDENCE_MISSING:60日期限起算類型']
 result=summarize(flags)
 assert result['kind']=='workflow_review'
 assert result['needs_review'] is True
 assert 'FIELD_EVIDENCE_MISSING:60日期限起算類型' in result['flags']

def test_source_conditions_and_pass_remain_distinct():
 from foi_details.validation_summary import summarize
 assert summarize(['DATE_CALENDAR_UNKNOWN:business_reply','DATE_SOURCE_INCOMPLETE:center_received'])['kind']=='source_conditions_review'
 assert summarize(['CASE_SCOPE_UNCONFIRMED'])['kind']=='technical_pass'
 assert summarize(['SOURCE_OBSERVATION_UNAVAILABLE:補正結果','R01_FINAL_NEW_DEFECT_REVIEW:最終剩餘缺失'])['needs_review'] is True
def test_normal_pipeline_exposes_same_validation_summary_without_model():
 from foi_details.pipeline import build
 doc='doc-'+'a'*64
 classification={'document_id':doc,'pdf_sha256':doc[4:],'version':'test','status':'classified','r_codes':['R01'],'uncertain_codes':[],'case_numbers':['115-1']}
 sections={'document_id':doc,'pdf_sha256':doc[4:],'sections':[]}
 result=build(classification,sections,None,None)
 summary=result['items'][0]['validation_summary']
 assert summary['kind']=='workflow_review' and summary['needs_review']
 assert 'RULE_SOURCE_UNAVAILABLE' in summary['flags']
@pytest.mark.parametrize('text',[
 '申請人迄未補正具體請求標的。',
 '實無從得知其具體請求為何。',
 '難認申請人之請求已為具體、明確、特定且適於強制執行。',
])
def test_explicit_request_defect_equivalents(text):
 import re
 from foi_details.procedures import PATTERNS
 assert re.search(PATTERNS['請求標的不明確'],text)

def test_no_retrieval_hit_keeps_unclear_but_blocks_unsupported_yes():
 from foi_details.provider import OllamaProvider
 text='本件程序情境仍待依規則與原文逐項辨識。';cs=role_chunks(text)
 schema,_,_=OllamaProvider().prepare('R02',cs,{'title':'規則','rows':[]})
 spec=task_schema('R02',tasks_for('R02')[0],schema,cs)
 answer={'fields':{'程序情境類型':None},'evidence':{'程序情境類型':[]},'scenario_selection':['內部行政、經營管理或人事事項'],'scenario_support':[{'scenario':'內部行政、經營管理或人事事項','snippet_ids':['p1-0']}]}
 from tests.rcode.test_scenario_decision_task import scenario_answer
 assert schema_errors(scenario_answer('R02',answer['scenario_selection'],{'內部行政、經營管理或人事事項':['p1-0']}),spec)
 unclear=scenario_answer('R02',[],{})
 for value in unclear['scenario_decisions'].values():value['decision']='UNCLEAR'
 assert not schema_errors(unclear,spec)
 raw={'fields':dict.fromkeys(FIELDS['R02']),'evidence':{f:[] for f in FIELDS['R02']},**{k:answer[k] for k in ('scenario_selection','scenario_support')},'field_selections':{'本次請求範圍':['p1-0'],'判斷理由':['p1-0'],'適用條件':[]}}
 assert validate_proposal('R02',raw,cs)[2]

def test_unretrieved_proposal_cannot_pass_just_because_quoted_keyword_exists():
 import json
 from foi_details.task_provider import TaskOllamaProvider
 cs=role_chunks('申請人主張「內部人事事項」，但尚未說明具體事件。')
 raw={'fields':dict.fromkeys(FIELDS['R02']),'evidence':{f:[] for f in FIELDS['R02']},'scenario_selection':[],'scenario_support':[],'field_selections':{'本次請求範圍':['p1-0'],'判斷理由':['p1-0'],'適用條件':[]}}
 def exchange(body):
  answer={'fields':{'程序情境類型':None},'evidence':{'程序情境類型':[]},'scenario_selection':['內部行政、經營管理或人事事項'],'scenario_support':[{'scenario':'內部行政、經營管理或人事事項','snippet_ids':['p1-0']}]}
  from tests.rcode.test_scenario_decision_task import scenario_answer
  answer=scenario_answer('R02',answer['scenario_selection'],{'內部行政、經營管理或人事事項':['p1-0']})
  return {'message':{'content':json.dumps(answer,ensure_ascii=False)}}
 result=TaskOllamaProvider(transport=exchange)('R02',cs,{'title':'規則','rows':[]},repair_candidate=raw)
 assert 'TASK_SCHEMA_ANYOF:$.scenario_decisions.內部行政、經營管理或人事事項' in result.task_errors
def test_corrected_defect_observation_can_recheck_dependent_correction_only():
 import json
 from foi_details.task_provider import TaskOllamaProvider
 text='本中心通知申請人補正具體請求標的及身分證正反面影本，嗣經申請人提出補正資料，惟仍未記載具體請求標的。';cs=role_chunks(text)
 raw={'fields':{'初始程式缺失':None,'最終剩餘缺失':None,'補正結果':'補正不足'},'initial_defects':['請求標的不明確'],'remaining_defects':['請求標的不明確'],'missing':[],'evidence':{f:['p1-0'] for f in FIELDS['R01']}}
 calls=[]
 def exchange(body):
  task=json.loads(body['messages'][1]['content'])['task']['task_id'];calls.append(task)
  answer={'fields':{'初始程式缺失':None},'evidence':{'初始程式缺失':['p1-0']},'initial_defects':['請求標的不明確','欠缺身分證明文件']} if task=='initial' else {'fields':{'補正結果':'部分補正'},'evidence':{'補正結果':['p1-0']}}
  return {'message':{'content':json.dumps(answer,ensure_ascii=False)}}
 result=TaskOllamaProvider(transport=exchange)('R01',cs,{'title':'規則','rows':[]},repair_candidate=raw)
 assert not result.task_errors
 assert result.proposal['remaining_defects']==raw['remaining_defects']
 assert result.proposal['fields']['補正結果']=='部分補正'
 assert calls==['initial','correction']

def test_express_no_response_keeps_every_observed_initial_defect_remaining():
 from foi_details.procedures import check_values
 text='本中心通知申請人補正具體請求標的及身分證正反面影本，惟申請人迄今未為補正。'
 fields={'初始程式缺失':'請求標的不明確','最終剩餘缺失':'請求標的不明確','補正結果':'未補正'}
 flags=check_values('R01',fields,[{**role_chunks(text)[0],'quote':text,'fields':list(fields)}],all_chunks=role_chunks(text))
 assert 'R01_AVAILABLE_DEFECT_OMITTED:最終剩餘缺失:欠缺身分證明文件' in flags

def test_actual_correction_letter_is_a_response_but_notice_or_promise_is_not():
 from foi_details.procedures import has_correction_response
 assert has_correction_response('申請人復於115年3月30日提出補正函。')
 assert not has_correction_response('本中心通知申請人提出補正函，惟尚未提出。')
 assert not has_correction_response('申請人預計於115年3月30日提出補正函。')
@pytest.mark.parametrize('text',[
 '惟並未載明就該商品此部分之具體請求標的為何。',
 '申請人未敘明所欲請求之具體事項。',
])
def test_request_missing_description_equivalents(text):
 import re
 from foi_details.procedures import PATTERNS
 assert re.search(PATTERNS['請求標的不明確'],text)
