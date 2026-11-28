"""全量待確認調查的共同來源缺口；不使用案件答案作固定輸出。"""
import pytest
from foi_details.procedures import scenario_witness_ids,APPROVED_SIX,current_context_view
from foi_details.procedures import PATTERNS
import re


@pytest.mark.parametrize('text',[
 '仍難認該等記載已臻具體、明確、特定及適於強制執行。',
 '此一主張仍未具體明確，本中心實難確認請求標的數額究屬為何。',
 '申請人於電話中表明不清楚具體請求標的為何。',
 '該等記載並非具體明確、特定，難認申請人已提出明確一定之請求。',
])
def test_explicit_procedural_request_uncertainty(text):
    assert re.search(PATTERNS['請求標的不明確'],text)


@pytest.mark.parametrize('text',[
 '申請人主張契約條款不明確。',
 '對於損害發生原因仍難認定，請求標的具體明確。',
 '申請人表示請求標的為給付保險金十萬元。',
])
def test_ambiguity_of_merits_is_not_procedural_request_defect(text):
    assert not re.search(PATTERNS['請求標的不明確'],text)


def test_case_boundary_may_wrap_after_jing():
    text='按金融消費者保護法規定。經\n查，本件申請人請求法院強制執行，屬法院程序。'
    cs=chunks_for({'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]})
    assert any(c.get('context_role')=='case_fact' and '本件' in c['text'] for c in cs)
    assert ''.join(c['text'] for c in cs)==text


def test_center_adopts_documentary_facts_after_claim():
    text='申請人主張有消費關係，惟核參卷附資料，本件實涉相對人內部行政事項。'
    assert '本件實涉相對人內部行政事項' in current_context_view(text)
    assert '內部行政事項' not in current_context_view('申請人主張本件實涉相對人內部行政事項。')


def test_bare_page_furniture_does_not_break_no_service_finding():
    a='經查，本件相對人為期貨交易輔助人。雖申請人主張APP異常，然相對人係受期貨商之委託，與申請人間並'
    b='2\n未締結或預備締結任何契約關係，而無提供金融商品或服務予申請人之情事。'
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(a),'text':a,'context_role':'case_fact'}, {'snippet_id':'p2-0','page':2,'start':0,'end':len(b),'text':b,'context_role':'case_fact'}]
    import copy
    original=copy.deepcopy(cs)
    assert set(scenario_witness_ids(cs,APPROVED_SIX['no_service']))=={'p1-0','p2-0'}
    assert cs==original
    assert not scenario_witness_ids([{**cs[0],'text':'申請人主張與相對人並未締結契約關係，且無提供金融商品或服務。'}],APPROVED_SIX['no_service'])


def test_correction_schema_preserves_completed_cross_page_response():
    a='本中心通知申請人補正，申請人固於期限內將補正文件'
    b='寄回本中心，惟請求標的仍不明確。'
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(a),'text':a,'context_role':'case_fact'}, {'snippet_id':'p2-0','page':2,'start':0,'end':len(b),'text':b,'context_role':'case_fact'}]
    task=next(t for t in tasks_for('R01') if t.task_id=='correction')
    schema=r01_stage_schema(task,cs)
    branches=schema.get('anyOf',[schema])
    refs=branches[0]['properties']['evidence']['properties']['補正結果']
    assert refs['enum']==[['p1-0','p2-0']]


