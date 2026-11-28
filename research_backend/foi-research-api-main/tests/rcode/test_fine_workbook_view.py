"""細表顯示精簡不可遺失欄位值、引用、版本對照或待確認。"""
import copy,hashlib
import pytest
from foi_details.contract import FIELDS
from scripts.fine_workbook_view import project_fine_tables,REMOVED_FIELDS

COMMON=['草稿列ID','PDF首頁案號','Case ID（草稿或原人工參考）','來源類別','內容與引文檢核','待確認原因','原標註狀態','原檢核狀態','原檢核者','原文證據編號','原檔相對路徑','PDF SHA-256','你的確認意見','你的建議修正','生成規則版本','本輪重驗規則版本','Case範圍來源','細表承接方式','文件／範圍ID','正式映射狀態','來源綁定提示']

def fixture(tmp_path):
    root=tmp_path/'data';pdf=root/'pdfs/原檔.pdf';pdf.parent.mkdir(parents=True);pdf.write_bytes(b'original pdf bytes');digest=hashlib.sha256(pdf.read_bytes()).hexdigest()
    sheets=[];evidence=[]
    for code,fields in FIELDS.items():
        headers=COMMON+fields;values={k:'原值：'+k for k in fields}
        values.update({'草稿列ID':code+'-draft','PDF首頁案號':'115-82','Case ID（草稿或原人工參考）':'115-82-C1','來源類別':'既有人工資料','內容與引文檢核':'待確認','待確認原因':'保留原有矛盾','原文證據編號':code+'-E1；'+code+'-E2','原檔相對路徑':'pdfs/原檔.pdf','PDF SHA-256':digest,'你的確認意見':'原確認意見','你的建議修正':'原建議修正'})
        sheets.append({'name':code+'_細表','headers':headers,'rows':[[values.get(h) for h in headers]]})
        evidence += [[code+'-E'+str(n),code+'-draft','115-82',code,'欄位',n,10,18,'逐字原文'+str(n),'pdfs/原檔.pdf'] for n in (1,2)]
    sheets += [{'name':'原文依據','headers':['證據編號','草稿列ID','PDF首頁案號','R Code','標註欄位','PDF頁碼','起始字元','結束字元','逐字原文','原檔相對路徑'],'rows':evidence},{'name':'待確認清單','headers':['原因'],'rows':[['原矛盾']]},{'name':'既有人工資料','headers':['原值'],'rows':[['已完成']] }]
    return root,{'sheets':sheets}

def test_all_nine_codes_preserve_values_rows_and_other_sheets(tmp_path):
    root,data=fixture(tmp_path);before=copy.deepcopy(data);out=project_fine_tables(data,root,tmp_path/'export/book.xlsx')
    assert data==before and [s['name'] for s in out['sheets']]==[s['name'] for s in data['sheets']]
    assert len(REMOVED_FIELDS)==12
    for old,new in zip(data['sheets'][:9],out['sheets'][:9]):
        code=old['name'][:3];h=new['headers'];v=dict(zip(h,new['rows'][0]));original=dict(zip(old['headers'],old['rows'][0]))
        assert len(new['rows'])==1 and not set(h)&set(REMOVED_FIELDS)
        assert len(h)==8+len([f for f in FIELDS[code] if f!='判斷理由'])
        assert v['Case ID']=='115-82-C1' and v['原始PDF連結']=='../data/pdfs/原檔.pdf'
        assert v['待確認原因']=='保留原有矛盾' and v['來源類別']=='既有人工資料'
        for f in FIELDS[code]:assert original[f] in (v['原文依據'] if f=='判斷理由' else v[f])
        assert all(s in v['原文依據'] for s in [code+'-E1',code+'-E2','逐字原文1','逐字原文2','第1頁','第2頁'])
        assert '確認意見：原確認意見' in v['複核備註'] and '建議修正：原建議修正' in v['複核備註']
        assert new['pdf_link_column']==h.index('原始PDF連結')
    assert out['sheets'][9:]==data['sheets'][9:]

def test_missing_evidence_is_rejected_not_silently_omitted(tmp_path):
    root,data=fixture(tmp_path);data['sheets'][9]['rows'].pop(0)
    with pytest.raises(ValueError,match='EVIDENCE_NOT_FOUND'):project_fine_tables(data,root,tmp_path/'book.xlsx')

def test_evidence_from_another_draft_is_rejected(tmp_path):
    root,data=fixture(tmp_path);data['sheets'][9]['rows'][0][1]='another-draft'
    with pytest.raises(ValueError,match='EVIDENCE_OWNER_MISMATCH'):project_fine_tables(data,root,tmp_path/'book.xlsx')

def test_unknown_column_is_not_silently_dropped(tmp_path):
    root,data=fixture(tmp_path);data['sheets'][0]['headers'].append('未規劃的新欄位');data['sheets'][0]['rows'][0].append('不能遺失')
    with pytest.raises(ValueError,match='UNEXPECTED_FINE_COLUMNS'):project_fine_tables(data,root,tmp_path/'book.xlsx')

def test_pdf_hash_difference_is_rejected(tmp_path):
    root,data=fixture(tmp_path);(root/'pdfs/原檔.pdf').write_bytes(b'changed')
    with pytest.raises(ValueError,match='PDF_IDENTITY_MISMATCH'):project_fine_tables(data,root,tmp_path/'book.xlsx')

def test_missing_values_stay_blank_and_dates_are_not_combined(tmp_path):
    root,data=fixture(tmp_path);s=data['sheets'][4]
    for key in FIELDS['R05']:s['rows'][0][s['headers'].index(key)]=None
    out=project_fine_tables(data,root,tmp_path/'book.xlsx');v=dict(zip(out['sheets'][4]['headers'],out['sheets'][4]['rows'][0]))
    assert all(v[key] is None for key in FIELDS['R05'])

def test_normal_export_entrypoint_uses_compact_fine_view(tmp_path):
    from scripts.export_annotation_workbook import project_workbook
    from foi_rcode.csv_export import HEADERS
    root,data=fixture(tmp_path);digest=hashlib.sha256((root/'pdfs/原檔.pdf').read_bytes()).hexdigest()
    headers=HEADERS[:18]+['PDF文件ID','機器分類狀態','原檔相對路徑']
    row=['115-82','115年評字第82號','不受理決定書','其他',1,'115-82-C1','原本案情','不受理',*['YES']*9,'; '.join(FIELDS),'doc-'+digest,'needs_review','pdfs/原檔.pdf']
    data['sheets'].insert(0,{'name':'主表_全量','headers':headers,'rows':[row]})
    new=project_workbook(data,root,tmp_path/'book.xlsx')
    assert new['sheets'][0]['rows'][0][:18]==row[:18]
    assert new['sheets'][1]['headers'][0]=='Case ID'
    assert len(new['sheets'][1]['headers'])==11

def test_current_fine_tables_follow_main_before_history(tmp_path):
    root,data=fixture(tmp_path)
    main={'name':'主表_全量','headers':['原主表'],'rows':[['不改值']]}
    history={'name':'R01_原文件細表','headers':['歷史'],'rows':[['保留']]}
    data['sheets']=[main,history,*data['sheets']]
    new=project_fine_tables(data,root,tmp_path/'book.xlsx')
    assert [s['name'] for s in new['sheets'][:10]]==['主表_全量',*[c+'_細表' for c in FIELDS]]
    assert new['sheets'][0]==main and new['sheets'][10]==history
