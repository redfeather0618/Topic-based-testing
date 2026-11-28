"""R08通用範圍及引用角色回歸；非人工驗收答案。"""
from foi_details.summaries import summary_candidates,resolve_summary

def chunks(text,cut=None):
 if cut is None:return [{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text}]
 return [{'snippet_id':'p1-'+str(a),'page':1,'start':a,'end':b,'text':text[a:b]} for a,b in [(0,cut),(cut,len(text))]]

def test_precedent_this_case_is_not_current_case_summary():
 text='二、次按「和解契約合法成立，兩造當事人即均應受該契約之拘束。」「本件兩造所定和解契約，本不以訂立書面為必要。」最高法院判決意旨參照。\n三、申請人就醫療住院保險金爭議與相對人達成和解。'
 found=summary_candidates(chunks(text))
 assert not any('本件兩造所定' in c['text'] or '均應受該契約' in c['text'] for c in found)
 assert any('醫療住院' in c['text'] for c in found)

def test_scope_condition_without_repeated_subject_is_retrievable_and_required():
 text='三、申請人就治療保險金與相對人合意，比照給付同一年度以二次為限，雙方已成立和解。\n四、申請人再請求該次治療保險金及利息。'
 source=chunks(text);found=summary_candidates(source)
 assert any('二次為限' in c['text'] for c in found)
 without=[c['candidate_id'] for c in found if '二次為限' not in c['text']]
 assert 'SUMMARY_SCOPE_CONDITION_MISSING:既有程序處理內容' in resolve_summary(without,source)[2]
 assert resolve_summary([c['candidate_id'] for c in found],source)[2]==[]

def test_generic_settlement_alone_is_not_specific_scope():
 source=chunks('本件理賠爭議已成立和解。申請人就傷害醫療事故申請給付。')
 found=summary_candidates(source);generic=next(c for c in found if '已成立和解' in c['text'])
 assert 'SUMMARY_SCOPE_MISSING:既有程序處理內容' in resolve_summary([generic['candidate_id']],source)[2]

def test_current_request_is_checked_when_present():
 source=chunks('申請人就貸款清償爭議與相對人成立調解。申請人本次再請求返還該筆貸款款項。')
 found=summary_candidates(source);first=next(c for c in found if '成立調解' in c['text'])
 assert 'SUMMARY_REQUEST_SCOPE_MISSING:既有程序處理內容' in resolve_summary([first['candidate_id']],source)[2]
 assert resolve_summary([c['candidate_id'] for c in found],source)[2]==[]

def test_scope_does_not_require_money_or_date_or_insurance():
 source=chunks('申請人就基金交易損失爭議與相對人成立調解。')
 assert resolve_summary([c['candidate_id'] for c in summary_candidates(source)],source)[2]==[]

def test_contiguous_snippets_preserve_sentence_and_all_original_anchors():
 text='申請人就信用卡交易款項與相對人成立和解。';source=chunks(text,12);found=summary_candidates(source)
 assert any(c['text']==text for c in found)
 value,evidence,flags=resolve_summary([c['candidate_id'] for c in found],source)
 assert flags==[] and value==text and len(evidence)==2
 assert all(text[e['start']:e['end']]==e['quote'] for e in evidence)

def test_real_current_case_supreme_court_procedure_is_not_dropped():
 source=chunks('三、經查，申請人就信用卡債務起訴，案件經最高法院判決確定。')
 found=summary_candidates(source)
 assert any('信用卡' in c['text'] for c in found)
 assert resolve_summary([c['candidate_id'] for c in found],source)[2]==[]

def test_late_case_scope_not_truncated_by_generic_contract_statements():
 source=chunks('本件理賠爭議已成立和解。'*35+'申請人就存款返還爭議與相對人達成和解。')
 found=summary_candidates(source)
 assert len(found)<=32 and any('存款返還' in c['text'] for c in found)

def test_source_gap_is_not_fabricated_into_one_sentence():
 source=[{'snippet_id':'p1-0','page':1,'start':0,'end':5,'text':'申請人就信'},{'snippet_id':'p1-99','page':1,'start':99,'end':111,'text':'用卡債務已經成立和解。'}]
 found=summary_candidates(source)
 assert not any('信用卡' in c['text'] for c in found)


