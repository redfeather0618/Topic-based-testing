"""已封存Case摘要沿用；來源不符時不得靜默發布。"""
import pytest
import json
from foi_rcode.csv_export import build_row
from tests.rcode.test_csv_export import result

def test_saved_summary_is_used_without_changing_classification():
    value=result()
    saved={'document_id':value['document_id'],'pdf_sha256':value['pdf_sha256'],
           'formal_case_mapping':False,'case_count':1,'cases':[{'case_id':'115-82-C1',
           'case_content':'既有封存的請求摘要','case_result':'不受理'}]}
    row=build_row(value,case_outcome=saved)
    assert row['case_content']=='既有封存的請求摘要'
    assert row['case_id']=='115-82-C1' and row['final_r_codes']=='R02; R06'
    assert row['檢核者']==''
    saved['pdf_sha256']='0'*64
    with pytest.raises(ValueError,match='CASE_OUTPUT_IDENTITY_MISMATCH'):
        build_row(value,case_outcome=saved)

def test_saved_case_loader_rejects_tampered_bytes(tmp_path, synthetic_rule_snapshot):
    from foi_rcode.csv_export import saved_case
    from foi_cases.worker import encoded,sha,save
    from foi_cases.core import VERSION
    from foi_details.source import source_path
    value=result();doc=value['document_id']
    cp=tmp_path/'api/rcode'/value['version']/(doc+'.json')
    sp=tmp_path/'api/sections/sections-v2'/(doc+'.json')
    save(cp,value);save(sp,{})
    source={'document_id':doc,'classification_version':value['version'],
            'classification_sha256':sha(cp.read_bytes()),'section_sha256':sha(sp.read_bytes()),
            'rule_snapshot_sha256':sha(source_path().read_bytes()),'contract_version':VERSION,'model':'qwen3.5:9b'}
    jid='cj-'+sha(encoded(source));dest=tmp_path/'api/cases'/VERSION/(jid+'.json')
    payload={'document_id':doc,'pdf_sha256':doc[4:],'source':source,'job_id':jid,
             'formal_case_mapping':False,'cases':[{'case_content':'已封存請求'}]}
    save(dest,payload);save(tmp_path/'api/cases/jobs'/(jid+'.json'),{'status':'validated_draft',
        'result_path':dest.relative_to(tmp_path).as_posix(),'result_sha256':sha(dest.read_bytes())})
    assert saved_case(tmp_path,value)['cases']==payload['cases']
    payload['cases'][0]['case_content']='遭改寫';save(dest,payload)
    with pytest.raises(ValueError,match='CASE_OUTPUT_INTEGRITY_MISMATCH'):saved_case(tmp_path,value)

def test_case_cache_changes_invalidate_new_query_snapshot(tmp_path):
    from foi_rcode.result_query import ResultQueryService
    service=ResultQueryService(tmp_path)
    before=service._capture(result()['version']).signature
    file=tmp_path/'api/cases/jobs/example.json';file.parent.mkdir(parents=True)
    file.write_text(json.dumps({'status':'validated_draft'}),encoding='utf8')
    assert service._capture(result()['version']).signature!=before

@pytest.mark.parametrize('cases', [[],[{'case_id':'115-82-C1'},{'case_id':'115-82-C2'}]])
def test_valid_empty_or_multiple_case_archive_keeps_document_row(cases):
    value=result();saved={'document_id':value['document_id'],'pdf_sha256':value['pdf_sha256'],
        'formal_case_mapping':False,'cases':cases}
    row=build_row(value,case_outcome=saved)
    assert row['document_id']=='115-82' and row['R02']=='YES'
    assert row['case_id']==row['case_content']==row['case_result']==''
    assert '未壓成單Case' in row['review_note']

def test_case_worker_skips_unavailable_private_snapshot(tmp_path, monkeypatch):
    from foi_cases.worker import enqueue, load_current, save
    value = result()
    doc = value['document_id']
    save(tmp_path/'api/rcode'/value['version']/(doc+'.json'), value)
    save(tmp_path/'api/sections/sections-v2'/(doc+'.json'), {})
    monkeypatch.setenv('FOI_DETAIL_SOURCE_SNAPSHOT', str(tmp_path/'missing.json'))
    assert enqueue(tmp_path, value) is None
    assert load_current(tmp_path, value) is None
    assert not (tmp_path/'api/cases/jobs').exists()
