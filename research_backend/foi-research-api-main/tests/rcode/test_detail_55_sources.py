"""本輪55項的來源角色與階段回歸；原文保留，不把缺口補成事實。"""
import copy,re
from foi_details.procedures import r01_fact_view,correction_response_boundaries,has_correction_response,r01_initial_view,PATTERNS
from foi_details.pipeline import validate_proposal


def chunk(text,start=0):
    return {'snippet_id':f'p1-{start}','page':1,'start':start,'end':start+len(text),'text':text,'context_role':'case_fact'}


def proposal(labels=('請求標的不明確',),correction='補正不足'):
    return {'initial_defects':list(labels),'remaining_defects':list(labels),'fields':{'初始程式缺失':None,'最終剩餘缺失':None,'補正結果':correction},'evidence':{f:['p1-0'] for f in ('初始程式缺失','最終剩餘缺失','補正結果')},'missing':[]}


def test_halfwidth_party_quote_does_not_supply_procedural_signature_defect():
    text='申請人主張：｢合意給付同意書非本人親簽，契約未經簽名。｣本中心認其請求標的不明確。'
    view=r01_fact_view(text)
    assert len(view)==len(text)
    assert not re.search(PATTERNS['欠缺簽名或蓋章'],view)
    assert re.search(PATTERNS['請求標的不明確'],view)


def test_halfwidth_notice_title_still_proves_actual_missing_document():
    text='申請人未提出｢身分證正反面影本｣，本中心通知補正。'
    assert re.search(PATTERNS['欠缺身分證明文件'],r01_fact_view(text))


def test_retrospective_review_does_not_reset_reply_timeline():
    text='申請人請求標的不明確。本中心通知補正。本中心細繹申請人評議申請書及歷次補正資料，請求仍不明確。'
    assert has_correction_response(text)
    assert not correction_response_boundaries(text)
    assert r01_initial_view(text)==text


def test_actual_reply_remains_boundary_when_followed_by_retrospective_review():
    text='請求標的不明確。本中心通知補正。申請人提出補充資料。細繹申請人評議申請書及歷次補正資料，請求仍不明確。'
    assert [m[0] for m in correction_response_boundaries(text)]==['申請人提出補充資料']


def test_center_remaining_request_finding_without_repeated_subject():
    text='申請人請求標的不明確。本中心通知申請人補正。申請人提出補充資料，觀諸前揭請求標的，仍難認已屬具體、特定、明確或適於強制執行。'
    p=proposal();original=copy.deepcopy(p)
    assert validate_proposal('R01',p,[chunk(text)])[2]==[]
    assert p==original


def test_center_inadequate_record_does_not_require_exact_word_teding():
    text='申請人請求標的不明確。本中心通知申請人補正。申請人提出補充資料，仍難認該等記載已臻具體、明確，適於強制執行。'
    assert validate_proposal('R01',proposal(),[chunk(text)])[2]==[]


def test_merits_rejection_does_not_become_unclear_request():
    text='申請人所載請求標的已臻具體、明確，惟本中心仍難認保險事故成立。'
    assert not re.search(PATTERNS['請求標的不明確'],r01_fact_view(text))


def test_model_instruction_distinguishes_no_reply_from_ineffective_reply():
    from foi_details.procedures import model_contract
    _,instruction=model_contract('R01',[chunk('申請人請求標的不明確，已提出補正資料，仍未特定請求金額。')])
    assert '未補正表示沒有任何初始缺失被消除' not in instruction
    assert '有實質補充但原缺失未消除' in instruction


def test_model_task_offers_missing_identity_notice_with_no_actual_reply():
    from foi_details.tasks import r01_stage_schema,tasks_for
    text='本中心通知申請人補正身分證正反面影本。申請人逾期未為任何補正。'
    spec=r01_stage_schema(tasks_for('R01')[0],[chunk(text)])
    assert '欠缺身分證明文件' in spec['properties']['initial_defects']['items']['enum']


def test_reference_alone_does_not_supply_initial_document_requirement():
    from foi_details.procedures import defect_source_supported
    assert not defect_source_supported([chunk('申請人提出補正資料，惟申請人仍未提出前開文件。')],'欠缺身分證明文件','remaining')


def test_missing_whole_application_does_not_add_its_signature_instruction():
    text='申請人未填具評議申請書，並於評議申請書中申請人簽名或蓋章之欄位簽署姓名或蓋章。'
    view=r01_fact_view(text)
    assert re.search(PATTERNS['欠缺評議申請書'],view)
    assert not re.search(PATTERNS['欠缺簽名或蓋章'],view)