def test_deictic_accident_and_generic_settlement_do_not_replace_actual_scope():
 source=chunks('申請人因住院治療向相對人申請醫療保險金。據此，申請人就系爭事故所生理賠爭議已成立和解。今申請人再就系爭事故主張相對人應予理賠。')
 found=summary_candidates(source);ids=[c['candidate_id'] for c in found if '系爭事故' in c['text']]
 assert 'SUMMARY_SCOPE_MISSING:既有程序處理內容' in resolve_summary(ids,source)[2]

def test_policy_background_alone_is_not_concrete_settled_event():
 source=chunks('四、經查，就上開爭議事件，申請人投保住院醫療定額保險附約。本人因住院治療申請理賠，雙方達成和解。')
 found=summary_candidates(source)
 assert not any(c['scope_hint'] and '投保' in c['text'] and '治療' not in c['text'] for c in found)
 assert any(c['scope_hint'] and '治療' in c['text'] for c in found)


def test_scope_retry_keeps_type_but_replaces_incomplete_summary_selection():
 from foi_details.guards import text_repair_context,assemble_text_patch
 source=chunks('申請人就治療保險金達成和解，同一年度給付以二次為限。申請人再請求該次治療保險金。')
 found=summary_candidates(source);candidate={'fields':{'既有程序類型':'和解成立','既有程序處理內容':None},'summary_selection':[found[-1]['candidate_id']],'evidence':{'既有程序類型':['p1-0'],'既有程序處理內容':['p1-0']},'missing':[]}
 repair=text_repair_context('R08',candidate,source,['SUMMARY_SCOPE_CONDITION_MISSING:既有程序處理內容'])
 assert repair['repair_fields']==['既有程序處理內容'] and repair['retained_summary_selection'] is None
 patch={**candidate,'summary_selection':[c['candidate_id'] for c in found]}
 merged,_=assemble_text_patch(candidate,patch,repair)
 assert merged['summary_selection']==patch['summary_selection'] and merged['fields']['既有程序類型']=='和解成立'
 assert repair['errors'][0]['source_candidates']

def test_r07_summary_repair_does_not_receive_r08_scope_instructions():
 from foi_details.guards import text_repair_context
 candidate={'fields':{'前案終結情形':'撤回','同一事件判斷基礎':'核心事實／交易事件相同','本案新增／差異事項':'新增原文未載證據'},'evidence':{'前案終結情形':['p1-0'],'同一事件判斷基礎':['p1-0'],'本案新增／差異事項':['p1-0']},'missing':[]}
 repair=text_repair_context('R07',candidate,chunks('申請人撤回前案，兩案核心交易事件相同，未敘明新增或差異。'),['SUMMARY_SUPPORT_REVIEW:本案新增／差異事項'])
 assert 'R08-' not in repair['errors'][0]['explanation']


def test_civil_code_intro_precedent_cannot_be_used_as_case_fact():
 source=chunks('二、按民法第736條規定，稱和解者，謂當事人約定互相讓步，以終止爭執。最高法院判決指出：「本件兩造就醫療保險金爭議成立和解。」\n三、本件爭議應不受理。')
 assert not any('本件兩造就醫療' in c['text'] for c in summary_candidates(source))

def test_completed_precedent_paragraph_does_not_swallow_unnumbered_current_facts():
 source=chunks('二、次按「和解契約合法成立，兩造均應受拘束。」最高法院判決意旨參照。\n申請人就住院治療保險金爭議與相對人達成和解。')
 found=summary_candidates(source)
 assert any('申請人就住院治療' in c['text'] for c in found)
 assert not any('均應受拘束' in c['text'] for c in found)


def test_statute_closure_before_precedent_does_not_promote_cited_case():
 source=chunks('二、按民法第736條規定，稱和解者，謂當事人約定互相讓步，以終止爭執，定有明文。最高法院判決指出：「本件兩造就醫療保險金爭議成立和解。」\n三、本件爭議應不受理。')
 assert not any('本件兩造就醫療' in c['text'] for c in summary_candidates(source))


