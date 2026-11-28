"""唯讀結果API契約測試；只建立合成快照，不呼叫分類器或爬蟲。"""
import csv
import hashlib
import io
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from foi_api.app import create_app
from foi_api.config import Settings
from foi_rcode.core import VERSION
from foi_rcode.csv_export import HEADERS
from foi_rcode.sections import VERSION as SECTION_VERSION

BASE='/api/v1/rcode'
AUTH={'Authorization':'Bearer test'}


def seed(root,key,case='114-1',codes=None,status='classified',uncertain=None):
    sha=hashlib.sha256(key.encode()).hexdigest();doc='doc-'+sha
    value={'version':VERSION,'document_id':doc,'pdf_sha256':sha,'status':status,
           'case_numbers':[case] if case else [],'r_codes':codes if codes is not None else ['R08'],
           'uncertain_codes':uncertain or [],'review_reasons':['BODY_FINAL_CLAUSE_CONFLICT'] if status=='needs_review' else [],
           'human_review_status':'not_performed','effective_case_mapping':False,'page_count':2}
    path=root/'api/rcode'/VERSION/(doc+'.json');path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value),encoding='utf8')
    section=root/'api/sections'/SECTION_VERSION/(doc+'.json');section.parent.mkdir(parents=True,exist_ok=True)
    year,number=case.split('-') if case else ('','')
    section.write_text(json.dumps({'document_id':doc,'pdf_sha256':sha,'version':SECTION_VERSION,'sections':[{'kind':'header','spans':[{'text':f'【{year}年評字第{int(number):06d}號】' if case else ''}]}]}),encoding='utf8')
    return value


def metadata(root,values):
    records=[]
    for value,day,category in values:
        records.append({'record_id':value['document_id'][-8:],'case_number':'官方原始案號',
                        'pdf_download':{'sha256':value['pdf_sha256'],'status':'downloaded'},
                        'decision_category':{'value':'100'},'decision_date':day,
                        'dispute_type':{'label':category},'source':{'pdf_url':'https://ods.foi.org.tw/test.pdf'}})
    path=root/'metadata/source.json';path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps({'records':records}),encoding='utf8')


@pytest.fixture
def dataset(tmp_path):
    a=seed(tmp_path,'a',codes=['R03','R08'])
    b=seed(tmp_path,'b','114-2',['R03'],'needs_review',['R09'])
    c=seed(tmp_path,'c','115-3',['R04'])
    d=seed(tmp_path,'d')
    seed(tmp_path,'excluded','114-4',[],status='out_of_scope')
    metadata(tmp_path,[(a,'114.02.07','甲類'),(b,'114.02.08','乙類'),(d,'114.02.07','甲類')])
    app=create_app(Settings(token='test',data_root=tmp_path,annotation_root=tmp_path/'gold'))
    return tmp_path,app,[a,b,c,d]


def get(client,path,**kwargs):return client.get(BASE+path,headers=AUTH,**kwargs)


def csv_rows(response):
    assert response.status_code==200,response.text
    assert response.content.startswith(b'\xef\xbb\xbf')
    reader=csv.DictReader(io.StringIO(response.content.decode('utf-8-sig')))
    assert reader.fieldnames==HEADERS
    return list(reader)


def test_all_six_endpoints_auth_and_shared_totals(dataset):
    root,app,values=dataset;c=TestClient(app)
    paths=['/results','/summary','/filter-options','/review-queue','/exports/main.csv','/exports/review.csv']
    for path in paths:assert c.get(BASE+path).status_code==401
    listing=get(c,'/results').json();assert listing['total']==4
    assert listing['dataset_totals']=={'stored_results':5,'eligible_results':4,'excluded_out_of_scope':1}
    sid=listing['snapshot_id'];params={'snapshot_id':sid}
    stats=get(c,'/summary',params=params).json();assert stats['total_documents']==4 and stats['needs_review']==1
    assert stats['multi_code_documents']==1
    assert sum(x['confirmed_documents'] for x in stats['by_r_code'])==5
    assert len(csv_rows(get(c,'/exports/main.csv',params=params)))==4
    assert get(c,'/review-queue',params=params).json()['total']==1
    assert len(csv_rows(get(c,'/exports/review.csv',params=params)))==1
    options=get(c,'/filter-options',params=params).json();assert options['total_documents']==4
    assert options['snapshot_id']==sid