def test_initial_and_remaining_nonconcrete_request_synonyms():
    texts=['尚無從據以認定本案申請人所欲主張保單、請求內容之依據、具體之法律關係抑或事實究竟為何。',
           '亦難認屬明確一定、具體合法及適於強制執行之請求標的。']
    for text in texts:assert re.search(PATTERNS['請求標的不明確'],r01_fact_view(text))


def test_evidence_selection_order_does_not_change_actual_source_chain():
    text='申請人已填具評議申請書。本中心請申請人補正以系爭保單受益人為評議之申請人，申請人迄未補正，故申請評議不合程式。'
    parts=[text[:16],text[16:]];cs=[chunk(parts[0]),chunk(parts[1],16)]
    p=proposal(('其他程式缺失',),'未補正')
    p['evidence']={f:['p1-16','p1-0'] for f in p['evidence']}
    assert validate_proposal('R01',p,cs)[2]==[]


def test_explicit_no_reply_and_bare_refusal_are_not_substantive_supplement():
    from foi_details.procedures import has_explicit_no_correction
    assert has_explicit_no_correction('本中心通知申請人補正具體請求標的。惟申請人逾期未向本中心補正資料。')
    assert has_explicit_no_correction('本中心通知申請人補正具體請求標的，惟經申請人表明不再提供相關資料。')
    assert not has_explicit_no_correction('申請人表明不再提供相關資料。')
    assert not has_explicit_no_correction('本中心通知補正。申請人提出補充資料，嗣表明不再提供相關資料。')


def test_institution_missing_seal_and_explicit_co_representative_consent():
    assert re.search(PATTERNS['欠缺簽名或蓋章'],r01_fact_view('評議申請書之申請人簽名或蓋章欄位亦僅有個人之簽名及蓋章，並無該幼兒園之大小章。'))
    assert re.search(PATTERNS['欠缺必要同意文件'],r01_fact_view('尚缺法定代理人關係證明文件、他方法定代理人之同意、共同代理或其一方不能行使權利之相關證明文件。'))


def test_specific_request_absence_in_initial_and_final_legal_relation_finding():
    for text in ['本件評議申請未具備具體明確請求標的。','申請人並未提出具體、明確且適於強制執行或指明其欲確認之具體法律關係或事實為何之請求標的。','申請人僅補充案關事實，並未有具體請求金額或標的。','關於本件爭議具體之法律關係及事實，均未見申請人詳為陳述及提供相關佐證。']:
        assert re.search(PATTERNS['請求標的不明確'],r01_fact_view(text))


def test_existing_signature_with_certification_and_free_will_issue_is_not_missing_signature():
    text='申請人無法親到公證處授權公證，但已就系爭授權書由律師擔保其授權簽名。系爭授權書本身未經我國駐外機關認證，本中心無從確認是否確由名義人簽署及有授權意思；是否出自自由意思及確有申請本件評議意思尚難認定。'
    view=r01_fact_view(text)
    assert not re.search(PATTERNS['欠缺簽名或蓋章'],view)
    assert re.search(PATTERNS['欠缺代理或授權文件'],view)
    assert re.search(PATTERNS['申請意思表示不明確'],view)


def test_no_forensic_jurisdiction_is_not_a_missing_application_signature():
    text='本中心並無實質調查權，且本中心非經認可之筆跡鑑定專業機構，尚難逕為判斷文書上簽名之真偽。'
    assert not re.search(PATTERNS['欠缺簽名或蓋章'],r01_fact_view(text))


def test_final_heir_consent_finding_does_not_become_initial_requirement():
    from foi_details.procedures import defect_source_supported
    from foi_details.tasks import r01_stage_schema,tasks_for
    text='申請人請求標的不明確。本中心通知申請人補正具體請求標的。申請人迄未補正。申請人亦未有申請人已取得其他繼承人全體同意之相關證據，是核屬申請不合程式。'
    cs=[chunk(text)]
    assert not defect_source_supported(cs,'欠缺必要同意文件','initial')
    assert defect_source_supported(cs,'欠缺必要同意文件','remaining')
    spec=r01_stage_schema(tasks_for('R01')[0],cs)
    assert '欠缺必要同意文件' not in spec['properties']['initial_defects']['items']['enum']


