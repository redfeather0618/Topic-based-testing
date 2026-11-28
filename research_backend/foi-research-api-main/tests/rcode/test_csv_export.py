"""CSV遵循人工主表表頭，但不虛構Case或人工簽核。"""
import csv,hashlib,json
from pathlib import Path
import pytest
from foi_rcode.core import VERSION

HEADERS=[
 'document_id\n統一案件編號','original_case_no\n原始案號','document_type\n文件類型','dispute_category\n原始爭議類型',
 'case_count\nCase 數量','case_id\nCase 編號','case_content\nCase／請求內容簡述','case_result\nCase 程序結果',
 'R01\n申請不合程式','R02\n非屬金融消費爭議','R03\n未先申訴','R04\n申訴處理未逾 30 日','R05\n逾法定期限',
 'R06\n當事人不適格','R07\n曾申請評議而不成立','R08\n已有確定／成立程序','R09\n其他規定情形',
 'final_r_codes\n最終 R Code','additional_legal_citations\n其他法律引用','review_note\n標註備註','標註狀態','標註者','檢核狀態','檢核者']

def result(status='classified',codes=None,uncertain=None):
 digest=hashlib.sha256(b'example').hexdigest()
 return {'document_id':'doc-'+digest,'pdf_sha256':digest,'version':VERSION,'status':status,
 'r_codes':codes if codes is not None else ['R02','R06'],'uncertain_codes':uncertain or [],'case_numbers':['115-82'],
 'review_reasons':[] if status=='classified' else ['UNCERTAIN_OR_CONFLICTING_REASON']}

def test_exact_sheet_headers_and_identity_no_fake_case(tmp_path):
 from foi_rcode.csv_export import build_row,write_csv
 value=result();row=build_row(value,header_text='不受理決定書【115 年評字第000082號】',dispute_category='失能認定')
 target=tmp_path/'主表.csv';write_csv(target,[row])
 assert target.read_bytes().startswith(b'\xef\xbb\xbf')
 with target.open(encoding='utf-8-sig',newline='') as f:table=list(csv.reader(f))
 assert table[0]==HEADERS and len(table[1])==24
 assert row['document_id']=='115-82' and row['original_case_no']=='115 年評字第000082號'
 assert row['R02']==row['R06']=='YES' and row['R01']=='NO' and row['final_r_codes']=='R02; R06'
 assert all(row[k]=='' for k in ['case_count','case_id','case_content','case_result','標註者','檢核者'])
 assert row['檢核狀態']=='未完成' and value['pdf_sha256'] in row['review_note']

def test_uncertainty_and_parse_failure_are_not_no():
 from foi_rcode.csv_export import build_row
 row=build_row(result('needs_review',['R02'],['R09']))
 assert row['R02']=='YES' and row['R09']=='UNCLEAR' and row['R01']=='UNCLEAR'
 assert row['final_r_codes']=='R02' and row['original_case_no']==''
 failure=build_row({'status':'needs_review','r_codes':[],'review_reasons':['PDF_PARSE_FAILED']})
 assert failure['document_type']=='UNCLEAR' and failure['document_id']==''
 assert all(failure['R0'+str(n)]=='UNCLEAR' for n in range(1,10))

def test_multiple_numbers_not_inventing_single_document_or_cases():
 from foi_rcode.csv_export import build_row
 value=result();value['case_numbers']=['115-82','115-83']
 row=build_row(value,header_text='【115年評字第000082、000083號】')
 assert row['document_id']==row['case_id']==row['case_count']==''
 assert row['original_case_no']=='115年評字第000082、000083號'
 assert '115-82' in row['review_note'] and '115-83' in row['review_note']

def test_out_of_scope_excluded():
 from foi_rcode.csv_export import build_row
 assert build_row(result('out_of_scope',[])) is None

def test_export_existing_results_without_reclassification(tmp_path,monkeypatch):
 from foi_rcode.csv_export import export_all
 from foi_rcode import integration
 folder=tmp_path/'api/rcode'/VERSION;folder.mkdir(parents=True)
 values=[result(),result('needs_review',['R02'],['R09'])]
 values[1]['document_id']='doc-'+'b'*64;values[1]['pdf_sha256']='b'*64
 for value in values:(folder/(value['document_id']+'.json')).write_text(json.dumps(value),encoding='utf8')
 original={p.name:p.read_bytes() for p in folder.glob('*.json')}
 monkeypatch.setattr(integration,'classify_pdf',lambda *_:pytest.fail('不得重跑分類'))
 summary=export_all(tmp_path)
 assert summary['rows']==2 and summary['needs_review']==1
 with (folder/'csv/主表.csv').open(encoding='utf-8-sig',newline='') as f:assert len(list(csv.reader(f)))==3
 with (folder/'csv/待確認.csv').open(encoding='utf-8-sig',newline='') as f:assert len(list(csv.reader(f)))==2
 assert original=={p.name:p.read_bytes() for p in folder.glob('*.json')}

def test_upload_cache_hit_also_exports(tmp_path,monkeypatch):
 from foi_rcode import integration
 import foi_rcode.sections as sections
 value=result();raw=b'example'
 monkeypatch.setattr(sections,'store_sections',lambda *_:None)
 monkeypatch.setattr(integration,'classify_pdf',lambda _:value)
 integration.classify_and_store(tmp_path,raw)
 target=tmp_path/'api/rcode'/VERSION/'csv/主表.csv'
 assert target.exists()
 target.unlink()
 monkeypatch.setattr(integration,'classify_pdf',lambda *_:pytest.fail('快取命中不得重跑'))
 _,reused=integration.classify_and_store(tmp_path,raw)
 assert reused and target.exists()


