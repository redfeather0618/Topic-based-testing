"""本機PDF分類；輸出JSON及人工主表同24欄的文件層CSV草稿。"""
import argparse,json
from pathlib import Path
from .pdf import classify_pdf
from .csv_export import build_row,case_rows,write_csv,header_from_pdf
from .integration import analysis_identity


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pdf',type=Path,nargs='+');parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
    values=[];rows=[];pending=[]
    for path in args.pdf:
        header=''
        try:
            raw=path.read_bytes();value=classify_pdf(raw)
            header=header_from_pdf(raw)
        except Exception as exc:
            value={'status':'needs_review','r_codes':[],'uncertain_codes':[],'review_reasons':['PDF_PARSE_FAILED'],'error_type':type(exc).__name__}
        value.update(analysis_identity(value.get('case_numbers', [])))
        value['source_file']=str(path);values.append(value)
        row=build_row(value,header_text=header)
        if row is not None:
            expanded=list(case_rows(row,value['case_aliases']))
            rows.extend(expanded)
            if value['status']=='needs_review':pending.extend(expanded)
    (args.output/'results.json').write_text(json.dumps(values,ensure_ascii=False,indent=2),encoding='utf8')
    write_csv(args.output/'主表.csv',rows);write_csv(args.output/'待確認.csv',pending)
    print(json.dumps({'documents':len(values),'needs_review':len(pending)},ensure_ascii=False))

if __name__=='__main__':main()