@pytest.mark.parametrize('text',[
 '申請人迄今仍未進行補正。', '申請人並未提出補正文件。',
 '本中心通知申請人補正，惟申請人未於前揭期限內完成補正。',
])
def test_explicit_none_wording_is_available_to_model_schema(text):
    from foi_details.procedures import has_explicit_no_correction
    assert has_explicit_no_correction(text)
    c={'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}
    task=next(t for t in tasks_for('R01') if t.task_id=='correction')
    schema=r01_stage_schema(task,[c]);branches=schema.get('anyOf',[schema])
    assert '未補正' in branches[0]['properties']['fields']['properties']['補正結果']['enum']


@pytest.mark.parametrize('text',[
 '本中心通知申請人補正具體請求標的。通知書函因招領逾期未領而退回，本中心致電未接聽。',
 '前案申請人未補正。本案申請人已補件，本中心正在審查。',
 '本中心認為並非未補正，實際已完成資料提供。',
])
def test_uncollected_notice_or_other_case_cannot_prove_no_correction(text):
    from foi_details.procedures import has_explicit_no_correction
    assert not has_explicit_no_correction(text)


def test_phone_refusal_is_not_substantive_correction_response():
    text='本中心通知補正。申請人致電本中心表示請求標的為不再補件，亦不願續行。'
    assert not has_correction_response(text)


def test_noncontiguous_sources_cannot_form_correction_event():
    from foi_details.procedures import correction_response_from_chunks
    texts=['申請人未載明具體請求標的。本中心通知補正。','申請人提出','補正資料，惟請求標的仍不明確。']
    cs=[{'snippet_id':f'p1-{i*100}','page':1,'start':i*100,'end':i*100+len(t),'text':t,'context_role':'case_fact'} for i,t in enumerate(texts)]
    assert not correction_response_from_chunks(cs)
    task=next(t for t in tasks_for('R01') if t.task_id=='correction')
    schema=r01_stage_schema(task,cs);branches=schema.get('anyOf',[schema])
    assert '補正不足' not in branches[0]['properties']['fields']['properties']['補正結果']['enum']


def test_di_an_is_still_general_legal_reasoning():
    text='三、第按「定價策略」係指商品價格政策。準此，經本中心通知補正，申請人未於期限內補正者應不受理。'
    cs=chunks_for({'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]})
    assert all(c['context_role']=='statute_template' for c in cs)


def test_provided_identity_document_is_not_missing_identity_document():
    text='申請人仍未補正具體請求標的，僅提出身分證影本。'
    assert not re.search(PATTERNS['欠缺身分證明文件'],text)
    assert re.search(PATTERNS['欠缺身分證明文件'],'本中心通知申請人補正具體請求標的及身分證正反面影本。')


def test_actual_supplement_document_sets_event_boundary():
    text='本中心通知申請人補正具體請求標的。申請人再行提出補正文件，惟仍未具體明確。'
    assert correction_response_boundaries(text)


@pytest.mark.parametrize('text',[
 '仍未補正具體請求標的，僅提出保單影本等相關資料。',
 '仍未提出有全體繼承人簽名之評議申請書及繼承系統表等佐證資料。',
 '通知申請人補正具體請求標的、經簽名之評議申請書及身分證影本，亦請申請人就所主張之事實提出相關佐證資料。',
])
def test_generic_other_records_must_not_duplicate_supplied_or_named_defects(text):
    assert not re.search(PATTERNS['欠缺其他必要佐證資料'],text)


def test_known_completed_response_and_confirmed_defects_constrain_correction_type():
    import json
    from foi_details.task_provider import TaskOllamaProvider
    t='申請人請求標的不明確。本中心通知申請人補正。申請人提出補正資料，惟請求標的仍不明確。'
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(t),'text':t,'context_role':'case_fact'}]
    p={'initial_defects':['請求標的不明確'],'remaining_defects':['請求標的不明確'],'fields':{'初始程式缺失':None,'最終剩餘缺失':None,'補正結果':'無法判斷'},'evidence':{f:['p1-0'] for f in ['初始程式缺失','最終剩餘缺失','補正結果']},'missing':[]}
    specs=[]
    def exchange(body):
        specs.append(body['format'])
        return {'message':{'content':json.dumps({'fields':{'補正結果':'補正不足'},'evidence':{'補正結果':['p1-0']}},ensure_ascii=False)}}
    TaskOllamaProvider(max_attempts=1,transport=exchange)('R01',cs,{'title':'規則','rows':[]},repair_candidate=p)
    assert specs
    branches=specs[0].get('anyOf',[specs[0]])
    assert all(b['properties']['fields']['properties']['補正結果']['enum']==['補正不足'] for b in branches)


def test_full_validator_uses_same_page_view_as_scenario_retrieval():
    from foi_details.pipeline import validate_proposal
    from foi_details.tasks import empty_proposal
    label=APPROVED_SIX['no_service'];a='經查，相對人與申請人間並';b='2\n未締結或預備締結任何契約關係，而無提供金融商品或服務予申請人之情事。'
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(a),'text':a,'context_role':'case_fact'}, {'snippet_id':'p2-0','page':2,'start':0,'end':len(b),'text':b,'context_role':'case_fact'}]
    p=empty_proposal('R02');p.update(scenario_selection=[label],scenario_support=[{'scenario':label,'snippet_ids':['p1-0','p2-0']}])
    flags=validate_proposal('R02',p,cs)[2]
    assert not any(f.startswith('SCENARIO_EVIDENCE_REVIEW:') for f in flags)