def test_cli_and_source_category_use_same_contract(tmp_path,monkeypatch):
 import sys
 from foi_rcode import __main__ as cli
 source=tmp_path/'source.pdf';source.write_bytes(b'example')
 monkeypatch.setattr(cli,'classify_pdf',lambda _:result())
 monkeypatch.setattr(cli,'header_from_pdf',lambda _:'【115年評字第000082號】')
 monkeypatch.setattr(sys,'argv',['foi_rcode',str(source),'--output',str(tmp_path/'new-export')])
 cli.main()
 with (tmp_path/'new-export/主表.csv').open(encoding='utf-8-sig',newline='') as f:
  rows=list(csv.reader(f));assert rows[0]==HEADERS and rows[1][1]=='115年評字第000082號'


def test_exact_hash_source_labels_and_conflicts(tmp_path):
 from foi_rcode.csv_export import export_all
 value=result();folder=tmp_path/'api/rcode'/VERSION;folder.mkdir(parents=True)
 (folder/(value['document_id']+'.json')).write_text(json.dumps(value),encoding='utf8')
 metadata=tmp_path/'metadata';metadata.mkdir()
 def record(label,category='100'):
  return {'decision_category':{'value':category},'dispute_type':{'label':label},'pdf_download':{'sha256':value['pdf_sha256']}}
 (metadata/'source.json').write_text(json.dumps({'records':[record('必要性醫療'),record('不應採用','I03')]}),encoding='utf8')
 export_all(tmp_path)
 def read():
  with (folder/'csv/主表.csv').open(encoding='utf-8-sig',newline='') as f:return list(csv.reader(f))[1]
 assert read()[3]=='必要性醫療'
 export_all(tmp_path,records=[record('其他來源分類')])
 assert read()[3]=='' and '來源爭議類型不同' in read()[19]


def test_api_export_failure_is_retryable_without_reclassifying(tmp_path,monkeypatch):
 from fastapi.testclient import TestClient
 from foi_api.app import create_app
 from foi_api.config import Settings
 from foi_rcode import integration,csv_export
 import foi_rcode.sections as sections
 value=result();calls=[]
 monkeypatch.setattr(sections,'store_sections',lambda *_:None)
 def classify(_):calls.append(True);return value
 monkeypatch.setattr(integration,'classify_pdf',classify)
 original=csv_export.write_csv
 monkeypatch.setattr(csv_export,'write_csv',lambda *_:(_ for _ in ()).throw(OSError('private file path')))
 with TestClient(create_app(Settings(token='test',data_root=tmp_path,annotation_root=tmp_path/'gold'))) as api:
  first=api.post('/api/v1/rcode/classify',content=b'example',headers={'Authorization':'Bearer test'})
  assert first.status_code==503 and first.json()['error']['code']=='CSV_EXPORT_FAILED' and 'private' not in first.text
  monkeypatch.setattr(csv_export,'write_csv',original)
  again=api.post('/api/v1/rcode/classify',content=b'example',headers={'Authorization':'Bearer test'})
  assert again.status_code==200 and len(calls)==1
 assert not (tmp_path/'gold').exists()
def test_shared_pdf_aliases_use_same_api_result_and_export_rows(tmp_path):
 from fastapi.testclient import TestClient
 from foi_api.app import create_app
 from foi_api.config import Settings
 from foi_rcode.csv_export import export_all

 value=result()
 value['case_numbers']=['115-900001','115-900002']
 folder=tmp_path/'api/rcode'/VERSION
 folder.mkdir(parents=True)
 (folder/(value['document_id']+'.json')).write_text(json.dumps(value),encoding='utf8')
 headers={'Authorization':'Bearer test'}
 prefix='/api/v1/rcode'
 expected=[{'case_number':n,'case_id':n+'-C1'} for n in value['case_numbers']]
 with TestClient(create_app(Settings(token='test',data_root=tmp_path,annotation_root=tmp_path/'gold'))) as api:
  index=api.get(prefix+'/results',headers=headers).json()
  assert index['total']==1 and index['items'][0]['case_aliases']==expected
  assert api.get(index['items'][0]['result_url'],headers=headers).json()['case_aliases']==expected
  full=api.get(prefix+'/exports/main.csv',headers=headers)
  assert full.status_code==200 and full.headers['X-Result-Count']=='2'
  filtered=api.get(prefix+'/exports/main.csv',headers=headers,params={'case_number':'115-900002'})
  rows=list(csv.reader(filtered.content.decode('utf-8-sig').splitlines(keepends=True)))
  assert filtered.headers['X-Result-Count']=='1' and rows[1][5]=='115-900002-C1'
 assert export_all(tmp_path)['rows']==2
 assert full.content==(folder/'csv/主表.csv').read_bytes()
 rows=list(csv.reader(full.content.decode('utf-8-sig').splitlines(keepends=True)))
 assert [row[5] for row in rows[1:]]==[alias['case_id'] for alias in expected]
 assert rows[1][8:18]==rows[2][8:18]
