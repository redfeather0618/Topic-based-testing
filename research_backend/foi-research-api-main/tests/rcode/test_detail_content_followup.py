"""細表局部修補：段落範圍與補正集合必須符合原有驗證要求。"""
import copy
import pytest
from foi_case_details.scope import scoped_sections
from foi_details.procedures import chunks_for,model_contract,check_values


def chunk(text):
    return {'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}


def test_multicase_paragraphs_cannot_restore_excluded_case_text():
    own='三、本項請求未先申訴，應不受理。'
    other='四、另一申請人請求給付，前案和解已成立。'
    spans=[{'page':1,'start':0,'end':len(own),'text':own},
           {'page':1,'start':len(own),'end':len(own+other),'text':other}]
    sections={'sections':[{'kind':'reasons','spans':spans,'paragraphs':[{'spans':[s]} for s in spans]}]}
    original=copy.deepcopy(sections)
    case={'case_count':2,'evidence':[{'field':'R03',**spans[0],'quote':own}]}
    selected=scoped_sections(sections,case,'R03')
    assert ''.join(c['text'] for c in chunks_for(selected))==own
    assert '另一申請人' not in str(selected)
    assert sections==original


def test_partial_paragraph_clipping_keeps_exact_pdf_offsets():
    text='申請人甲請求返還扣款。申請人乙請求給付保險金。'
    start=text.index('申請人乙');sp={'page':2,'start':40,'end':40+len(text),'text':text}
    sections={'sections':[{'kind':'reasons','spans':[sp],'paragraphs':[{'spans':[sp]}]}]}
    case={'case_count':2,'evidence':[{'field':'R08','page':2,'start':40+start,'end':sp['end'],'quote':text[start:]}]}
    cs=chunks_for(scoped_sections(sections,case,'R08'))
    assert len(cs)==1 and cs[0]['text']==text[start:]
    assert (cs[0]['start'],cs[0]['end'])==(40+start,sp['end'])


def test_response_contract_rejects_partial_when_no_initial_defect_was_removed():
    cs=[chunk('本件申請人未提出評議申請書，經通知，雖申請人提出補正資料，惟仍未提出評議申請書。')]
    schema,_=model_contract('R01',cs)
    proposal={'initial_defects':['欠缺評議申請書'],'remaining_defects':['欠缺評議申請書'],
        'fields':{'初始程式缺失':None,'最終剩餘缺失':None,'補正結果':'部分補正'},
        'evidence':{f:['p1-0'] for f in ('初始程式缺失','最終剩餘缺失','補正結果')},'missing':[]}
    def allowed(value):
        for branch in schema.get('oneOf',[schema]):
            props=branch['properties']
            pairs=[(proposal[k],props[k]) for k in ('initial_defects','remaining_defects')]
            pairs.append((value,props['fields']['properties']['補正結果']))
            if all('enum' not in spec or actual in spec['enum'] for actual,spec in pairs):return True
        return False
    assert not allowed('部分補正')
    assert allowed('補正不足')


@pytest.mark.parametrize('text,label',[
    ('本中心難認申請人確有提起本件評議之意思表示。','申請意思表示不明確'),
    ('且無申請人委任乙○○為本件評議申請之代理人之相關文件。','欠缺代理或授權文件'),
    ('惟申請人未提出評議申請書及具體、明確、適於強制執行之請求標的。','請求標的不明確'),
])
def test_explicit_defect_variants_have_literal_support(text,label):
    from foi_details.procedures import PATTERNS,r01_fact_view
    import re
    assert re.search(PATTERNS[label],r01_fact_view(text))


def test_policy_consent_quote_is_not_missing_procedural_consent():
    from foi_details.procedures import PATTERNS,r01_fact_view
    import re
    text='申請人未提出明確請求，主張「要保人申請經本公司同意後始生效力」。'
    assert not re.search(PATTERNS['欠缺必要同意文件'],r01_fact_view(text))


def test_unsolicited_response_does_not_erase_explicit_no_notice_state():
    text='本件申請人未提出評議申請書。本中心未通知補正，嗣申請人提出補正資料，仍未提出評議申請書。'
    schema,_=model_contract('R01',[chunk(text)])
    assert any('未通知補正' in branch['properties']['fields']['properties']['補正結果']['enum']
               for branch in schema.get('oneOf',[schema]))


@pytest.mark.parametrize('text',[
    '本中心通知申請人補正繼承系統表等相關資料，惟申請人迄今仍未補正。',
    '申請人拒絕提供繼承系統表，本中心無從認定全體繼承人提出申請。',
])
def test_explicit_missing_inheritance_chart_is_identity_document_not_consent(text):
    from foi_details.procedures import PATTERNS,r01_fact_view
    import re
    assert re.search(PATTERNS['欠缺身分證明文件'],r01_fact_view(text))
    assert not re.search(PATTERNS['欠缺必要同意文件'],r01_fact_view(text))


def test_explicit_no_relationship_source_requires_nonempty_model_choice():
    cs=[chunk('經查，申請人與相對人間就系爭保單並無保險契約商品或服務關係，非屬金融消費爭議。')]
    schema,_=model_contract('R02',cs)
    assert schema['properties']['scenario_selection'].get('minItems',0)>=1
    assert [] not in schema['properties']['scenario_selection'].get('enum',[[]])


@pytest.mark.parametrize('text',[
    '前案認定申請人與相對人間並無商品或服務提供關係。本案請求不同，不援用前案。',
    '本件並非申請人與相對人間並無商品或服務提供關係，申請人是保單要保人。',
    '本件並非兩造間無金融消費關係，申請人為保單要保人。',
    '本中心無法認定兩造間無金融消費關係，應另行調查。',
    '本件申請人主張兩造間無金融消費關係，惟此項主張並不可採。',
    '申請人主張兩造間無金融消費關係，本中心尚未調查其主張。',
])
def test_prior_or_rejected_no_relationship_cannot_force_current_label(text):
    from foi_details.procedures import scenario_witness_ids
    assert not scenario_witness_ids([chunk(text)],'與本案相對人間無金融商品或服務關係')


def test_unadopted_party_claim_crossing_snippet_boundary_is_not_center_finding():
    from foi_details.procedures import scenario_witness_ids
    a='申請人主張';b='兩造間無金融消費關係，本中心尚未調查其主張。'
    cs=[chunk(a),{**chunk(b),'snippet_id':'p1-'+str(len(a)),'start':len(a),'end':len(a+b)}]
    assert not scenario_witness_ids(cs,'與本案相對人間無金融商品或服務關係')


def test_submitted_response_can_remove_one_defect_without_becoming_insufficient():
    text='申請人未提出評議申請書，請求標的不明確。本中心通知補正，嗣申請人提出補正資料，惟請求標的仍不明確。'
    schema,_=model_contract('R01',[chunk(text)])
    branches=schema.get('oneOf',[schema]);matches=[]
    for branch in branches:
        props=branch['properties']
        if (set(props['initial_defects']['enum'][0])=={'欠缺評議申請書','請求標的不明確'}
                and props['remaining_defects']['enum']==[['請求標的不明確']]):
            matches+=props['fields']['properties']['補正結果']['enum']
    assert '部分補正' in matches and '補正不足' not in matches


def test_unknown_correction_is_still_allowed_by_response_contract():
    schema,_=model_contract('R01',[chunk('本件請求不明確，雖申請人提出補正資料，仍難確認具體請求標的。')])
    assert any('無法判斷' in b['properties']['fields']['properties']['補正結果']['enum'] for b in schema.get('oneOf',[schema]))
