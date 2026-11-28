"""可回復的原檔複製：原metadata不動，驗證後追加獨立路徑索引。"""
import hashlib
import json
import os
import re
import uuid
from contextlib import ExitStack
from pathlib import Path

from foi_crawl_lock import CrawlerLock
from foi_storage import source_files, source_entries, path_base_for, resolve_source_path


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2).encode('utf8')


def checked_path(value, parent):
    path=Path(value).resolve(); parent=Path(parent).resolve()
    if not path.is_relative_to(parent) or path==parent:
        raise ValueError(f'路徑超出允許範圍：{path}')
    return path


def plan_migration(data_root, source_manifest):
    """僅規劃單一已登錄collection；缺hash或衝突時整批停止，不補值。"""
    root=Path(data_root).resolve();source=Path(source_manifest).resolve()
    if source not in source_files(root):raise ValueError('未登錄的來源metadata')
    owner=next((Path(e['root']) for e in source_entries(root) if source.parent==Path(e['root'])/'metadata'),None)
    if owner is None or owner==root:raise ValueError('只接受尚未整合的獨立metadata來源')
    raw=source.read_bytes();data=json.loads(raw);files=[];destinations=set()
    if not isinstance(data.get('records'),list) or not data['records']:raise ValueError('來源沒有records')
    for row in data['records']:
        versions=[(row.get('local_files',{}).get('pdf_path'),row.get('pdf_download',{}).get('sha256'))]
        versions.extend((v['path'],v['sha256']) for v in row.get('file_versions',[]))
        record=row.get('record_id')
        if not isinstance(record,str) or not re.fullmatch(r'[0-9]+',record):raise ValueError('record_id格式不足以安全建立目的檔名')
        for loc,sha in versions:
            if not loc or not isinstance(sha,str) or not re.fullmatch('[a-f0-9]{64}',sha):raise ValueError('缺少原始PDF路徑或歷史SHA-256；保留UNKNOWN')
            path=checked_path(resolve_source_path(loc,path_base_for(source,root)),owner/'pdfs')
            if not path.is_file() or digest(path.read_bytes())!=sha:raise ValueError('來源PDF遺失或hash衝突')
            relative=path.relative_to((owner/'pdfs').resolve())
            # 使用來源收錄目錄，不從案號推導年度；完整hash避免跨版本覆寫。
            destination=checked_path(root/'pdfs'/relative.parent/f'{path.stem}--{record}--{sha}.pdf',root/'pdfs')
            if destination in destinations:raise ValueError('同一批次目的檔重複，請先審查來源')
            destinations.add(destination)
            files.append({'source':str(path),'destination':str(destination),'record_id':record,
                          'case_number':row.get('case_number'),'sha256':sha,'size':path.stat().st_size,
                          'reference':str(source),'action':'copy','rollback_path':str(path)})
    return {'schema_version':1,'data_root':str(root),'source_root':str(owner),'source_manifest':str(source),
            'manifest_sha256':digest(raw),'snapshot':str(root/'collections/migration-snapshots'/f'{digest(raw)}.json'),
            'files':files,'policy':'複製不覆寫；原件保留；不變更標註、正式映射或缺失值'}


def validate_plan(plan):
    try:
        rebuilt=plan_migration(plan['data_root'],plan['source_manifest'])
        if rebuilt!=plan:raise ValueError('計畫與目前來源不一致；禁止使用修改或過期的計畫')
    except (KeyError,TypeError,StopIteration) as exc:
        raise ValueError('複製計畫格式不合法') from exc


def _matches(path,sha,size=None):
    return path.is_file() and (size is None or path.stat().st_size==size) and digest(path.read_bytes())==sha


def preflight(plan):
    validate_plan(plan)
    checks=[]
    for item in plan['files']:
        target=Path(item['destination'])
        if target.exists() and not _matches(target,item['sha256'],item['size']):
            raise ValueError(f'目的檔衝突，不覆寫：{target}')
        checks.append({'destination':str(target),'collision':'identical_existing' if target.exists() else 'absent'})
    snap=Path(plan['snapshot'])
    if snap.exists() and not _matches(snap,plan['manifest_sha256']):raise ValueError('metadata快照衝突')
    return checks


def _copy_once(source,target,sha):
    target.parent.mkdir(parents=True,exist_ok=True)
    raw=source.read_bytes()
    if digest(raw)!=sha:raise ValueError('複製前來源已變更')
    try:
        with target.open('xb') as stream:stream.write(raw)
    except FileExistsError:
        if not _matches(target,sha):raise ValueError('目的檔衝突，原件不覆寫') from None
    if not _matches(target,sha):raise ValueError('複製後hash不一致；保留檔案供排查，不啟用索引')