def test_current_dated_event_required_instead_of_prior_payment_date():
 source=chunks('申請人就醫療保險金爭議達成和解。相對人先前就111年2月3日治療給付保險金。三、綜觀卷內資料，可知申請人係就其於111年9月8日接受碎石手術，向相對人申請保險理賠。')
 found=summary_candidates(source)
 current=next(c for c in found if '9月8日' in c['text'])
 assert current['current_event_hint'] is True
 selection=[c['candidate_id'] for c in found if c is not current]
 assert 'SUMMARY_CURRENT_EVENT_MISSING:既有程序處理內容' in resolve_summary(selection,source)[2]
 assert resolve_summary([current['candidate_id']],source)[2]==[]


def test_long_case_sentence_has_compact_exact_source_choices():
 text='申請人就醫療保險金爭議提出請求，'+('申請人提出保險契約資料供本中心審查，'*7)+'雙方同意同一年度給付二次為限，雙方已成立和解。'
 found=summary_candidates(chunks(text))
 assert found and max(len(c['text']) for c in found)<=120
 assert any(c['scope_condition_hint'] for c in found)
 assert all(text[c['start']:c['end']]==c['text'] for c in found)


def test_page_number_is_not_part_of_summary_candidate():
 text='-第2頁，共3頁-\n申請人就住院醫療保險金與相對人成立和解。'
 found=summary_candidates(chunks(text))
 assert found and all('-第' not in c['text'] for c in found)
 assert all(text[c['start']:c['end']]==c['text'] for c in found)


def test_redundant_long_selection_is_rejected_not_silently_trimmed():
 source=chunks(''.join('申請人就醫療保險金爭議請求給付'+('相關資料'*15)+str(i)+'。' for i in range(4)))
 selected=[c['candidate_id'] for c in summary_candidates(source)][:4]
 assert 'SUMMARY_CONCISENESS_REVIEW:既有程序處理內容' in resolve_summary(selected,source)[2]


def test_required_groups_are_source_ids_not_a_preselected_answer():
 from foi_details.summaries import summary_requirements
 source=chunks('綜觀卷內資料，可知申請人係就其於110年8月9日接受手術，向相對人申請保險理賠。')
 groups=summary_requirements(source);found=summary_candidates(source)
 assert groups['current_event_hint']==[found[0]['candidate_id']]
 assert groups['current_request_hint']==[found[0]['candidate_id']]
 assert resolve_summary([found[0]['candidate_id']],source)[2]==[]


def test_procedure_and_prior_payment_dates_do_not_create_current_event_requirement():
 from foi_details.summaries import summary_requirements
 source=chunks('申請人於110年8月9日提出評議申請，請求給付保險金。相對人先前就110年5月6日手術給付保險金，雙方成立和解。')
 assert summary_requirements(source)['current_event_hint']==[]


def test_summary_options_only_allow_verified_minimal_source_combinations():
 from foi_details.summaries import summary_options
 source=chunks('申請人就貸款清償爭議與相對人成立調解。申請人本次再請求返還該筆貸款款項。雙方就貸款債務成立調解。')
 options=summary_options(source)
 assert options
 for option in options:
  assert resolve_summary(option,source)[2]==[]
  from foi_details.summaries import summary_requirements
  groups=[set(ids) for ids in summary_requirements(source).values() if ids]
  assert not any(all(set(option[:i]+option[i+1:]) & group for group in groups) for i in range(len(option)))


def test_minimal_options_preserve_separate_actual_procedure_outcome():
 from foi_details.summaries import summary_options
 source=chunks('申請人就信用卡債務起訴。法院判決相對人應返還溢收利息，判決確定。')
 candidates={c['candidate_id']:c for c in summary_candidates(source)}
 options=summary_options(source)
 assert options
 assert all(any('返還溢收利息' in candidates[s]['text'] for s in option) for option in options)


def test_policy_reinstatement_is_concrete_scope():
 source=chunks('三、申請人為此請求系爭保單復效衍生爭議。四、兩造已和解，申請人不再請求。')
 assert any(c['scope_hint'] and '復效' in c['text'] for c in summary_candidates(source))
