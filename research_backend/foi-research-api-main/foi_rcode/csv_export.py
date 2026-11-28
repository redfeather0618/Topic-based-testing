"""主表同欄位的文件層機器草稿；不產生Case映射或人工簽核。"""
import argparse,csv,json,os,re,tempfile
from pathlib import Path
import portalocker
from .core import VERSION,header_numbers

CSV_SCHEMA_VERSION='case-screening-24-v1'
HEADERS=[
 'document_id\n統一案件編號','original_case_no\n原始案號','document_type\n文件類型','dispute_category\n原始爭議類型',
 'case_count\nCase 數量','case_id\nCase 編號','case_content\nCase／請求內容簡述','case_result\nCase 程序結果',
 'R01\n申請不合程式','R02\n非屬金融消費爭議','R03\n未先申訴','R04\n申訴處理未逾 30 日','R05\n逾法定期限',
 'R06\n當事人不適格','R07\n曾申請評議而不成立','R08\n已有確定／成立程序','R09\n其他規定情形',
 'final_r_codes\n最終 R Code','additional_legal_citations\n其他法律引用','review_note\n標註備註','標註狀態','標註者','檢核狀態','檢核者']
FIELDS=[h.split('\n')[0] for h in HEADERS]
CODES=[f'R0{n}' for n in range(1,10)]

class CsvExportError(RuntimeError):
    pass


def build_row(value,*,header_text='',dispute_category='',sections=None,case_outcome=None):
    if value['status']=='out_of_scope':return None
    row=dict.fromkeys(FIELDS,'');numbers=list(dict.fromkeys(value.get('case_numbers',[])))
    yes=set(value.get('r_codes',[]));unclear=set(value.get('uncertain_codes',[]))
    if (yes|unclear)-set(CODES) or yes&unclear:raise ValueError('INVALID_CSV_R_CODES')
    row['document_id']=numbers[0] if len(numbers)==1 else ''
    original=[]
    for match in re.finditer(r'【([^】]+)】',header_text):
        ids=header_numbers('【'+''.join(match[1].split())+'】')
        if ids and set(ids)<=set(numbers):original.append(match[1].strip())
    row['original_case_no']='；'.join(dict.fromkeys(original))
    row['document_type']='不受理決定書' if value['status']=='classified' or numbers or value.get('classification_input') else 'UNCLEAR'
    row['dispute_category']=dispute_category
    for code in CODES:
        row[code]='YES' if code in yes else 'UNCLEAR' if code in unclear or value['status']!='classified' else 'NO'
    row['final_r_codes']='; '.join(code for code in CODES if row[code]=='YES')
    row['標註狀態']=row['檢核狀態']='未完成'
    notes=['文件層機器草稿，非正式Case列；Case拆分、請求摘要、Case結果及其他法律引用未確認',
           '機器分類狀態='+value['status'],'分類版本='+value.get('version','未知')]
    if len(numbers)>1:notes.append('PDF列有多案號='+', '.join(numbers))
    if value.get('pdf_sha256'):notes.append('PDF SHA-256='+value['pdf_sha256'])
    if value.get('document_id'):notes.append('API文件ID='+value['document_id'])
    if unclear:notes.append('待確認碼='+', '.join(sorted(unclear)))
    if value.get('review_reasons'):notes.append('原因='+', '.join(value['review_reasons']))
    row['review_note']='；'.join(notes)
    if sections is not None:
        from foi_cases.policy import document_case
        policy=document_case(value,sections)
        if policy is not None:
            case=policy['cases'][0]
            for key in ('case_count','case_id','case_content','case_result'):row[key]=case.get(key) if case.get(key) is not None else ''
            row['review_note']='不受理文件依維護者政策固定一Case；各碼細表分別標註；非人工簽核；'+row['review_note'].replace(notes[0],'Case數已確認；請求簡述與其他法律引用依來源保留待確認')
    if case_outcome is not None:
        if (case_outcome.get('document_id')!=value.get('document_id') or
            case_outcome.get('pdf_sha256')!=value.get('pdf_sha256') or
            case_outcome.get('formal_case_mapping') is not False):
            raise ValueError('CASE_OUTPUT_IDENTITY_MISMATCH')
        cases=case_outcome.get('cases',[])
        if case_outcome.get('case_count',len(cases))!=len(cases):raise ValueError('CASE_OUTPUT_COUNT_MISMATCH')
        if len(cases)!=1:
            # 合法的多Case人工封存及空候選，保留文件列與原封存，不能拖垮整批查詢。
            for key in ('case_id','case_content','case_result'):row[key]=''
            row['case_count']=len(cases) if cases else ''
            row['review_note']+='；封存Case候選數='+str(len(cases))+'，文件CSV未壓成單Case；請另查Case原始結果'
            return row
        case=cases[0]
        for key in ('case_id','case_content','case_result'):row[key]=case.get(key) if case.get(key) is not None else ''
        row['case_count']=1
        row['review_note']+='；沿用來源指紋與封存雜湊核對相符的Case草稿，非新增人工檢核'
    return row


