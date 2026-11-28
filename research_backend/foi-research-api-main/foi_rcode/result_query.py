"""唯讀分類集合：快照、精確SHA來源關聯及六端點共用篩選。"""
import hashlib
import json
import re
import sqlite3
import threading
import time
import uuid
from collections import Counter, OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import MappingProxyType
from urllib.parse import urlparse
from pydantic import ValidationError
from foi_api.models import ApiError
from foi_storage import source_files
from foi_ods_scope import parse_roc_decision_date
from .core import VERSION
from .csv_export import CODES, build_row, header_from_sections, saved_case
from .integration import load_result
from .sections import VERSION as SECTION_VERSION
from .result_models import (StoredResult, ResultListItem, SourceRecord, DataWarning,
                            VERSION_PATTERN, DOC_PATTERN)


def failure(code,message,status=503):return ApiError(status,code,message)


def stamp(path):
    try:
        s=path.stat();return (str(path),s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_ino)
    except FileNotFoundError:return (str(path),'missing')
    except OSError:return (str(path),'unavailable')


def within(path,root):
    if not path.resolve().is_relative_to(root.resolve()):raise ValueError('來源位置越界')
    return path


@dataclass(frozen=True)
class Inventory:
    results: tuple
    metadata: tuple
    sections: tuple
    versions: tuple
    signature: tuple
    metadata_error: bool


@dataclass(frozen=True)
class SnapshotRow:
    item: ResultListItem
    csv_row: object


@dataclass(frozen=True)
class Snapshot:
    identifier: str
    version: str
    created_at: str
    expires_at: str
    deadline: float
    rows: tuple
    totals: dict
    metadata_error: bool
    versions: tuple


def text(value):return value if isinstance(value,str) else None


def source_url(value):
    if not isinstance(value,str):return None
    try:
        parsed=urlparse(value)
        return value if parsed.scheme=='https' and parsed.hostname=='ods.foi.org.tw' and not parsed.username and not parsed.password else None
    except ValueError:return None


