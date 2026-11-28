"""維護者核准邊界的去識別化回歸，不能以關鍵字代替中心認定。"""
import pytest
from foi_details.procedures import scenario_witness_ids

def chunk(text, ident='a', page=1, start=0):
    return dict(text=text,snippet_id=ident,page=page,start=start,end=start+len(text),context_role='case_finding')

@pytest.mark.parametrize('label,text',[
 ('納管前業務／契約時點排除','經查，系爭契約早於納管生效時點，非屬金融消費爭議。'),
 ('確定判決債務計算／資訊提供爭議','本中心認定，確定判決所定債務之利息計算及明細，屬一般民事爭議，非屬金融消費爭議。'),
 ('金融服務範圍外的訴訟協助承諾','縱認相對人承諾協助訴訟為真，亦非金融服務範圍，本項非屬金融消費爭議。'),
 ('第三人基礎交易糾紛','經查，申請人與賣家之退款交易糾紛，非屬金融消費爭議。'),
 ('個資蒐集／使用之一般民事爭議','本中心認定，個人資料蒐集使用屬一般民事爭議，非屬金融消費爭議。'),
 ('協議文件成立、內容或效力爭議','經查，付款同意書之成立及效力屬一般民事爭議，非屬金融消費爭議。'),
 ('公開法規／函示資訊查詢','經查，請求提供公開法規函示之查詢，非屬金融消費爭議。'),
 ('保險居間／經紀佣金契約爭議','本中心認定，保險居間契約之佣金返還屬一般民事爭議，非屬金融消費爭議。'),
 ('法院提存／受領遲延爭議','經查，法院提存及受領遲延屬一般民事爭議，非屬金融消費爭議。'),
 ('繼承／權利承受資格證明不足','經查，未提出繼承系統表，無法確認繼承資格，當事人不適格，應不受理。'),
])
def test_approved_boundaries_require_adopted_facts(label,text):
    assert scenario_witness_ids([chunk(text)],label)==['a']
    assert not scenario_witness_ids([chunk('申請人主張：'+text.replace('經查，','').replace('本中心認定，',''))],label)
    assert not scenario_witness_ids([chunk(text, page=1),chunk('其他內容',page=3)],label)==['a','a']

def test_professional_inherited_claim_requires_three_links():
    label='專業投資人，不具本項金融消費者身分'
    relation=chunk('申請人主張其為甲君之繼承人，甲君申購系爭商品。','a',2)
    finding=chunk('然依相對人提供資料，甲君填寫專業投資人申請書。從而甲君就系爭商品非屬金融消費者，本件當事人不適格，應不受理。','b',3)
    assert set(scenario_witness_ids([relation,finding],label))=={'a','b'}
    assert not scenario_witness_ids([finding],label)
    assert not scenario_witness_ids([relation,chunk(finding['text'].replace('甲君填寫','乙君填寫'),'b',3)],label)

def test_no_bridge_across_missing_page():
    label='法院提存／受領遲延爭議'
    assert not scenario_witness_ids([chunk('經查，法院提存屬一般民事爭議。','a'),chunk('非屬金融消費爭議。','b',3)],label)

def test_public_regulations_not_inferred_from_routine_correspondence():
    text='經查，申請人未提供繼承系統表，本中心函文已送達，法規已公開，當事人不適格。本件另有非屬金融消費爭議之情形。'
    assert not scenario_witness_ids([chunk(text)],'公開法規／函示資訊查詢')

def test_inheritance_topic_not_proof_of_missing_qualification():
    text='經查，申請人已提出繼承系統表，未提供診斷證明。相對人無保險金給付義務，當事人不適格，應不受理。'
    assert not scenario_witness_ids([chunk(text)],'繼承／權利承受資格證明不足')

def test_verified_page_furniture_can_interrupt_document_title():
    a=chunk('經查，給付同意','a',1)
    b=chunk('-第2頁，共2頁-\n書之成立、內容及效力，非屬金融消費爭議。','b',2)
    assert set(scenario_witness_ids([a,b],'協議文件成立、內容或效力爭議'))=={'a','b'}
    b['text']=b['text'].replace('第2頁','第8頁')
    assert not scenario_witness_ids([a,b],'協議文件成立、內容或效力爭議')

def test_model_schema_cannot_select_unsupported_no_service_inference():
    from foi_details.scenario_task import schema
    text='經查，銀行客戶與賣家間商品退款交易爭議，非屬金融消費爭議。'
    spec=schema('R02',[chunk(text)])['properties']['scenario_decisions']['properties']
    decisions=lambda label:{v['properties']['decision']['enum'][0] for v in spec[label]['anyOf']}
    assert 'YES' in decisions('第三人基礎交易糾紛')
    assert 'YES' not in decisions('與本案相對人間無金融商品或服務關係')

def test_claimed_regulation_and_statute_commissions_are_not_case_findings():
    text='其主張略以：本契約受納管生效規定保障，應處罰鍰等語。經查，本件請求為行政裁罰。然按「違反廣告招攬規定，或未訂定佣金酬金制度者，應裁罰。」定有明文。核其屬行政監督，非屬金融消費爭議。'
    for label in ('納管前業務／契約時點排除','保險居間／經紀佣金契約爭議'):
        assert not scenario_witness_ids([chunk(text)],label)

@pytest.mark.parametrize('relation,conclusion,page',[
 ('申請人主張其為甲君之繼承人，惟未提出證明，無從確認繼承關係。','本件因繼承資格證明不足，當事人不適格，應不受理。',2),
 ('申請人並非甲君之繼承人。','本件當事人不適格，應不受理。',2),
 ('申請人主張其為甲君之繼承人。','本件當事人不適格，應不受理。',3),
])
def test_s05_does_not_use_disproved_unproven_or_missing_page_chain(relation,conclusion,page):
    finding='然依相對人提供資料，甲君填寫專業投資人申請書。從而甲君就系爭商品非屬金融消費者。'+conclusion
    assert not scenario_witness_ids([chunk(relation,'a',1),chunk(finding,'b',page)],'專業投資人，不具本項金融消費者身分')

def test_s05_inherited_claim_does_not_require_heir_personally_professional():
    from foi_details.procedures import check_values
    label='專業投資人，不具本項金融消費者身分'
    text='申請人並非專業投資人。申請人主張其為甲君之繼承人。然依相對人提供資料，甲君填寫專業投資人申請書。從而甲君就系爭商品非屬金融消費者，本中心就本件評議申請應不受理。'
    cs=[chunk(text)];assert scenario_witness_ids(cs,label)
    fields={'程序情境類型':label,'本次請求範圍':text,'判斷理由':text,'適用條件':None,'不適格對象':'申請人'}
    evidence=[dict(page=1,start=0,end=len(text),snippet_id='a',quote=text,fields=list(fields))]
    assert 'PROFESSIONAL_IDENTITY_CONFLICT:程序情境類型' not in check_values('R06',fields,evidence,all_chunks=cs)
