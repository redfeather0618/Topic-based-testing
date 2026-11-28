"""Case主表投影，不把文件多碼灌入所有Case或覆寫原細表。"""
import copy
from foi_rcode.csv_export import HEADERS
from foi_cases.workbook import apply_cases

def fixture():
    doc='doc-'+'a'*64
    row=['115-1','115年評字第1號','不受理決定書','其他','','','','',*['NO','YES','YES','NO','NO','NO','NO','NO','NO'],'R02; R03','','','','','','',doc,'classified',2,'pdfs/roc115/不受理決定書/其他/a.pdf']
    data={'sheets':[{'name':'主表_全量','headers':HEADERS+['PDF文件ID','機器分類狀態','本工作簿細表列數','原檔相對路徑'],'rows':[row]},{'name':'待確認清單','headers':['類別','ID','案號','碼','原因','處理','意見'],'rows':[]},{'name':'R02_細表','headers':['原人工值'],'rows':[['既有標註']]}]}
    cases=[]
    for n,code in enumerate(['R02','R03'],1):cases.append({'case_id':f'115-1-C{n}','case_count':2,'case_content':f'請求{n}','case_result':'不受理','r_code_results':{f'R{i:02}':'YES' if f'R{i:02}'==code else 'NO' for i in range(1,10)},'final_r_codes':[code],'draft_scope_id':f'S{n:02}','evidence':[],'validation_errors':[]})
    return doc,data,{'document_id':doc,'status':'validated_draft','cases':cases,'validation_errors':[]}

def test_cases_expand_rows_without_copying_whole_document_codes():
    doc,data,out=fixture();before=copy.deepcopy(data);new=apply_cases(data,{doc:out});rows=new['sheets'][0]['rows']
    assert len(rows)==2 and [r[17] for r in rows]==['R02','R03']
    assert [r[5] for r in rows]==['115-1-C1','115-1-C2']
    assert new['sheets'][2]==before['sheets'][2] and data==before

def test_missing_case_result_stays_unprocessed_not_fake_c1():
    _,data,_=fixture();new=apply_cases(data,{})
    assert new['sheets'][0]['rows'][0][4:8]==['','','','']
    assert new['case_export']['unprocessed_documents']==1

def test_duplicate_case_ids_across_pdf_versions_are_not_published_as_unique():
    doc,data,out=fixture();other='doc-'+'b'*64;r=copy.deepcopy(data['sheets'][0]['rows'][0]);r[24]=other;data['sheets'][0]['rows'].append(r)
    out2=copy.deepcopy(out);out2['document_id']=other;new=apply_cases(data,{doc:out,other:out2})
    assert all(r[5] is None for r in new['sheets'][0]['rows'])
    assert any('CASE_ID_VERSION_COLLISION' in r[4] for r in new['sheets'][1]['rows'])

def test_completed_human_main_reference_does_not_become_a_new_review_todo():
    doc,data,out=fixture();out['status']='human_reference';out['validation_errors']=['HUMAN_REFERENCE_NOT_NEW_PDF_APPROVAL']
    new=apply_cases(data,{doc:out})
    assert new['sheets'][1]['rows']==[]


def test_document_policy_uses_pdf_version_not_case_id_as_unique_source():
    from foi_cases.policy import POLICY_VERSION
    doc,data,out=fixture();out['cases']=out['cases'][:1];out['cases'][0]['case_count']=1;out['case_policy']=POLICY_VERSION
    other='doc-'+'b'*64;row=copy.deepcopy(data['sheets'][0]['rows'][0]);row[24]=other;data['sheets'][0]['rows'].append(row)
    out2=copy.deepcopy(out);out2['document_id']=other
    new=apply_cases(data,{doc:out,other:out2})
    assert all(row[5]=='115-1-C1' for row in new['sheets'][0]['rows'])
    assert not any('CASE_ID_VERSION_COLLISION' in row[4] for row in new['sheets'][1]['rows'])
