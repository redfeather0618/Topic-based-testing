"""主表呈現可精簡，但不能補造Case、遺失多碼或改寫人工參考。"""
import copy
import hashlib
import pytest
from foi_rcode.csv_export import HEADERS
from scripts.export_annotation_workbook import project_workbook, exclude_import_sources


def source(tmp_path):
    root=tmp_path/'data';pdf=root/'pdfs'/'測試.pdf';pdf.parent.mkdir(parents=True);pdf.write_bytes(b'original bytes')
    digest=hashlib.sha256(pdf.read_bytes()).hexdigest()
    headers=HEADERS+['PDF文件ID','機器分類狀態','本工作簿細表列數','原檔相對路徑']
    row=['115-82','115年評字第82號','不受理決定書','其他',2,'115-82-C1','第一請求','不受理',*['YES','NO','YES','NO','NO','NO','NO','NO','NO'],'R01; R03','其他法條','原備註','已完成','原標註者','已完成','原檢核者','doc-'+digest,'classified',2,'pdfs/測試.pdf']
    other=copy.deepcopy(row);other[5]='115-82-C2';other[6]='第二請求';other[8]='NO';other[10]='YES';other[17]='R03'
    data={'sheets':[{'name':'主表_全量','headers':headers,'rows':[row,other]},{'name':'既有人工資料','headers':['檢核者'],'rows':[['原檢核者']]},{'name':'待確認清單','headers':['原因'],'rows':[['日期順位待確認']]}]}
    return root,data


def test_projection_keeps_case_scope_multicode_and_other_sheets(tmp_path):
    root,data=source(tmp_path);before=copy.deepcopy(data)
    new=project_workbook(data,root,tmp_path/'delivery'/'book.xlsx')
    h=new['sheets'][0]['headers'];rows=new['sheets'][0]['rows']
    assert len(h)==20 and len(rows)==2
    assert [r[5:8] for r in rows]==[['115-82-C1','第一請求','不受理'],['115-82-C2','第二請求','不受理']]
    assert rows[0][17]=='R01; R03' and rows[1][17]=='R03'
    assert rows[0][-1]=='../data/pdfs/測試.pdf'
    assert new['sheets'][1:]==before['sheets'][1:] and data==before
    assert not set(['標註狀態','標註者','檢核狀態','檢核者','PDF文件ID','原檔相對路徑']) & set(h)


def test_unconfirmed_case_fields_remain_blank(tmp_path):
    root,data=source(tmp_path)
    data['sheets'][0]['rows'][0][4:8]=['','','','']
    new=project_workbook(data,root,tmp_path/'book.xlsx')
    assert new['sheets'][0]['rows'][0][4:8]==['','','','']


def test_link_cannot_point_outside_pdf_root(tmp_path):
    root,data=source(tmp_path);data['sheets'][0]['rows'][0][-1]='../secret.pdf'
    with pytest.raises(ValueError,match='PATH_OUTSIDE_PDF_ROOT'):
        project_workbook(data,root,tmp_path/'book.xlsx')


def test_link_must_match_original_pdf_identity(tmp_path):
    root,data=source(tmp_path);(root/'pdfs/測試.pdf').write_bytes(b'changed')
    with pytest.raises(ValueError,match='PDF_IDENTITY_MISMATCH'):
        project_workbook(data,root,tmp_path/'book.xlsx')


def test_missing_source_column_is_not_silently_filled(tmp_path):
    root,data=source(tmp_path);data['sheets'][0]['headers'][5]='不存在的欄位'
    with pytest.raises(ValueError,match='MISSING_SOURCE_COLUMN'):
        project_workbook(data,root,tmp_path/'book.xlsx')


def test_retired_imports_do_not_return_in_workbook_or_evidence(tmp_path):
    root,data=source(tmp_path);before=copy.deepcopy(data)
    bad='doc-'+'a'*64;row=copy.deepcopy(data['sheets'][0]['rows'][0]);row[24]=bad;row[27]='pdfs/imports/'+bad[4:]+'.pdf'
    data['sheets'][0]['rows'].append(row)
    data['sheets'] += [
        {'name':'R02_細表','headers':['草稿列ID','PDF SHA-256','來源類別','內容與引文檢核'],'rows':[['D1',bad[4:],'本批自動草稿','待確認'],['D2',before['sheets'][0]['rows'][0][24][4:],'本批自動草稿','待確認']]},
        {'name':'原文依據','headers':['證據編號','草稿列ID'],'rows':[['E1','D1'],['E2','D2']]},
    ]
    data['sheets'][2]['rows'] += [['細表','D1'],['細表','D2'],['主表',bad]]
    cleaned=exclude_import_sources(data)
    assert len(cleaned['sheets'][0]['rows'])==2
    assert cleaned['sheets'][1]==data['sheets'][1]
    assert cleaned['sheets'][-2]['rows']==[data['sheets'][-2]['rows'][1]]
    assert cleaned['sheets'][-1]['rows']==[['E2','D2']]
    assert cleaned['sheets'][2]['rows']==[['日期順位待確認'],['細表','D2']]
    assert len(data['sheets'][0]['rows'])==3  # 封存輸入不改寫


def test_export_filters_retired_import_before_reading_missing_pdf(tmp_path):
    root,data=source(tmp_path);data['sheets'][0]['rows'][0][-1]='pdfs/imports/retired.pdf'
    new=project_workbook(data,root,tmp_path/'book.xlsx')
    assert len(new['sheets'][0]['rows'])==1
