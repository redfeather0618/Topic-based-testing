"""已核准情境的原文句型回歸，不擴張情境定義。"""
import pytest
from foi_details.procedures import scenario_witness_ids


def chunks(text):
    return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}]


@pytest.mark.parametrize('text',[
    '申請人與相對人間就系爭保單並無保險契約商品或服務關係存在。',
    '相對人僅依匯款指示辦理，其與申請人間尚無商品或服務關係。',
    '申請人未直接接受相對人所提供之金融商品或服務。',
])
def test_existing_no_relationship_scenario_accepts_explicit_variants(text):
    assert scenario_witness_ids(chunks(text),'與本案相對人間無金融商品或服務關係')


def test_page_furniture_does_not_break_explicit_unconfirmed_statement():
    assert scenario_witness_ids(chunks('本件實無從認定確屬-第2頁，共2頁-金融消費爭議。'),'無法確認具體金融消費爭議')


def test_beneficiary_is_right_holder_instead_of_applicant_insured():
    assert scenario_witness_ids(chunks('申請人僅為系爭保單之被保險人，受益人始為保險契約所約定享有賠償請求權之人。'),'申請人不是該項請求的權利主體')


def test_no_relationship_cannot_be_inferred_from_positive_relationship():
    assert not scenario_witness_ids(chunks('申請人與相對人間有金融商品或服務關係。'),'與本案相對人間無金融商品或服務關係')


def test_plain_insured_identity_does_not_prove_lack_of_right():
    assert not scenario_witness_ids(chunks('申請人為被保險人，受益人也是申請人。'),'申請人不是該項請求的權利主體')
