"""共用資料根及唯讀來源登錄；不搬移或改寫原始metadata。"""
import json
import hashlib
import os
from pathlib import Path

PROJECT_ROOT=Path(__file__).resolve().parents[1]

def default_data_root():
    value=Path(os.environ.get('FOI_DATA_ROOT',str(PROJECT_ROOT.parent/'data/foi_ods'))).expanduser()
    return (PROJECT_ROOT/value).resolve()

def resolve_source_path(value, path_base):
    """相對路徑基準由來源登錄明確指定，不依字首猜測。"""
    return (Path(path_base)/Path(value)).resolve()

def register_sources(data_root, roots, path_base):
    root=Path(data_root).resolve()
    entries=[]
    configured={}
    for value in roots:
        item=Path(value['root'] if isinstance(value,dict) else value).resolve()
        base=Path(value['path_base'] if isinstance(value,dict) else path_base).resolve()
        if item in configured and configured[item]!=base:raise ValueError('來源路徑基準衝突')
        configured[item]=base
    for item,base in sorted(configured.items()):
        if not (item/'metadata').is_dir():raise ValueError(f'來源metadata目錄不存在：{item}')
        entries.append({'root':str(item),'path_base':str(base),'read_only':item!=root})
    target=root/'registry/sources.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('x',encoding='utf8') as stream:
        json.dump({'schema_version':1,'write_root':str(root),'sources':entries},stream,ensure_ascii=False,indent=2)
    return target

def source_entries(data_root):
    root=Path(data_root).resolve();p=root/'registry/sources.json'
    if not p.exists():return [{'root':str(root),'path_base':str(root.parent.parent),'read_only':False}]
    try:
        data=json.loads(p.read_text(encoding='utf8'))
        if data['schema_version']!=1 or Path(data['write_root']).resolve()!=root or not data['sources']:
            raise ValueError('來源登錄版本或寫入根不符')
        entries=data['sources']
        for e in entries:
            if not Path(e['root']).is_absolute() or not Path(e['path_base']).is_absolute():raise ValueError('來源須為絕對路徑')
            if not (Path(e['root'])/'metadata').is_dir():raise ValueError(f"已登錄來源不存在：{e['root']}")
        return entries
    except (KeyError,TypeError,json.JSONDecodeError) as exc:raise ValueError('來源登錄格式錯誤') from exc

def source_files(data_root):
    from foi_ods_scope import IGNORED_METADATA_SUFFIXES
    files=[]
    for entry in source_entries(data_root):
        folder=Path(entry['root'])/'metadata'
        if not folder.is_dir():raise ValueError(f'來源metadata目錄不存在：{folder}')
        files.extend(p for p in folder.glob('*.json') if p.name!='collection_registry.json' and not p.name.endswith(IGNORED_METADATA_SUFFIXES))
        files.extend((Path(entry['root'])/'collections').glob('*.metadata.json'))
    return sorted(set(files))

def path_base_for(metadata_path,data_root):
    path=Path(metadata_path).resolve()
    for entry in source_entries(data_root):
        if path.parent in (Path(entry['root'])/'metadata',Path(entry['root'])/'collections'):return Path(entry['path_base'])
    raise ValueError(f'未登錄metadata來源：{path}')

def snapshot_collection(metadata_path,data_root):
    """寫入新版前保留舊metadata原bytes，避免多次重抓遺失版本索引。"""
    source=Path(metadata_path)
    if not source.exists():return None
    raw=source.read_bytes();data=json.loads(raw)
    if not isinstance(data.get('records'),list):raise ValueError('既有metadata格式錯誤，停止覆寫')
    digest=hashlib.sha256(raw).hexdigest()
    target=Path(data_root)/'collections'/f'{digest}.metadata.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():
        if target.read_bytes()!=raw:raise ValueError('歷史metadata封存衝突')
    else:
        with target.open('xb') as stream:stream.write(raw)
    return target