@pytest.mark.parametrize('params,expected',[
    ([('r_code','R03'),('r_code','R08')],3),
    ([('r_code','R03'),('r_code','R08'),('code_match','all')],1),
    ({'r_code':'R03','uncertain_code':'R09'},1),
    ({'case_number':'114年評字第000001號'},2),
    ({'case_year':114},3),
    ({'date_from':'2025-02-07','date_to':'2025-02-07'},2),
    ({'dispute_category':'乙類'},1),
    ({'review_reason':'BODY_FINAL_CLAUSE_CONFLICT'},1),
])
def test_filter_list_summary_csv_agree(dataset,params,expected):
    root,app,_=dataset;c=TestClient(app)
    pairs=list(params.items()) if isinstance(params,dict) else params
    listing=get(c,'/results',params=pairs).json();assert listing['total']==expected
    pinned=pairs+[('snapshot_id',listing['snapshot_id'])]
    assert get(c,'/summary',params=pinned).json()['total_documents']==expected
    rows=csv_rows(get(c,'/exports/main.csv',params=pinned));assert len(rows)==expected
    assert {i['pdf_sha256'] for i in listing['items']}=={next(i['pdf_sha256'] for i in listing['items'] if i['pdf_sha256'] in row['review_note\n標註備註']) for row in rows}


@pytest.mark.parametrize('path,params',[
    ('/results',{'r_code':'R10'}),('/results',{'page':0}),('/summary',{'page':1}),
    ('/exports/main.csv',{'page_size':20}),('/results',{'case_number':'模糊案號'}),
    ('/results',{'date_from':'2025-02-08','date_to':'2025-02-07'}),
    ('/review-queue',{'status':'classified'}),('/exports/review.csv',{'status':'classified'}),
    ('/results',{'ignored_typo':'x'}),('/results',{'version':'../../secret'}),
])
def test_reject_invalid_queries(dataset,path,params):
    _,app,_=dataset;assert get(TestClient(app),path,params=params).status_code==422


def test_snapshot_stays_stable_and_expires(dataset):
    root,app,_=dataset;c=TestClient(app)
    old=get(c,'/results').json();sid=old['snapshot_id']
    seed(root,'new','114-9')
    assert get(c,'/results',params={'snapshot_id':sid}).json()['total']==4
    assert len(csv_rows(get(c,'/exports/main.csv',params={'snapshot_id':sid})))==4
    assert get(c,'/results').json()['total']==5
    assert get(c,'/results',params={'snapshot_id':sid,'version':'other'}).status_code==409
    service=app.state.result_queries;clock=service.clock;service.clock=lambda:clock()+10000
    assert get(c,'/results',params={'snapshot_id':sid}).status_code==409
    assert get(c,'/results').json()['snapshot_id']!=sid


def test_empty_root_new_gets_never_write_files(tmp_path):
    c=TestClient(create_app(Settings(token='test',data_root=tmp_path,annotation_root=tmp_path/'gold')))
    for path in ['/results','/summary','/filter-options','/review-queue','/exports/main.csv','/exports/review.csv']:
        response=get(c,path);assert response.status_code==200,response.text
        if path.endswith('.csv'):assert csv_rows(response)==[]
    assert list(tmp_path.rglob('*'))==[]
    assert get(c,'/results',params={'version':'not_present'}).status_code==404


def test_source_conflicts_and_missing_are_not_guessed(dataset):
    root,app,values=dataset;a=values[0]
    metadata(root,[(a,'114.02.07','甲類'),(a,'114.02.08','乙類')])
    c=TestClient(app);response=get(c,'/results',params={'document_id':a['document_id']}).json()
    row=response['items'][0];assert row['decision_date'] is None and row['decision_date_status']=='conflicting'
    assert row['dispute_category'] is None and row['status']=='classified'
    assert get(c,'/results',params={'date_from':'2025-02-07','date_to':'2025-02-08'}).json()['total']==0