def test_old_pattern_path_cannot_bridge_an_unobserved_next_page_gap():
    cs=[chunk('本中心通知申請人補正，申請人未提出')]
    text='身分證影本；申請人逾期未補正資料。'
    cs.append(dict(snippet_id='p2-99',page=2,start=99,end=99+len(text),text=text,context_role='case_fact'))
    p=proposal(('欠缺身分證明文件',),'未補正');p['evidence']={f:['p1-0','p2-99'] for f in p['evidence']}
    assert any(x.startswith('DEFECT_EVIDENCE_REVIEW') for x in validate_proposal('R01',p,cs)[2])


def test_selecting_early_no_reply_cannot_hide_later_actual_response():
    a='本件申請人未提出評議申請書，本中心通知申請人補正。';b='申請人逾期未補正資料。';c='嗣申請人提出補充資料，但仍未提出評議申請書。'
    cs=[chunk(a),chunk(b,len(a)),chunk(c,len(a+b))];p=proposal(('欠缺評議申請書',),'未補正')
    p['evidence']={'初始程式缺失':[cs[0]['snippet_id']],'最終剩餘缺失':[cs[2]['snippet_id']],'補正結果':[cs[0]['snippet_id'],cs[1]['snippet_id']]}
    assert 'CORRECTION_RESPONSE_CONFLICT:補正結果' in validate_proposal('R01',p,cs)[2]


def test_explicit_still_missing_reference_cannot_be_treated_as_partial_cure():
    a='申請人請求標的不明確，亦未提出身分證影本，本中心通知申請人補正具體請求標的及身分證影本。';b='嗣申請人提出補充資料，惟仍未提出前開文件，且請求標的仍不明確。'
    cs=[chunk(a),chunk(b,len(a))];p=proposal(('請求標的不明確','欠缺身分證明文件'),'部分補正');p['remaining_defects']=['請求標的不明確']
    p['evidence']={'初始程式缺失':[cs[0]['snippet_id']],'最終剩餘缺失':[cs[1]['snippet_id']],'補正結果':[cs[1]['snippet_id']]}
    assert 'R01_AVAILABLE_DEFECT_OMITTED:最終剩餘缺失:欠缺身分證明文件' in validate_proposal('R01',p,cs)[2]


def test_actual_supplement_explanation_with_supplied_identity_ends_initial_notice():
    from foi_details.procedures import defect_source_supported
    text='申請人請求標的不明確。本中心通知申請人補正身分證影本及具體請求標的。惟申請人雖於112年4月9日（本中心收文日）補正說明，然僅據申請人補正業經蓋章之評議申請書尾頁及身分證影本，請求標的仍不明確。'
    assert not defect_source_supported([chunk(text)],'欠缺身分證明文件','remaining')


def test_supplied_documents_do_not_inherit_unrelated_negative_request_verb():
    from foi_details.r01_source_support import supports_defect
    for text,label in [('申請人仍未補正具體請求標的，僅提出身分證影本。','欠缺身分證明文件'),('申請人並未補正具體請求標的，僅再次陳述保費爭議及提出委任書。','欠缺代理或授權文件')]:
        assert not supports_defect(label,text,stage='remaining')


def test_business_application_names_are_not_evaluation_signature_defects():
    for form in ['保險契約內容／復效／補發保險單申請書','保險契約內容變更申請書','復效申請書']:
        text='申請人主張'+form+'並非本人簽名，欠缺簽名效力，保險公司卻已受理。'
        assert not re.search(PATTERNS['欠缺簽名或蓋章'],r01_fact_view(text))


def test_actual_later_explanations_count_as_content_response_only_after_notice():
    text='本中心通知申請人補正具體請求標的。嗣申請人雖陸續補充說明，仍未指明具體金額。'
    assert has_correction_response(text)
    assert not has_correction_response('本中心通知申請人陸續補充說明及相關資料。')
    assert has_correction_response('本中心書函通知補正事項。雖申請人於陸續補充說明，仍未指明請求。')


def test_center_still_unidentified_requested_legal_relation_is_nonconcrete():
    assert re.search(PATTERNS['請求標的不明確'],r01_fact_view('申請人經補正後仍未就其請求標的具體、明確或指明欲確認之具體法律關係。'))


def test_unsigned_underlying_policy_claim_does_not_supply_procedural_signature():
    text='本件申請人主張系爭保單均無被保險人之簽名，業務員告知由配偶代簽即可，應屬無效保單。'
    assert not re.search(PATTERNS['欠缺簽名或蓋章'],r01_fact_view(text))