@pytest.mark.parametrize('label,text',[
 ('欠缺簽名或蓋章','本件評議申請書未經申請人及代理人簽名，本中心通知補正。'),
 ('欠缺代理或授權文件','本件代理人未檢附委任書，本中心通知補正。'),
 ('欠缺身分證明文件','申請人仍未補正可得確認甲君全體法定繼承人之相關繼承資料。'),
])
def test_explicit_required_procedural_documents_are_supported(label,text):
    from foi_details.procedures import r01_fact_view
    assert re.search(PATTERNS[label],r01_fact_view(text))


def test_optional_authority_notice_does_not_assert_defect():
    from foi_details.procedures import r01_fact_view
    text='本中心通知補正請求，如有代理人，請補正委任書。'
    assert not re.search(PATTERNS['欠缺代理或授權文件'],r01_fact_view(text))


@pytest.mark.parametrize('text',[
 '前案本中心通知申請人補正。申請人再行提出簽名之評議申請書。本案申請人迄未補正。',
 '本中心通知申請人補正。相對人收受申請人之補正資料後仍拒賠。',
])
def test_other_case_or_business_receipt_is_not_center_correction(text):
    assert not has_correction_response(text)


@pytest.mark.parametrize('label,text',[
 ('欠缺其他必要佐證資料','申請人未提出完成申請程序所需之必要文件，本中心函請補正。'),
 ('欠缺身分證明文件','申請人未檢附身分證正反面影本，本中心於某日以書函，請申請人補正。'),
 ('請求標的不明確','未提出經申請人簽名或蓋章之評議申請書、具體、明確且適於強制執行之請求標的及相關證明文件。'),
])
def test_shared_negation_and_letter_notice_document_list(label,text):
    assert re.search(PATTERNS[label],text)
from foi_details.procedures import has_correction_response,correction_response_boundaries,chunks_for
from foi_details.tasks import r01_stage_schema,tasks_for,schema_errors


@pytest.mark.parametrize('text',[
 '本中心接獲申請人之補正資料，惟請求仍不明確。',
 '本中心收受申請人所補資料，申請人仍未簽名。',
 '申請人已將補正文件寄回，惟仍未載明請求金額。',
 '申請人提出資料及陳述，惟前開缺失仍未解決。',
 '申請人再行提出簽名之評議申請書，惟請求仍不明確。',
])
def test_completed_supplement_wordings_are_observed(text):
    assert has_correction_response(text)
    assert correction_response_boundaries(text)


@pytest.mark.parametrize('text',[
 '本中心通知申請人將補正文件寄回，惟迄未收到。',
 '申請人承諾將於某日提出資料及陳述。',
 '本中心未接獲申請人之補正資料。',
 '申請人尚未再行提出簽名之評議申請書。',
])
def test_notice_promise_or_missing_supplement_is_not_observed(text):
    assert not has_correction_response(text)
    assert not correction_response_boundaries(text)


def test_current_heading_inside_legal_paragraph_is_retained():
    text='二、按「申請不合程式者應不受理。」法有明文。三、本件申請人向本中心提出評議申請書，惟未簽名。'
    cs=chunks_for({'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]})
    assert ''.join(c['text'] for c in cs if c['context_role']=='case_fact').startswith('三、本件申請人向本中心提出')
    assert ''.join(c['text'] for c in cs)==text


def stage_chunks():
    a='申請人未檢附身分證影本，且請求標的不明確。'
    b='本中心收受申請人之補正資料，惟請求標的仍不明確。'
    return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(a),'text':a,'context_role':'case_fact'},
            {'snippet_id':'p2-0','page':2,'start':0,'end':len(b),'text':b,'context_role':'case_fact'}]


