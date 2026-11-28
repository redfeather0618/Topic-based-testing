"""待確認實例去識別化：來源轉折、補正缺失與相依角色修補。"""
import json
import pytest
from foi_details.procedures import scenario_witness_ids, r01_remaining_view, PATTERNS
from foi_details.tasks import empty_proposal
from foi_details.task_provider import TaskOllamaProvider
from foi_details.pipeline import validate_proposal
from tests.rcode.test_detail_reason_boundaries import chunks
from tests.rcode.test_scenario_decision_task import scenario_answer


@pytest.mark.parametrize('text,label',[
 ('至申請人主張銀行未落實管理部分，此實涉銀行內部行政事項，核其性質與金融商品或服務所生民事爭議有間。','內部行政、經營管理或人事事項'),
 ('查就申請人主張保險金部分，觀諸卷附要保書，故申請人並非系爭保險之身故保險金受益人，是申請人以自己名義申請，當事人不適格。','申請人不是該項請求的權利主體'),
 ('經查，申請人雖為要保人及被保險人之母親，惟被保險人未列名為申請人，要保人非醫療保險金適格之請求權人。','申請人不是該項請求的權利主體'),
])
def test_case_findings_are_not_hidden_as_claims(text,label):
    assert scenario_witness_ids(chunks(text),label)


def test_explicit_remaining_request_defect_after_actual_supplement():
    import re
    text='申請人請求不明確。並經申請人提出補充資料，本中心收文。惟查，前述補充資料中，申請人仍未提出明確一定、具體合法及適於強制執行之請求標的。'
    assert re.search(PATTERNS['請求標的不明確'],r01_remaining_view(text))
    assert not re.search(PATTERNS['請求標的不明確'],'申請人已提出明確一定、具體合法及適於強制執行之請求標的。')


def test_verified_new_scenario_can_recheck_previously_ambiguous_party():
    cs=chunks('經查，相對人某租賃有限公司核非主管機關公告之金融服務業。申請人以該公司為相對人提出評議申請，有當事人不適格之情。')
    sid=cs[0]['snippet_id'];raw=empty_proposal('R06')
    raw.update(party_selection='申請人',party_evidence=[sid])
    raw['field_selections'].update({'本次請求範圍':[sid],'判斷理由':[sid]})
    calls=[]
    def exchange(body):
        task=json.loads(body['messages'][1]['content'])['task']['task_id'];calls.append(task)
        if task=='scenario':answer=scenario_answer('R06',['相對人不是該項爭議的適格對象'],{'相對人不是該項爭議的適格對象':[sid]})
        else:
            assert task=='party'
            answer={'fields':{'不適格對象':None},'evidence':{'不適格對象':[]},'party_selection':'相對人','party_evidence':[sid]}
        return {'message':{'content':json.dumps(answer,ensure_ascii=False)}}
    result=TaskOllamaProvider(transport=exchange)('R06',cs,{'title':'規則','rows':[]},repair_candidate=raw)
    assert calls==['scenario','party']
    assert not result.task_errors
    assert result.proposal['party_selection']=='相對人'
    assert not validate_proposal('R06',result.proposal,cs)[2]


def test_role_source_can_be_explicit_entitlement_instead_of_stock_phrase():
    from foi_details.provider import OllamaProvider
    cs=chunks('經查，申請人雖為要保人及被保險人之母親，惟被保險人未列名為申請人，要保人非醫療保險金適格之請求權人。')
    schema,_,_=OllamaProvider().prepare('R06',cs,{'title':'規則','rows':[]})
    assert schema['properties']['party_evidence']['minItems']==1


def test_dependency_cannot_drop_an_independently_supported_applicant_role():
    from foi_case_details.repair import dependent_recheck_flags
    cs=chunks('經查，申請人並非被保險人，相對人亦非主管機關公告之金融服務業。')
    sid=cs[0]['snippet_id'];before=empty_proposal('R06');before['party_selection']='申請人'
    after=empty_proposal('R06');after.update(party_selection='相對人',party_evidence=[sid],scenario_selection=['相對人不是該項爭議的適格對象'],scenario_support=[{'scenario':'相對人不是該項爭議的適格對象','snippet_ids':[sid]}])
    assert not dependent_recheck_flags('R06',before,after,cs)


def test_claim_alone_stays_unverified_without_an_adjudicative_frame():
    text='申請人主張其管理措施部分，此實涉內部行政事項。經查，本案並非內部行政事項。'
    assert not scenario_witness_ids(chunks(text),'內部行政、經營管理或人事事項')


def test_party_quote_must_prove_the_selected_role_independently():
    a='經查，申請人並非系爭保單之被保險人。';b='相對人某公司實非主管機關公告之金融服務業。'
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(a),'text':a,'context_role':'case_fact'},
        {'snippet_id':'p2-0','page':2,'start':0,'end':len(b),'text':b,'context_role':'case_fact'}]
    raw=empty_proposal('R06');label='申請人不是該項請求的權利主體'
    raw.update(scenario_selection=[label],scenario_support=[{'scenario':label,'snippet_ids':['p1-0']}],party_selection='申請人',party_evidence=['p2-0'])
    raw['field_selections'].update({'本次請求範圍':['p1-0'],'判斷理由':['p1-0']})
    assert 'PARTY_EVIDENCE_REVIEW:不適格對象' in validate_proposal('R06',raw,cs)[2]


def test_cross_page_professional_role_requires_a_complete_source_bundle():
    from foi_details.provider import OllamaProvider
    a='經查，申請人於某日申購系爭商品，嗣申請人於'
    b='某日填寫「專業投資人申請書」，從而，申請人就系爭商品即非金保法所稱金融消費者，而有當事人不適格之情事。'
    cs=[{'snippet_id':'p1-0','page':1,'start':0,'end':len(a),'text':a,'context_role':'case_fact'},
        {'snippet_id':'p2-0','page':2,'start':0,'end':len(b),'text':b,'context_role':'case_fact'}]
    schema,_,_=OllamaProvider().prepare('R06',cs,{'title':'規則','rows':[]})
    refs=schema['properties']['party_evidence']
    assert ['p1-0','p2-0'] in refs.get('enum',[])
    assert ['p2-0'] not in refs['enum']
    from foi_details.tasks import schema_errors
    assert not schema_errors(['p1-0','p2-0'],refs)