def test_broken_metadata_degrades_json_but_blocks_source_filters_and_export(dataset):
    root,app,_=dataset;(root/'metadata/source.json').write_text('broken')
    c=TestClient(app)
    response=get(c,'/results');assert response.status_code==200
    assert response.json()['warnings']
    assert get(c,'/results',params={'date_from':'2025-02-07'}).status_code==503
    assert get(c,'/exports/main.csv').status_code==503
    assert get(c,'/filter-options').status_code==503


def test_corrupt_result_is_not_silently_skipped(dataset):
    root,app,values=dataset
    (root/'api/rcode'/VERSION/(values[0]['document_id']+'.json')).write_text('{}')
    response=get(TestClient(app),'/results');assert response.status_code==503
    assert response.json()['error']['code']=='result_index_unavailable'

def test_pagination_csv_identity_and_no_source_writes(dataset):
    root,app,_=dataset;c=TestClient(app)
    before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}
    first=get(c,'/results',params={'page_size':1}).json();sid=first['snapshot_id']
    ids=[]
    for page in range(1,5):ids += [i['document_id'] for i in get(c,'/results',params={'snapshot_id':sid,'page':page,'page_size':1}).json()['items']]
    assert len(ids)==len(set(ids))==4
    response=get(c,'/exports/main.csv',params={'snapshot_id':sid})
    assert response.headers['x-snapshot-id']==sid and response.headers['x-result-count']=='4'
    assert all(any(doc in row['review_note\n標註備註'] for row in csv_rows(response)) for doc in ids)
    assert get(c,'/results',params={'snapshot_id':sid,'page':99}).json()['items']==[]
    after={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}
    assert before==after


def test_corruption_does_not_destroy_old_snapshot(dataset):
    root,app,values=dataset;c=TestClient(app)
    sid=get(c,'/results').json()['snapshot_id']
    path=root/'api/rcode'/VERSION/(values[0]['document_id']+'.json');path.write_text('{bad json')
    assert get(c,'/results').status_code==503
    assert get(c,'/summary',params={'snapshot_id':sid}).json()['total_documents']==4
    assert len(csv_rows(get(c,'/exports/main.csv',params={'snapshot_id':sid})))==4


def test_cross_year_date_filter_and_unknown_last_in_both_sort_orders(dataset):
    root,app,values=dataset
    metadata(root,[(values[0],'113.12.31','甲類'),(values[1],'114.01.01','乙類'),(values[3],'114.02.07','甲類')])
    c=TestClient(app)
    assert get(c,'/results',params={'date_from':'2024-12-31','date_to':'2025-01-01'}).json()['total']==2
    for order in ['asc','desc']:
        rows=get(c,'/results',params={'sort_by':'decision_date','sort_order':order}).json()['items']
        assert rows[-1]['decision_date'] is None
        assert rows[-1]['case_years']==[115]


def test_same_source_sha_is_required(dataset):
    root,app,values=dataset
    metadata(root,[(values[0],'114.02.07','甲類')])
    c=TestClient(app)
    row=get(c,'/results',params={'document_id':values[3]['document_id']}).json()['items'][0]
    assert row['case_numbers']==values[0]['case_numbers']
    assert row['source_match_status']=='unmatched' and row['decision_date'] is None
    assert row['status']=='classified'


def test_unknown_reason_and_duplicate_code_query(dataset):
    _,app,_=dataset;c=TestClient(app)
    assert get(c,'/results',params={'review_reason':'unknown_reason'}).status_code==200
    assert get(c,'/results',params={'review_reason':'unknown_reason'}).json()['total']==0
    assert get(c,'/results',params=[('r_code','R03')]*12).json()['total']==2
    assert get(c,'/results',params={'date_from':'123'}).status_code==422