def test_remaining_evidence_cannot_select_only_initial_stage():
    task=next(t for t in tasks_for('R01') if t.task_id=='remaining')
    schema=r01_stage_schema(task,stage_chunks())
    answer={'fields':{'最終剩餘缺失':None},'evidence':{'最終剩餘缺失':['p1-0']},'remaining_defects':['請求標的不明確']}
    assert schema_errors(answer,schema)
    answer['evidence']['最終剩餘缺失']=['p2-0']
    assert not schema_errors(answer,schema)


def test_correction_evidence_cannot_select_only_notification_or_initial_defect():
    task=next(t for t in tasks_for('R01') if t.task_id=='correction')
    schema=r01_stage_schema(task,stage_chunks())
    answer={'fields':{'補正結果':'部分補正'},'evidence':{'補正結果':['p1-0']}}
    assert schema_errors(answer,schema)
    answer['evidence']['補正結果']=['p2-0']
    assert not schema_errors(answer,schema)


@pytest.mark.parametrize("text,expected",[('本中心於某日接獲申請人之補正資料，然仍未具體表明請求標的為何。', True), ('本中心嗣於某日收受申請人所補資料，然仍未具體表明請求標的為何。', True), ('經通知補正申請書及請求後，嗣申請人雖提出評議申請書及相關佐證資料，然請求標的仍不明。', True), ('經通知補正請求後，申請人固於期限內將補正文件寄回本中心，惟所載內容仍未明確。', True), ('經通知補正，申請人於某日提出資料及陳述，所補正之請求標的仍不明確。', True), ('申請人雖經於某日提出回覆意見書，然遍觀該書仍未提出具體請求標的。', True), ('經通知補正，申請人之代理人提出一紙說明，表示請求查明帳戶異動，但仍未表明具體請求。', True), ('經通知補正，申請人嗣於某日補正申請人之身分證正反面影本及相關附件資料，請求仍不明。', True), ('經通知補正，申請人雖再行提出有申請人及代理人簽名之評議申請書，惟請求仍未具體敘明。', True), ('本中心通知補正後，申請人致電本中心，請中心以電話錄音記載其請求標的為請求保險公司按照試算表給付某利率之利息，然本件請求仍未明確。', True), ('本中心通知補正請求標的後，申請人致電本中心，表示本件之請求標的仍是要求相對人提供規範，仍未具體明確。', True), ('經本中心細繹申請人評議申請書及歷次補正資料中所提出之事實，其請求標的均未具體明確。', True), ('本中心通知申請人提出補正資料及具體請求標的。', False), ('申請人表示將提出補正資料，惟迄今仍未提出。', False), ('申請人表示不再補正任何資料，且無續行評議之意願。', False), ('本中心尚未收受申請人之補正資料。', False), ('申請人於某日提出評議申請書，請求標的為理賠。', False), ('前案申請人已提出補正資料，本案尚未提供任何補正。', False), ('申請人向相對人申請保險理賠，並對相對人補充病歷資料。本中心通知申請人補正具體請求，惟未獲補正。', False)])
def test_all_audited_response_templates(text,expected):
    assert has_correction_response(text) is expected
    assert bool(correction_response_boundaries(text)) is expected


def test_numbered_case_without_this_case_prefix_is_not_a_law_template():
    text='二、次按「稱和解者為互相讓步。三、申請人於某日提出線上評議申請，請求退還服務費。四、經查，就上開爭議，兩造成立和解。'
    cs=chunks_for({'sections':[{'kind':'reasons','spans':[{'page':1,'start':0,'end':len(text),'text':text}]}]})
    assert ''.join(c['text'] for c in cs if c['context_role']=='case_fact').startswith('三、申請人於')

@pytest.mark.parametrize('text,label',[
 ('且申請人主張偽造資料乙節，亦屬刑事案件之範疇，為司法檢調機關調查之權限。','刑事偵查或犯罪責任事項'),
 ('再者，細繹申請人評議申請書之事實理由，係申請人主張服務態度不佳，其事涉相對人對其所屬人員之行政監督管理權限，為其內部人事、經營管理事項。','內部行政、經營管理或人事事項'),
 ('又有關申請人主張懲戒業務員部分，其涉及相對人公司內部處分相關承辦人員等行政事項。','內部行政、經營管理或人事事項'),
 ('三、經查，細繹申請人提出之事實及資料，其評估結果穩健，申請人主張應重做評估，惟其介面操作事項，乃事涉相對人規劃流程，實屬相對人依相關法規所辦理之內部事項。','內部行政、經營管理或人事事項'),
 ('再細繹申請人於本件評議之主張，係不滿承辦人甲君(申請人表示擔心不公平)或服務之業務員，然而，相對人指派何人，應屬相對人之內部行政事項。','內部行政、經營管理或人事事項'),
])
def test_adopted_evaluations_resume_after_reported_claims(text,label):
    from foi_details.procedures import scenario_witness_ids
    from tests.rcode.test_detail_reason_boundaries import chunks
    assert scenario_witness_ids(chunks(text),label)