def case_rows(row, aliases, *, case_number=None, case_year=None):
    """依首頁案號展開同一份 PDF 的主表草稿。"""
    if not aliases or row['case_count'] not in ('', 1):
        yield row
        return
    for alias in aliases:
        number = alias['case_number']
        if case_number and number != case_number:
            continue
        if case_year and int(number.split('-')[0]) != case_year:
            continue
        yield {
            **row,
            'document_id': number,
            'case_id': alias['case_id'],
            'case_count': 1,
            'review_note': row['review_note'] + '；同一PDF共用內文、分類與細表',
        }


def saved_case(root,value):
    """僅有已封存工作才讀取；既有loader核對來源及輸出雜湊，不呼叫模型。"""
    if not (Path(root)/'api/cases/jobs').exists():return None
    from foi_cases.worker import load_current
    return load_current(root,value)


def write_csv(path,rows):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='.csv-export-',suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream);writer.writerow(HEADERS)
            for row in rows:writer.writerow([row.get(field,'') for field in FIELDS])
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


def header_from_sections(value):
    return ''.join(sp['text'] for s in (value or {}).get('sections',[]) if s['kind']=='header' for sp in s['spans'])


def header_from_pdf(raw):
    import io
    from pypdf import PdfReader
    page=PdfReader(io.BytesIO(raw),strict=True).pages[0].extract_text() or ''
    return re.split(r'主\s*文|判\s*斷\s*理\s*由',page,maxsplit=1)[0]


def _source_labels(root,records):
    from foi_storage import source_files
    labels={}
    def collect(items):
        for record in items:
            if (record.get('decision_category') or {}).get('value')!='100':continue
            label=(record.get('dispute_type') or {}).get('label')
            digest=(record.get('pdf_download') or {}).get('sha256')
            if digest and label:labels.setdefault(digest,set()).add(label)
    if (root/'metadata').exists() or (root/'registry/sources.json').exists():
        for source in source_files(root):collect(json.loads(source.read_text(encoding='utf-8-sig')).get('records',[]))
    collect(records)
    return labels


def export_all(root,*,version=VERSION,records=()):
    """只讀已保存JSON及精確SHA對照的來源標籤；不重跑分類或讀取人工答案。"""
    from .integration import load_result
    from .sections import VERSION as SECTION_VERSION
    root=Path(root).resolve()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}',version):raise ValueError('INVALID_VERSION')
    folder=root/'api/rcode'/version;dest=folder/'csv';lock=root/'locks'/('rcode-csv-'+version+'.lock')
    lock.parent.mkdir(parents=True,exist_ok=True)
    try:
        with portalocker.Lock(str(lock),mode='a+b',timeout=30):
            labels=_source_labels(root,records);rows=[];pending=[];excluded=0
            for file in sorted(folder.glob('doc-*.json')):
                value=load_result(root,file.stem,version)
                section_file=root/'api/sections'/SECTION_VERSION/(file.stem+'.json')
                sections=json.loads(section_file.read_text(encoding='utf8')) if section_file.exists() else None
                names=sorted(labels.get(value['pdf_sha256'],set()))
                row=build_row(value,header_text=header_from_sections(sections),dispute_category=names[0] if len(names)==1 else '',sections=sections,case_outcome=saved_case(root,value))
                if row is None:excluded+=1;continue
                if len(names)>1:row['review_note']+='；來源爭議類型不同，未擅自選值='+', '.join(names)
                expanded=list(case_rows(row,value['case_aliases']))
                rows.extend(expanded)
                if value['status']=='needs_review':pending.extend(expanded)
            write_csv(dest/'主表.csv',rows);write_csv(dest/'待確認.csv',pending)
            return {'schema_version':CSV_SCHEMA_VERSION,'rows':len(rows),'needs_review':len(pending),'excluded':excluded,'columns':len(HEADERS)}
    except (OSError,ValueError,KeyError,portalocker.exceptions.LockException) as exc:
        raise CsvExportError('CSV_EXPORT_FAILED') from exc


def main():
    from foi_storage import default_data_root
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root',type=Path,default=default_data_root());parser.add_argument('--version',default=VERSION)
    args=parser.parse_args();print(json.dumps(export_all(args.data_root,version=args.version),ensure_ascii=False))

if __name__=='__main__':main()