class ResultQueryService:
    def __init__(self,root,*,ttl_seconds=900,max_snapshots=8,clock=time.monotonic):
        if ttl_seconds<=0 or max_snapshots<1:raise ValueError('快照保留時間與容量須大於0')
        self.root=Path(root).resolve()
        self.ttl_seconds=ttl_seconds;self.max_snapshots=max_snapshots;self.clock=clock
        self._snapshots=OrderedDict();self._latest={};self._lock=threading.RLock()

    def _capture(self,version):
        base=self.root/'api/rcode'
        versions={VERSION}
        for p in base.glob('*'):
            if p.is_dir() and re.fullmatch(VERSION_PATTERN,p.name) and next(p.glob('doc-*.json'),None):versions.add(p.name)
        if version not in versions:raise failure('classification_version_not_found','尚無此分類版本',404)
        folder=within(base/version,self.root)
        results=tuple(sorted(folder.glob('doc-*.json')))
        for path in results:within(path,self.root)
        sections=tuple(self.root/'api/sections'/SECTION_VERSION/path.name for path in results)
        registry=self.root/'registry/sources.json';error=False
        try:
            metadata=tuple(source_files(self.root)) if (self.root/'metadata').exists() or registry.exists() else ()
        except (OSError,ValueError,TypeError,KeyError):metadata=();error=True
        # Case摘要完成或修訂時需重新建立快照；不沿用舊的空白摘要。
        case_root=self.root/'api/cases'
        case_files=tuple(sorted(case_root.glob('**/*.json')))
        for path in case_files:within(path,self.root)
        from foi_details.source import source_path
        observed=results+metadata+sections+case_files+(registry,self.root/'api/documents.sqlite3',source_path())
        signature=(tuple(stamp(p) for p in observed),tuple(sorted(versions)),error)
        return Inventory(results,metadata,sections,tuple(sorted(versions)),signature,error)

    def _metadata(self,inventory,digest):
        grouped={}
        if inventory.metadata_error:return {},True
        try:
            for path in inventory.metadata:
                raw=path.read_bytes();digest.update(raw)
                payload=json.loads(raw.decode('utf-8-sig'))
                if not isinstance(payload,dict) or not isinstance(payload.get('records'),list):raise ValueError('來源格式錯誤')
                for record in payload['records']:
                    if not isinstance(record,dict):raise ValueError('來源列格式錯誤')
                    download=record.get('pdf_download') or {}
                    if not isinstance(download,dict):raise ValueError('下載資訊格式錯誤')
                    sha=download.get('sha256')
                    if not isinstance(sha,str) or not re.fullmatch(r'[a-f0-9]{64}',sha):continue
                    category=record.get('decision_category') or {};dispute=record.get('dispute_type') or {};source=record.get('source') or {}
                    if not all(isinstance(x,dict) for x in (category,dispute,source)):raise ValueError('來源欄位格式錯誤')
                    raw_day=record.get('decision_date')
                    roc_match=re.fullmatch(r'([0-9]{1,3})[./-][0-9]{1,2}[./-][0-9]{1,2}',raw_day.strip()) if isinstance(raw_day,str) else None
                    day=parse_roc_decision_date(raw_day) if roc_match and int(roc_match[1])>0 else None
                    rid=record.get('record_id')
                    row={'record_id':str(rid) if isinstance(rid,(str,int)) and not isinstance(rid,bool) else None,
                         'official_case_no':text(record.get('case_number')),
                         'decision_date':day.isoformat() if day else None,'decision_date_raw':text(record.get('decision_date')),
                         'dispute_category':text(dispute.get('label')),'source_pdf_url':source_url(source.get('pdf_url')),
                         '_category':category.get('value')}
                    grouped.setdefault(sha,{})[json.dumps(row,sort_keys=True,ensure_ascii=False)]=row
            return {sha:list(rows.values()) for sha,rows in grouped.items()},False
        except (OSError,ValueError,TypeError,KeyError):return {},True

    def _locations(self,digest):
        path=self.root/'api/documents.sqlite3'
        if not path.exists():return set(),False
        try:
            within(path,self.root)
            with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=2) as db:
                rows=db.execute('SELECT document_id,relative_path FROM locations ORDER BY document_id,relative_path').fetchall()
            identifiers=set()
            for doc,relative in rows:
                rel=Path(relative)
                if not re.fullmatch(DOC_PATTERN,doc) or rel.is_absolute() or rel.drive or '..' in rel.parts or not rel.parts or rel.parts[0]!='pdfs':raise ValueError('索引位置不合法')
                within(self.root/rel,self.root/'pdfs');identifiers.add(doc)
            digest.update(json.dumps(rows,ensure_ascii=False).encode('utf8'))
            return identifiers,False
        except (OSError,ValueError,TypeError,sqlite3.Error):return set(),True

    @staticmethod
    def _quality(values,unavailable):
        if unavailable:return None,'unavailable'
        unique=sorted({v for v in values if v})
        if len(unique)==1:return unique[0],'known'
        return None,'conflicting' if len(unique)>1 else 'missing'

    def _make(self,version,inventory):
        digest=hashlib.sha256(repr(inventory.signature).encode('utf8'))
        sources,metadata_error=self._metadata(inventory,digest)
        indexed,index_error=self._locations(digest)
        rows=[];excluded=0
        for path,section in zip(inventory.results,inventory.sections):
            raw_result=path.read_bytes()
            value=load_result(self.root,path.stem,version,raw=raw_result);StoredResult.model_validate(value)
            digest.update(raw_result)
            if value['status']=='out_of_scope':excluded+=1;continue
            header='';warnings=[];data=None
            if section.exists():
                within(section,self.root)
                raw=section.read_bytes();digest.update(raw);data=json.loads(raw.decode('utf-8-sig'))
                if not isinstance(data,dict):raise ValueError('章節結果須為JSON物件')
                if data.get('document_id')!=value['document_id'] or data.get('pdf_sha256')!=value['pdf_sha256']:raise ValueError('章節識別不符')
                header=header_from_sections(data)
            else:warnings.append(DataWarning(code='header_text_unavailable',message='尚無可用的首頁原文快取，未補造原始案號'))
            matched=sources.get(value['pdf_sha256'],[])
            day,date_status=self._quality([r['decision_date'] for r in matched],metadata_error)
            labels=sorted({r['dispute_category'] for r in matched if r['_category']=='100' and r['dispute_category']})
            label,label_status=self._quality(labels,metadata_error)
            csv_row=build_row(value,header_text=header,dispute_category=label or '',sections=data,case_outcome=saved_case(self.root,value))
            if len(labels)>1:csv_row['review_note']+='；來源爭議類型不同，未擅自選值='+', '.join(labels)
            match_status='source_unavailable' if metadata_error else 'matched_by_sha256' if matched else 'unmatched'
            location='unavailable_index' if index_error else 'indexed' if value['document_id'] in indexed else 'missing_index'
            if metadata_error:warnings.append(DataWarning(code='source_metadata_unavailable',message='來源metadata無法完整載入，來源欄位保留未知'))
            elif not matched:warnings.append(DataWarning(code='source_unmatched',message='尚無精確SHA-256來源對照'))
            if date_status=='conflicting':warnings.append(DataWarning(code='decision_date_conflicting',message='相同PDF的官方決定日期存在衝突，未選值'))
            if label_status=='conflicting':warnings.append(DataWarning(code='dispute_category_conflicting',message='相同PDF的爭議類型存在衝突，未選值'))
            if index_error:warnings.append(DataWarning(code='pdf_index_unavailable',message='原檔位置索引暫不可讀，未重建或改寫'))
            elif location=='missing_index':warnings.append(DataWarning(code='pdf_index_missing',message='索引尚無此原檔位置，下載時仍需驗證實際PDF'))
            numbers=list(dict.fromkeys(value['case_numbers']));doc=value['document_id'];prefix='/api/v1/rcode'
            source_records={}
            for r in matched:
                record=SourceRecord.model_validate(r)
                source_records[record.model_dump_json()]=record
            item=ResultListItem(document_id=doc,pdf_sha256=value['pdf_sha256'],classification_version=version,status=value['status'],
                case_numbers=numbers,case_aliases=value['case_aliases'],analysis_case_number=numbers[0] if len(numbers)==1 else None,case_years=sorted({int(n.split('-')[0]) for n in numbers}),
                original_case_no=csv_row['original_case_no'] or None,document_type='inadmissible' if csv_row['document_type']=='不受理決定書' else None,
                r_codes=value['r_codes'],uncertain_codes=value['uncertain_codes'],r_code_decisions={c:csv_row[c] for c in CODES},review_reasons=value['review_reasons'],
                human_review_status=value.get('human_review_status'),effective_case_mapping=value.get('effective_case_mapping'),page_count=value.get('page_count'),
                decision_date=day,decision_date_status=date_status,dispute_category=label,dispute_category_status=label_status,
                source_match_status=match_status,source_records=list(source_records.values()),pdf_location_status=location,
                result_url=f'{prefix}/results/{doc}?version={version}',sections_url=f'{prefix}/sections/{doc}',pdf_info_url=f'{prefix}/documents/{doc}',pdf_url=f'{prefix}/documents/{doc}/pdf',data_warnings=warnings)
            rows.append(SnapshotRow(item,MappingProxyType(csv_row)))
        now=datetime.now(timezone.utc)
        return Snapshot('rs-'+hashlib.sha256(digest.digest()+uuid.uuid4().bytes).hexdigest(),version,now.isoformat(),
            (now+timedelta(seconds=self.ttl_seconds)).isoformat(),self.clock()+self.ttl_seconds,tuple(rows),
            {'stored_results':len(inventory.results),'eligible_results':len(rows),'excluded_out_of_scope':excluded},metadata_error,inventory.versions)

    def snapshot(self,filters):
        with self._lock:
            for key,value in list(self._snapshots.items()):
                if value.deadline<=self.clock():del self._snapshots[key]
            if filters.snapshot_id:
                value=self._snapshots.get(filters.snapshot_id)
                if value is None:raise failure('snapshot_expired','查詢快照已過期或不存在，請重新查詢列表',409)
                if filters.version is not None and filters.version!=value.version:raise failure('snapshot_version_mismatch','快照與指定分類版本不符',409)
                self._snapshots.move_to_end(value.identifier);return value
            version=filters.version or VERSION
            for attempt in range(3):
                try:before=self._capture(version)
                except ApiError:raise
                except (OSError,ValueError,TypeError):raise failure('result_index_unavailable','分類結果集合無法讀取') from None
                key=(version,before.signature)
                cached=self._snapshots.get(self._latest.get(key))
                if cached is not None:
                    self._snapshots.move_to_end(cached.identifier);return cached
                try:value=self._make(version,before)
                except (OSError,ValueError,TypeError,KeyError,ValidationError):
                    try:changed=self._capture(version).signature!=before.signature
                    except (ApiError,OSError,ValueError):changed=True
                    if changed:continue
                    raise failure('result_index_unavailable','保存的結果或章節無法驗證，未跳過或修改資料') from None
                try:after=self._capture(version)
                except (ApiError,OSError,ValueError):continue
                if before.signature!=after.signature:continue
                self._snapshots[value.identifier]=value;self._latest[key]=value.identifier
                while len(self._snapshots)>self.max_snapshots:self._snapshots.popitem(last=False)
                # 不保留已過期或淘汰的指紋，避免索引持續增長。
                self._latest={k:v for k,v in self._latest.items() if v in self._snapshots}
                return value
            raise failure('snapshot_build_busy','資料持續更新，暫時無法建立一致快照，請稍後重試')

    def select(self,filters,*,review=False,source_required=False):
        if review and filters.status not in (None,'needs_review'):raise failure('invalid_request','待確認端點只能使用needs_review',422)
        snapshot=self.snapshot(filters)
        if snapshot.metadata_error and (source_required or filters.date_from or filters.date_to or filters.dispute_category):
            raise failure('source_metadata_unavailable','來源metadata無法完整載入，無法可靠篩選或下載來源欄位')
        applied=filters.model_dump(mode='json',exclude={'snapshot_id','page','page_size'})
        applied['version']=snapshot.version
        applied['r_code']=sorted(applied['r_code']);applied['uncertain_code']=sorted(applied['uncertain_code'])
        if review:applied['status']='needs_review'
        def codes_match(wanted,actual):return not wanted or (set(wanted)<=set(actual) if filters.code_match=='all' else bool(set(wanted)&set(actual)))
        def matches(row):
            i=row.item
            if filters.document_id and filters.document_id!=i.document_id:return False
            if filters.case_number and filters.case_number not in i.case_numbers:return False
            if filters.case_year and filters.case_year not in i.case_years:return False
            if applied['status'] and applied['status']!=i.status:return False
            if filters.date_from or filters.date_to:
                if i.decision_date_status!='known':return False
                if filters.date_from and i.decision_date<filters.date_from.isoformat():return False
                if filters.date_to and i.decision_date>filters.date_to.isoformat():return False
            if filters.dispute_category and (i.dispute_category_status!='known' or filters.dispute_category!=i.dispute_category):return False
            if filters.review_reason and filters.review_reason not in i.review_reasons:return False
            return codes_match(filters.r_code,i.r_codes) and codes_match(filters.uncertain_code,i.uncertain_codes)
        rows=sorted((r for r in snapshot.rows if matches(r)),key=lambda r:r.item.document_id)
        if filters.sort_by=='document_id':
            if filters.sort_order=='desc':rows.reverse()
        else:
            known=[r for r in rows if r.item.decision_date_status=='known'];unknown=[r for r in rows if r.item.decision_date_status!='known']
            known.sort(key=lambda r:r.item.decision_date,reverse=filters.sort_order=='desc');rows=known+unknown
        return snapshot,rows,applied