def test_corporate_recent_assets_adopted_for_this_policy():
    from foi_details.procedures import scenario_witness_ids
    from tests.rcode.test_detail_reason_boundaries import chunks
    text='經查，申請人為某股份有限公司，申請人於投保案關保單時最近一期之資產總額為六千萬元，已超過5,000萬元，則依前揭規定及說明，申請人即非屬金融消費者保護法第4條所稱之金融消費者。'
    assert scenario_witness_ids(chunks(text),'專業客戶（法人財力門檻）')

@pytest.mark.parametrize('text',[
 '本法規定法人總資產達五千萬元以上為專業客戶，本案財務報告尚未提出。',
 '經查，申請人為自然人，申請人於投保案關保單時最近一期之資產總額為六千萬元，已超過5,000萬元，申請人仍為本項金融消費者。',
 '申請人提出相對人之公司資產負債表總資產超過五千萬元，尚未查明申請人財力。',
])
def test_corporate_assets_need_its_own_current_exclusion(text):
    from foi_details.procedures import scenario_witness_ids
    from tests.rcode.test_detail_reason_boundaries import chunks
    assert not scenario_witness_ids(chunks(text),'專業客戶（法人財力門檻）')


@pytest.mark.parametrize('label,text',[
 ('欠缺簽名或蓋章','本中心通知申請人補正有申請人及代理人簽名之評議申請書。'),
 ('欠缺代理或授權文件','本中心通知申請人補正評議申請書、委任書及代理人身分證影本。'),
])
def test_notice_without_original_defect_statement_does_not_prove_missing(label,text):
    assert not re.search(PATTERNS[label],text)


@pytest.mark.parametrize('text',[
 '本中心通知補正具體請求標的及身分證影本，並提出與本件爭議相關之證據資料。',
 '本中心通知補正具體請求標的，並提出與本件爭議相關證據資料。',
])
def test_merits_material_notice_does_not_establish_procedurally_necessary_records(text):
    # R01-M03：本件爭議的舉證要求本身，不能證明申請程序缺文件。
    assert not re.search(PATTERNS['欠缺其他必要佐證資料'],text)


def test_completed_identity_supplement_is_response_after_notice():
    text='本中心通知申請人補正請求標的與身分證明。申請人嗣於某日提出身分證正反面影本等相關資料，惟請求標的仍不明確。'
    assert has_correction_response(text)
    assert correction_response_boundaries(text)


def test_insurance_contract_change_signature_is_not_application_signature():
    from foi_details.procedures import r01_fact_view
    text='申請人主張相對人未經本人簽名，偽造原要、被保險人簽名簽立保險契約內容變更申請書。'
    assert not re.search(PATTERNS['欠缺簽名或蓋章'],r01_fact_view(text))


def test_unfilled_application_and_shared_request_negation_are_explicit():
    text='申請人並未填具評議申請書及載明具體請求標的。'
    assert re.search(PATTERNS['欠缺評議申請書'],text)
    assert re.search(PATTERNS['請求標的不明確'],text)


@pytest.mark.parametrize('text',[
 '申請人未填具評議申請書之請求標的欄位。',
 '申請人未填具評議申請書上之當事人資料。',
])
def test_missing_application_field_is_not_absent_application(text):
    assert not re.search(PATTERNS['欠缺評議申請書'],text)


def test_center_acknowledged_additional_documents_are_completed_response():
    text='本中心通知申請人補正具體請求。申請人嗣提出案關保險之保單面頁及條款影本等相關資料（本中心於某日收文），惟請求仍不明確。'
    assert has_correction_response(text)
    assert correction_response_boundaries(text)
    assert not has_correction_response('本中心通知補正。申請人嗣提出保單面頁等相關資料（相對人於某日收文）。')