def verify_migration(plan):
    validate_plan(plan)
    for item in plan['files']:
        if not _matches(Path(item['destination']),item['sha256'],item['size']):raise ValueError('目的PDF缺失或hash衝突')
    if not _matches(Path(plan['snapshot']),plan['manifest_sha256']):raise ValueError('metadata快照缺失或hash衝突')
    return {'verified':len(plan['files']),'originals_preserved':True,'metadata_preserved':True}


def apply_migration(plan,execute=False):
    """預設唯讀；全部複製驗證成功後才追加不可覆寫的啟用紀錄。"""
    checks=preflight(plan)
    if not execute:return {'mode':'dry_run','files':checks,'count':len(checks)}
    with ExitStack() as stack:
        for root in sorted({plan['data_root'],plan['source_root']}):stack.enter_context(CrawlerLock(Path(root)))
        preflight(plan)
        for item in plan['files']:_copy_once(Path(item['source']),Path(item['destination']),item['sha256'])
        _copy_once(Path(plan['source_manifest']),Path(plan['snapshot']),plan['manifest_sha256'])
        result=verify_migration(plan)
        # 舊的路徑紀錄不可彼此矛盾；啟用檔內容自身以hash命名。
        LocationIndex(Path(plan['data_root'])).check_addition(plan)
        raw=encoded(plan); target=Path(plan['data_root'])/'registry/pdf-locations'/f'{digest(raw)}.json'
        target.parent.mkdir(parents=True,exist_ok=True)
        # 讀者不掃描staging。保留中斷檔供排查；完整flush後同磁碟硬連結
        # 原子發布，os.link的目的已存在時失敗，不可覆寫舊啟用版本。
        staging=Path(plan['data_root'])/'registry/pdf-location-staging'/f'{uuid.uuid4().hex}.json'
        staging.parent.mkdir(parents=True,exist_ok=True)
        with staging.open('xb') as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        if staging.read_bytes()!=raw:raise ValueError('啟用暫存內容不完整')
        try:
            os.link(staging,target)
        except FileExistsError:
            if target.read_bytes()!=raw:raise ValueError('已存在不同內容的啟用紀錄') from None
        return {'mode':'executed',**result,'activation':str(target),'files':checks}


class LocationIndex:
    """只覆寫精確metadata版本／record／原路徑／PDF hash；不猜同案版本。"""
    def __init__(self,data_root):
        self.root=Path(data_root).resolve();self.entries={};self.manifest_hashes={}
        for path in sorted((self.root/'registry/pdf-locations').glob('*.json')):
            try:
                raw=path.read_bytes();plan=json.loads(raw)
                if path.stem!=digest(raw) or plan['schema_version']!=1 or Path(plan['data_root'])!=self.root:raise ValueError('路徑索引hash或資料根不符')
                if not _matches(checked_path(plan['snapshot'],self.root/'collections/migration-snapshots'),plan['manifest_sha256']):raise ValueError('來源快照無法驗證')
                self.check_addition(plan)
                for item in plan['files']:
                    target=checked_path(item['destination'],self.root/'pdfs')
                    self.entries[self.key(plan,item)]=target
            except (KeyError,TypeError,json.JSONDecodeError) as exc:raise ValueError('路徑索引格式錯誤') from exc

    @staticmethod
    def key(plan,item):
        return (str(Path(plan['source_manifest']).resolve()),plan['manifest_sha256'],item['record_id'],str(Path(item['source']).resolve()),item['sha256'])

    def check_addition(self,plan):
        for item in plan['files']:
            previous=self.entries.get(self.key(plan,item))
            if previous is not None and previous!=Path(item['destination']):raise ValueError('衍生路徑索引互相衝突')

    def resolve(self,source_manifest,record,original):
        source=Path(source_manifest).resolve();original=Path(original).resolve()
        if source not in self.manifest_hashes:self.manifest_hashes[source]=digest(source.read_bytes())
        key=(str(source),self.manifest_hashes[source],record.get('record_id'),str(original),(record.get('pdf_download') or {}).get('sha256'))
        target=self.entries.get(key)
        if target is None:return original
        if not _matches(target,key[-1]):raise ValueError(f'統一目錄PDF無法通過hash驗證：{target}')
        return target
