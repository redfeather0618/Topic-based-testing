"""登錄既有collection並輸出唯讀索引；不搬移PDF或改寫metadata。"""
import argparse,json,hashlib
from pathlib import Path
from foi_storage import default_data_root,register_sources,source_files,path_base_for,resolve_source_path
from foi_storage.migration import LocationIndex

def build_index(data_root):
    items=[];locations=LocationIndex(data_root)
    for source in source_files(data_root):
        raw=source.read_bytes();data=json.loads(raw)
        if not isinstance(data.get('records'),list):raise ValueError(f'來源格式錯誤：{source}')
        for original in data['records']:
          versions=[(original,False)]
          for version in original.get('file_versions',[]):
            versions.append(({**original,'local_files':{'pdf_path':version['path']},'pdf_download':{'sha256':version['sha256']}},True))
          for r,historical in versions:
            loc=(r.get('local_files') or {}).get('pdf_path') or (r.get('local_files') or {}).get('planned_pdf_path')
            path=resolve_source_path(loc,path_base_for(source,data_root)) if loc else None
            if path:path=locations.resolve(source,r,path)
            expected=(r.get('pdf_download') or {}).get('sha256')
            actual=hashlib.sha256(path.read_bytes()).hexdigest() if path and path.is_file() else None
            items.append({'record_id':r.get('record_id'),'case_number':r.get('case_number'),
                          'collection_roc_year':data.get('query',{}).get('roc_year'),
                          'document_type':r.get('decision_category'),'pdf_sha256':expected,'historical_version':historical,
                          'actual_sha256':actual,'source_manifest':str(source),'manifest_sha256':hashlib.sha256(raw).hexdigest(),
                          'original_path':loc,'current_path':str(path) if path else None,
                          'status':'verified_bytes' if expected and actual==expected else 'unknown' if actual is None or expected is None else 'hash_conflict'})
    return {'schema_version':1,'record_occurrences':len(items),'unique_records':len({r['record_id'] for r in items}),
            'unique_file_versions':len({(r['record_id'],r['pdf_sha256']) for r in items if r['pdf_sha256']}),
            'records':items,'version_policy':'保留所有來源版本；API沿用crawled_at最新優先，同時間依來源路徑排序取第一筆；不將metadata-only記錄視為本機bytes驗證'}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--data-root',type=Path,default=default_data_root())
    parser.add_argument('--register-root',action='append',type=Path);parser.add_argument('--path-base',type=Path)
    parser.add_argument('--report',required=True,type=Path);args=parser.parse_args()
    if args.register_root:
        if args.path_base is None:parser.error('--register-root須提供--path-base')
        register_sources(args.data_root,args.register_root,args.path_base)
    report=build_index(args.data_root)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    with args.report.open('x',encoding='utf8') as stream:json.dump(report,stream,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in report.items() if k!='records'},ensure_ascii=False))

if __name__=='__main__':main()