def test_csv_matches_legacy_formatter(dataset):
    from foi_rcode.csv_export import build_row,header_from_sections
    root,app,_=dataset;c=TestClient(app)
    listing=get(c,'/results').json();rows=csv_rows(get(c,'/exports/main.csv',params={'snapshot_id':listing['snapshot_id']}))
    for item,row in zip(listing['items'],rows):
        value=json.loads((root/'api/rcode'/VERSION/(item['document_id']+'.json')).read_text())
        section=json.loads((root/'api/sections'/SECTION_VERSION/(item['document_id']+'.json')).read_text())
        expected=build_row(value,header_text=header_from_sections(section),dispute_category=item['dispute_category'] or '')
        assert [row[h] for h in HEADERS]==[expected[h.split('\n')[0]] for h in HEADERS]


def test_iso_date_not_misread_as_roc_date(dataset):
    root,app,values=dataset
    metadata(root,[(values[0],'2025-02-07','甲類')])
    c=TestClient(app);item=get(c,'/results',params={'document_id':values[0]['document_id']}).json()['items'][0]
    assert item['decision_date'] is None,'未確認的來源日期格式不得被推成3936年'


def test_snapshot_build_retries_and_never_publishes_unstable_mix(dataset,monkeypatch):
    from dataclasses import replace
    root,app,_=dataset;service=app.state.result_queries;original=service._capture;calls=[]
    def unstable(version):
        inv=original(version);calls.append(1)
        return replace(inv,signature=inv.signature+(len(calls),))
    monkeypatch.setattr(service,'_capture',unstable)
    response=get(TestClient(app),'/results')
    assert response.status_code==503 and response.json()['error']['code']=='snapshot_build_busy'
    assert len(calls)==6


def test_readonly_index_missing_and_corrupt_are_not_recreated(dataset):
    root,app,_=dataset;c=TestClient(app)
    assert all(i['pdf_location_status']=='missing_index' for i in get(c,'/results').json()['items'])
    path=root/'api/documents.sqlite3';path.write_bytes(b'not sqlite')
    before=path.read_bytes()
    assert all(i['pdf_location_status']=='unavailable_index' for i in get(c,'/results').json()['items'])
    assert path.read_bytes()==before


def test_historical_versions_are_separate_and_cache_is_bounded(dataset):
    root,app,values=dataset
    v=dict(values[0],version='older');p=root/'api/rcode/older'/(v['document_id']+'.json');p.parent.mkdir();p.write_text(json.dumps(v))
    c=TestClient(app)
    assert get(c,'/results',params={'version':'older'}).json()['total']==1
    service=app.state.result_queries;service.max_snapshots=1
    first=get(c,'/results').json()['snapshot_id']
    get(c,'/results',params={'version':'older'})
    assert get(c,'/results',params={'snapshot_id':first}).status_code==409


def test_cors_exposes_download_snapshot_headers(dataset):
    _,app,_=dataset;c=TestClient(app)
    response=c.get(BASE+'/exports/main.csv',headers={**AUTH,'Origin':'http://localhost:5173'})
    exposed=response.headers['access-control-expose-headers'].lower()
    for header in ['x-snapshot-id','x-classification-version','x-result-count','content-disposition']:assert header in exposed

@pytest.mark.parametrize('payload',[None,[],42,'valid-json-wrong-shape'])
@pytest.mark.parametrize('kind',['result','sections'])
def test_wrong_json_top_level_is_reported_as_unavailable(dataset,payload,kind):
    root,app,values=dataset;doc=values[0]['document_id']
    folder=root/'api/rcode'/VERSION if kind=='result' else root/'api/sections'/SECTION_VERSION
    (folder/(doc+'.json')).write_text(json.dumps(payload),encoding='utf8')
    response=get(TestClient(app,raise_server_exceptions=False),'/results')
    assert response.status_code==503
    assert response.json()['error']['code']=='result_index_unavailable'

def test_captured_result_bytes_remain_readable_after_source_replaced(dataset):
    from foi_rcode.integration import load_result
    root,_,values=dataset;value=values[0]
    path=root/'api/rcode'/VERSION/(value['document_id']+'.json');captured=path.read_bytes()
    path.write_text('null',encoding='utf8')
    result=load_result(root,value['document_id'],VERSION,raw=captured)
    assert result['r_codes']==value['r_codes'] and result['pdf_sha256']==value['pdf_sha256']
    with pytest.raises(ValueError):load_result(root,value['document_id'],VERSION)
