"""第二輪等義句與日期角色；只擴充已核准定義的辨識。"""
import copy,pytest
from foi_details.procedures import scenario_witness_ids
from foi_details.dates import roles_at,DATE_RE,compact

def chunks(text):return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]

@pytest.mark.parametrize('text,label',[
 ('相對人僅為招攬行為，並無保險理賠給付義務，自非本件理賠爭議適格之當事人。','相對人不是該項爭議的適格對象'),
 ('申請人並非系爭保單之權利義務主體，就上開請求非屬適格之當事人。','申請人不是該項請求的權利主體'),
 ('本中心認定申請人自非得以請求之人，本件當事人不適格。','申請人不是該項請求的權利主體'),
 ('申請人與相對人間就系爭商品並無契約關係可言，即無請求評議之資格。','申請人不是該項請求的權利主體'),
 ('相對人與申請人間並無提供金融商品或服務之契約關係，故相對人核無提供金融商品或服務予申請人之情事。','與本案相對人間無金融商品或服務關係'),
 ('遍觀本件資料，尚難認本件爭議為申請人與相對人間因金融商品或服務所生之金融消費爭議。','無法確認具體金融消費爭議'),
 ('尚難認定申請人與相對人間有因商品或服務所生之民事爭議。','無法確認具體金融消費爭議'),
 ('申請人追加違反個資法之請求，因是項規定涉及該營業員應否負擔相關刑事責任，非屬金融消費爭議。','刑事偵查或犯罪責任事項'),
 ('其屬相對人辦理系爭保單變更之作業流程，核其性質與前揭規定所稱之民事爭議有間。','內部行政、經營管理或人事事項'),
 ('縱以該境外公司名義提起評議申請，依前揭金融監督管理委員會書函意旨，OBU與國內一般金融服務業尚有不同，應不適用金保法。','依主管機關函示認定本案不適用'),
 ('縱以境外公司名義提起評議申請，依前揭金融監督管理委員會函文意旨，核為OBU所生爭議，屬本法第24條第2項第9款之情形。','依主管機關函示認定本案不適用'),
])
def test_existing_definition_equivalent_forms(text,label):assert scenario_witness_ids(chunks(text),label)

def date_roles(text):
    value=compact(text);m=DATE_RE.search(value);return roles_at(value,m.start(),m.end())

def test_center_correction_notice_is_not_complaint_date():
    assert 'complaint' not in date_roles('本中心於112年2月29日以某字第945號書函通知申請人補正申請人申請本件評議時已向相對人提出申訴之資料。')
    assert 'complaint' not in date_roles('故本中心於113年2月29日以某字第945號書函通知申請人於文到後10個工作日內補正申請人申請本件評議時已向相對人提出申訴之相關佐證資料。')

def test_center_forwarding_complaint_keeps_actual_role():
    assert 'complaint' in date_roles('本中心於112年2月15日移交本件申訴予相對人處理。')

def test_business_reply_letter_but_not_center_or_applicant_letter():
    assert 'business_reply' in date_roles('申請人提出相對人112年11月26日回函。')
    assert 'business_reply' in date_roles('相對人亦已於113年1月10日覆函申請人。')
    assert 'business_reply' not in date_roles('本中心於112年11月26日回函。')
    assert 'business_reply' not in date_roles('申請人於112年11月26日回函。')

def test_explicit_reply_delivery_date_is_receipt_not_letter_issuance():
    roles=date_roles('相對人最後回覆送達日：112年10月13日。')
    assert 'reply_received' in roles and 'business_reply' not in roles

def test_failed_selector_redacted_only_from_prompt_not_original():
    from foi_case_details.repair import repair_prompt_candidate
    old={'fields':{'程序情境類型':None},'scenario_selection':[],'scenario_support':[],'field_selections':{'本次請求範圍':['p1-0']},'evidence':{'程序情境類型':[],'本次請求範圍':['p1-0']}};before=copy.deepcopy(old)
    new=repair_prompt_candidate('R02',old,['FIELD_UNRESOLVED:程序情境類型'])
    assert old==before and 'scenario_selection' not in new and 'scenario_support' not in new
    assert new['field_selections']==old['field_selections']

def test_valid_selector_not_redacted_when_other_field_fails():
    from foi_case_details.repair import repair_prompt_candidate
    old={'fields':{},'scenario_selection':['定價政策範圍'],'scenario_support':[{'scenario':'定價政策範圍','snippet_ids':['p1-0']}],'field_selections':{'本次請求範圍':[]}}
    new=repair_prompt_candidate('R09',old,['FIELD_UNRESOLVED:本次請求範圍'])
    assert new['scenario_selection']==old['scenario_selection'] and new['scenario_support']==old['scenario_support']