def envelope(snapshot,rows,applied):
    warnings={}
    for row in rows:
        for warning in row.item.data_warnings:
            if warning.code not in warnings:warnings[warning.code]=warning.model_copy(update={'affected_count':0})
            warnings[warning.code].affected_count+=1
    if snapshot.metadata_error and not rows:warnings['source_metadata_unavailable']=DataWarning(code='source_metadata_unavailable',message='來源metadata無法完整載入',affected_count=0)
    return {'snapshot_id':snapshot.identifier,'classification_version':snapshot.version,'snapshot_created_at':snapshot.created_at,
            'snapshot_expires_at':snapshot.expires_at,'count_unit':'pdf_version','applied_filters':applied,
            'warnings':[warnings[k] for k in sorted(warnings)],'dataset_totals':snapshot.totals}


def counted(values):return [{'value':v,'count':n} for v,n in sorted(Counter(values).items())]


def summary(snapshot,rows,applied):
    items=[r.item for r in rows]
    return {**envelope(snapshot,rows,applied),'total_documents':len(items),
        'classified':sum(i.status=='classified' for i in items),'needs_review':sum(i.status=='needs_review' for i in items),
        'single_code_documents':sum(len(i.r_codes)==1 for i in items),'multi_code_documents':sum(len(i.r_codes)>1 for i in items),
        'no_confirmed_code_documents':sum(not i.r_codes for i in items),'explicit_uncertain_documents':sum(bool(i.uncertain_codes) for i in items),
        'by_r_code':[{'r_code':c,'confirmed_documents':sum(c in i.r_codes for i in items),'explicit_uncertain_documents':sum(c in i.uncertain_codes for i in items)} for c in CODES],
        'by_case_year':counted(y for i in items for y in i.case_years),'by_review_reason':counted(reason for i in items for reason in set(i.review_reasons)),
        'quality_counts':{**{'decision_date_'+q:sum(i.decision_date_status==q for i in items) for q in ('missing','conflicting','unavailable')},
                          'source_unmatched':sum(i.source_match_status=='unmatched' for i in items),
                          'dispute_category_conflicting':sum(i.dispute_category_status=='conflicting' for i in items),
                          'pdf_missing_index':sum(i.pdf_location_status=='missing_index' for i in items),
                          'pdf_unavailable_index':sum(i.pdf_location_status=='unavailable_index' for i in items)}}


def options(snapshot,rows,applied):
    stats=summary(snapshot,rows,applied)
    return {**envelope(snapshot,rows,applied),'total_documents':len(rows),'available_versions':list(snapshot.versions),
        'case_years':stats['by_case_year'],'dispute_categories':counted(r.item.dispute_category for r in rows if r.item.dispute_category is not None),
        'statuses':[{'value':status,'count':sum(r.item.status==status for r in rows)} for status in ('classified','needs_review')],
        'r_codes':stats['by_r_code'],'review_reasons':stats['by_review_reason']}
