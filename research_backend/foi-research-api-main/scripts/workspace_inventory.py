"""唯讀產生工作區hash清單；可選擇備份程式，不移動或刪除來源。"""
import argparse,hashlib,json,os,shutil
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',required=True,type=Path)
    p.add_argument('--manifest',required=True,type=Path);p.add_argument('--backup-code-to',type=Path)
    args=p.parse_args();root=args.root.resolve();manifest=args.manifest.resolve()
    if manifest.exists():raise FileExistsError(manifest)
    backup=args.backup_code_to.resolve() if args.backup_code_to else None
    if backup and backup.exists():raise FileExistsError(backup)
    records=[]
    for folder,dirs,names in os.walk(root):
        dirs[:]=[d for d in dirs if d not in ('.git','node_modules','__pycache__','.pytest_cache','.uv-cache','backups') and not d.startswith('.venv') and (not backup or not (Path(folder)/d).resolve().is_relative_to(backup))]
        for name in names:
            source=Path(folder)/name
            if source.resolve()==manifest:continue
            rel=source.relative_to(root);raw=source.read_bytes();digest=hashlib.sha256(raw).hexdigest()
            protected=any(x in rel.parts for x in ('data','output'))
            item={'path':str(source),'size':len(raw),'sha256':digest,'role':'protected_data' if protected else 'code_or_configuration'}
            if backup and not protected:
                target=backup/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
                if hashlib.sha256(target.read_bytes()).hexdigest()!=digest:raise ValueError('備份hash不符')
                item['backup']=str(target)
            records.append(item)
    manifest.parent.mkdir(parents=True,exist_ok=True)
    with manifest.open('x',encoding='utf8') as stream:json.dump({'root':str(root),'files':records},stream,ensure_ascii=False,indent=2)
    print(f'完成{len(records)}檔案清單；來源未搬移或刪除')

if __name__=='__main__':main()
