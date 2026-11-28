"""人工複核追加帳本。原分類、PDF、Sheet與正式Case映射完全不寫入。"""
import base64
import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone
from foi_api.models import ApiError
from foi_crawl_lock import CrawlerLock, LockBusy
from foi_storage.documents import checked
from .integration import load_result
from .result_models import StoredResult
from .sections import VERSION as SV
from .csv_export import CODES, build_row


def sha(raw):return hashlib.sha256(raw).hexdigest()
def encode(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def uid():return str(uuid.uuid4())
def now():return datetime.now(timezone.utc).isoformat()
def reject(status,code,message):raise ApiError(status,code,message)

class ReviewStore:
    def __init__(self,root):
        self.root=Path(root).resolve();self.path=self.root/'api/reviews/reviews.sqlite3'

    @contextmanager
    def connect(self,write=False):
        db=None
        try:
            if not self.path.resolve().is_relative_to(self.root):reject(503,'review_store_unavailable','複核資料庫位置不合法')
            if not self.path.exists() and self.path.parent.exists():
                reject(503,'review_store_unavailable','已建立的複核目錄缺少帳本，不能當成尚未複核')
            if not write and not self.path.exists():yield None;return
            if write:
                existed=self.path.exists()
                self.path.parent.mkdir(parents=True,exist_ok=True)
                db=sqlite3.connect(self.path,timeout=10,isolation_level=None)
                db.execute('BEGIN IMMEDIATE')
                if existed:
                    if db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()!=('1',):raise ValueError('schema')
                else:
                    db.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,value TEXT NOT NULL)')
                    db.execute('CREATE TABLE IF NOT EXISTS baselines (id TEXT PRIMARY KEY,review_id TEXT NOT NULL,payload TEXT NOT NULL)')
                    db.execute('CREATE TABLE IF NOT EXISTS revisions (id TEXT PRIMARY KEY,review_id TEXT NOT NULL,payload TEXT NOT NULL)')
                    db.execute('CREATE TABLE IF NOT EXISTS events (ordinal INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE NOT NULL,review_id TEXT NOT NULL,payload TEXT NOT NULL)')
                    db.execute('CREATE TABLE IF NOT EXISTS requests (actor TEXT NOT NULL,key TEXT NOT NULL,digest TEXT NOT NULL,response TEXT NOT NULL,PRIMARY KEY(actor,key))')
                    for table in ('baselines','revisions','events','requests','meta'):
                        for action in ('UPDATE','DELETE'):
                            db.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable review ledger'); END")
                    db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)',('store_id',uid()))
                    db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)',('schema_version','1'))
                    # 初始化與業務事件分開：無效請求rollback時仍保有可讀空帳本。
                    db.commit()
                    db.execute('BEGIN IMMEDIATE')
            else:
                db=sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=10,isolation_level=None);db.execute('BEGIN')
            if db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()!=('1',):raise ValueError('schema')
            yield db
            if write:db.commit()
        except (sqlite3.Error,OSError,ValueError,KeyError,TypeError):
            if db:db.rollback()
            reject(503,'review_store_unavailable','複核帳本或來源無法驗證，未忽略人工紀錄')
        finally:
            if db:db.close()

    def ledger(self,db):
        if db is None:return {'store_id':None,'head':None,'events':[],'baselines':{},'revisions':{}}
        baselines={r[0]:json.loads(r[1]) for r in db.execute('SELECT id,payload FROM baselines')}
        revisions={r[0]:json.loads(r[1]) for r in db.execute('SELECT id,payload FROM revisions')}
        events=[];previous=None
        for (raw,) in db.execute('SELECT payload FROM events ORDER BY ordinal'):
            event=json.loads(raw);digest=event.pop('event_sha256')
            if event['previous_event_sha256']!=previous or sha(encode(event).encode())!=digest:raise ValueError('event chain')
            event['event_sha256']=digest;previous=digest;events.append(event)
        # 不可變資料也綁進事件hash，破壞revision／baseline不能靜默通過。
        for e in events:
            if e.get('baseline_id'):
                b=baselines[e['baseline_id']]
                if sha(encode(b).encode())!=e['baseline_sha256']:raise ValueError('baseline hash')
            if e.get('revision_id'):
                r=revisions[e['revision_id']]
                if sha(encode(r).encode())!=e['revision_sha256']:raise ValueError('revision hash')
        return {'store_id':db.execute("SELECT value FROM meta WHERE key='store_id'").fetchone()[0],'head':previous,'events':events,'baselines':baselines,'revisions':revisions}

    def read_all(self):
        with self.connect() as db:return self.ledger(db)

    def capture(self,document_id,version,review_id):
        path=self.root/'api/rcode'/version/(document_id+'.json')
        try:
            if not path.resolve().is_relative_to(self.root):raise ValueError()
            raw=path.read_bytes();value=load_result(self.root,document_id,version,raw=raw);StoredResult.model_validate(value)
            if value['status']=='out_of_scope':reject(422,'review_scope_invalid','僅能複核不受理文件的R Code')
            section_path=self.root/'api/sections'/SV/(document_id+'.json');section=None
            if section_path.exists():
                if not section_path.resolve().is_relative_to(self.root):raise ValueError()
                section=section_path.read_bytes();s=json.loads(section)
                if s['document_id']!=document_id or s['pdf_sha256']!=document_id[4:] or s['version']!=SV:raise ValueError()
            return {'baseline_id':uid(),'review_id':review_id,'document_id':document_id,'pdf_sha256':document_id[4:],'classification_version':version,'base_result_sha256':sha(raw),'original_result_bytes':base64.b64encode(raw).decode(),'section_sha256':sha(section) if section else None,'section_version':SV,'section_bytes':base64.b64encode(section).decode() if section else None,'captured_at':now(),'original_machine_status':value['status'],'original_r_codes':value['r_codes'],'original_uncertain_codes':value['uncertain_codes'],'original_review_reasons':value['review_reasons'],'rule_source_ref':None,'machine_decisions':{c:build_row(value)[c] for c in CODES}}
        except FileNotFoundError:reject(404,'review_source_not_found','指定分類版本尚無可複核結果')
        except (OSError,ValueError,KeyError,TypeError):reject(503,'review_source_unavailable','原分類或章節來源暫不可讀')

    def pdf_matches(self,doc):
        path=self.root/'api/documents.sqlite3'
        if not path.exists():reject(503,'review_source_unavailable','原PDF索引不存在')
        try:
            if not path.resolve().is_relative_to(self.root):raise ValueError()
            with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
                rows=db.execute('SELECT relative_path FROM locations WHERE document_id=?',(doc,)).fetchall()
            conflict=False
            for (relative,) in rows:
                p=checked(self.root,relative)
                if not p.exists():continue
                if sha(p.read_bytes())==doc[4:]:return
                conflict=True
            reject(409 if conflict else 503,'review_pdf_conflict' if conflict else 'review_source_unavailable','PDF身分不符或原檔不可讀，不能確認')
        except (sqlite3.Error,OSError,ValueError):reject(503,'review_source_unavailable','原PDF索引或檔案暫不可讀')

    def baseline_status(self,b):
        try:
            current=self.capture(b['document_id'],b['classification_version'],b['review_id'])
            if any(current[k]!=b[k] for k in ('base_result_sha256','section_sha256')):return 'stale'
            self.pdf_matches(b['document_id']);return 'current'
        except ApiError as exc:return 'stale' if exc.status==409 else 'source_unavailable'

    def state(self,ledger,review_id,*,check_source=True):
        events=[e for e in ledger['events'] if e['review_id']==review_id]
        if not events:reject(404,'review_not_found','找不到此複核紀錄')
        first=events[0];latest=None;active=None;withdrawn=False;baseline=ledger['baselines'][first['baseline_id']]
        for e in events:
            if e['action']=='revision_saved':latest=ledger['revisions'][e['revision_id']];baseline=ledger['baselines'][latest['baseline_id']]
            if e['action']=='confirmed':active=e;withdrawn=False
            if e['action']=='withdrawn':active=None;withdrawn=True
        source=self.baseline_status(baseline) if check_source else 'current'
        # 有新草稿時，原本有效確認必須按自己的baseline判斷，不偷換到新來源。
        active_revision=ledger['revisions'][active['revision_id']] if active else None
        active_base=ledger['baselines'][active_revision['baseline_id']] if active else None
        active_status=self.baseline_status(active_base) if active and check_source else source
        unresolved=latest and ('UNCLEAR' in latest['proposed_r_code_decisions'].values() or bool(latest['unresolved_reasons']))
        return {'review_id':review_id,'review_store_id':ledger['store_id'],'document_id':first['document_id'],'classification_version':first['classification_version'],'review_scope':'document_r_code_screening','actor_id':events[-1]['actor_id'],'owner_id':first['actor_id'],'etag':'"'+events[-1]['event_sha256']+'"','aggregate_sequence':len(events),'latest_revision_id':latest['revision_id'] if latest else None,'active_revision_id':active['revision_id'] if active and active_status=='current' else None,'confirmation_revision_id':active['revision_id'] if active else None,'active_confirmation_event_id':active['event_id'] if active else None,'confirmation_status':'active' if active else 'withdrawn' if withdrawn else 'none','work_status':'unresolved' if unresolved else 'draft' if latest else 'not_started','baseline_status':source,'active_baseline_status':active_status,'baseline':baseline,'latest_revision':latest,'active_revision':active_revision if active_status=='current' else None,'confirmation_revision':active_revision,'active_confirmation':active}

    def get(self,review_id):return self.state(self.read_all(),review_id)

    def validate_revision(self,body,b,prior):
        sections=json.loads(base64.b64decode(b['section_bytes'])) if b['section_bytes'] else None
        for anchor in body['evidence']:
            if any(anchor[k]!=v for k,v in {'document_id':b['document_id'],'pdf_sha256':b['pdf_sha256'],'section_version':b['section_version'],'section_sha256':b['section_sha256']}.items()):reject(422,'invalid_review_evidence','引用不是本文件及章節版本')
            found=sections and any(sp.get('page')==anchor['page'] and isinstance(sp.get('start'),int) and isinstance(sp.get('end'),int) and sp['start']<=anchor['start']<anchor['end']<=sp['end'] and sp['text'][anchor['start']-sp['start']:anchor['end']-sp['start']]==anchor['quote'] for s in sections['sections'] if s['kind']=='reasons' for sp in s['spans'])
            if not found:reject(422,'invalid_review_evidence','引用文字、頁碼或座標不在完整判斷理由原文')
            if anchor['context_role']=='conditional_current_basis' and (not anchor['condition_note'].strip() or not anchor['scope_note'].strip()):reject(422,'conditional_scope_required','條件式引用須記錄條件及適用範圍')
        decisions=body['proposed_r_code_decisions']
        for code in CODES:
            if decisions[code]!=prior[code] and not body['change_reasons'].get(code):reject(422,'change_reason_required','每個修改代碼必須有理由')
        if any(decisions[c]=='NO' and prior[c]!='NO' for c in CODES) and not body['full_reasons_reviewed']:reject(422,'review_context_required','改為NO須聲明已檢視完整判斷理由')

    def mutate(self,action,body,actor,key,etag=None,review_id=None):
        actor_id=actor['reviewer_id'];request_hash=sha(encode({'action':action,'review_id':review_id,'body':body}).encode())
        try:
            # 固定鎖順序：同PDF鎖 -> SQLite寫入交易。
            doc=body.get('document_id') if action=='created' else self.get(review_id)['document_id']
            with CrawlerLock(self.root,'rcode-'+doc[4:]+'.lock'):
                with self.connect(True) as db:
                    prior_request=db.execute('SELECT digest,response FROM requests WHERE actor=? AND key=?',(actor_id,key)).fetchone()
                    if prior_request:
                        if prior_request[0]!=request_hash:reject(409,'idempotency_conflict','相同冪等鍵不可使用不同內容')
                        return json.loads(prior_request[1])
                    ledger=self.ledger(db);state=None
                    if action!='created':
                        state=self.state(ledger,review_id,check_source=False)
                        if action!='withdrawn' and state['owner_id']!=actor_id:reject(403,'review_owner_required','只能修訂或確認自己的複核工作')
                        if etag is None:reject(428,'if_match_required','請提供目前複核ETag')
                        if etag!=state['etag']:reject(412,'review_changed','複核已被修改，請重新載入')
                    if action=='created':
                        existing=next((e for e in ledger['events'] if e['action']=='created' and e['document_id']==doc and e['classification_version']==body['classification_version']),None)
                        if existing:raise ApiError(409,'review_exists','此文件及分類版本已建立複核',{'review_id':existing['review_id']})
                        review_id=uid();b=self.capture(doc,body['classification_version'],review_id)
                        if body['base_result_sha256']!=b['base_result_sha256']:reject(409,'review_baseline_changed','檢視的原分類與目前來源不同，請重新載入')
                        db.execute('INSERT INTO baselines VALUES (?,?,?)',(b['baseline_id'],review_id,encode(b)));ledger['baselines'][b['baseline_id']]=b
                        event={'baseline_id':b['baseline_id'],'baseline_sha256':sha(encode(b).encode()),'document_id':doc,'classification_version':body['classification_version'],'initial_note':body['initial_note']}
                    elif action=='revision_saved':
                        b=state['baseline']
                        if body['rebase']:
                            b=self.capture(doc,state['classification_version'],review_id)
                            db.execute('INSERT INTO baselines VALUES (?,?,?)',(b['baseline_id'],review_id,encode(b)));ledger['baselines'][b['baseline_id']]=b
                        elif self.baseline_status(b)=='stale':reject(409,'review_baseline_changed','原始基準已變，請明確rebase並重新核對')
                        if body['base_result_sha256']!=b['base_result_sha256']:reject(409,'review_baseline_changed','請求基準SHA不符，不能綁定未檢視版本')
                        prior=state['latest_revision']['proposed_r_code_decisions'] if state['latest_revision'] else b['machine_decisions']
                        self.validate_revision(body,b,prior)
                        rev={**body,'revision_id':uid(),'review_id':review_id,'baseline_id':b['baseline_id'],'parent_revision_id':state['latest_revision_id'],'revision_number':1+sum(e['action']=='revision_saved' for e in ledger['events'] if e['review_id']==review_id),'final_r_codes':[c for c in CODES if body['proposed_r_code_decisions'][c]=='YES'],'actor_id':actor_id,'created_at':now(),'validation_policy_version':'review-v1','changes':[{'r_code':c,'machine':b['machine_decisions'][c],'previous':prior[c],'proposed':body['proposed_r_code_decisions'][c],'reason':body['change_reasons'].get(c,'')} for c in CODES if prior[c]!=body['proposed_r_code_decisions'][c]]}
                        db.execute('INSERT INTO revisions VALUES (?,?,?)',(rev['revision_id'],review_id,encode(rev)));ledger['revisions'][rev['revision_id']]=rev
                        event={'revision_id':rev['revision_id'],'revision_sha256':sha(encode(rev).encode()),'baseline_id':b['baseline_id'],'baseline_sha256':sha(encode(b).encode())}
                    elif action=='confirmed':
                        rev=state['latest_revision']
                        if not rev or rev['revision_id']!=body['revision_id']:reject(409,'latest_revision_required','只能確認最新工作版本')
                        if any(e['action']=='confirmed' and e['revision_id']==rev['revision_id'] for e in ledger['events']):reject(409,'new_revision_required','此版本已確認過，再次確認須建立新版本')
                        b=ledger['baselines'][rev['baseline_id']];status=self.baseline_status(b)
                        if body['base_result_sha256']!=b['base_result_sha256']:reject(409,'review_baseline_changed','確認基準SHA不符')
                        if not body['full_reasons_reviewed']:reject(422,'review_incomplete','確認時須再次明示已檢視完整判斷理由')
                        if status!='current':reject(409 if status=='stale' else 503,'review_baseline_changed','來源基準不完整或已變更，不能確認')
                        if not b['section_bytes'] or not rev['full_reasons_reviewed'] or rev['unresolved_reasons'] or 'UNCLEAR' in rev['proposed_r_code_decisions'].values() or not rev['final_r_codes'] or not rev['scope_notes'].strip():reject(422,'review_incomplete','完整判斷理由、適用範圍、九碼或疑義尚未確認')
                        self.validate_revision(rev,b,rev['proposed_r_code_decisions'])
                        for code in rev['final_r_codes']:
                            if not any(code in a['r_codes'] and a['context_role'] in ('current_basis','conditional_current_basis') for a in rev['evidence']):reject(422,'current_evidence_required','每個YES須有本案指向性的原文引用')
                        event={'revision_id':rev['revision_id'],'revision_sha256':sha(encode(rev).encode()),'reason':body['reason'],'supersedes_event_id':state['active_confirmation_event_id']}
                    else:
                        active=state['active_confirmation']
                        if not active or active['event_id']!=body['confirmation_event_id']:reject(409,'confirmation_inactive','指定確認已撤銷或不再有效')
                        if active['actor_id']!=actor_id and actor['role']!='review_admin':reject(403,'withdrawal_forbidden','只能撤銷自己的確認，管理者例外')
                        event={'confirmation_event_id':active['event_id'],'reason':body['reason']}
                    event.update(before_ref={'latest_revision_id':state['latest_revision_id'],'active_confirmation_event_id':state['active_confirmation_event_id']} if state else None,after_ref={'revision_id':event.get('revision_id'),'confirmation_event_id':event.get('confirmation_event_id')},event_id=uid(),review_id=review_id,action=action,actor_id=actor_id,occurred_at=now(),aggregate_sequence=(state['aggregate_sequence']+1 if state else 1),previous_event_sha256=ledger['head'],idempotency_key=key,request_content_sha256=request_hash,schema_version=1)
                    event['event_sha256']=sha(encode(event).encode());db.execute('INSERT INTO events(id,review_id,payload) VALUES (?,?,?)',(event['event_id'],review_id,encode(event)))
                    ledger['events'].append(event);ledger['head']=event['event_sha256']
                    result=self.state(ledger,review_id)
                    db.execute('INSERT INTO requests VALUES (?,?,?,?)',(actor_id,key,request_hash,encode(result)))
                    return result
        except LockBusy:reject(409,'review_busy','同PDF正在處理，請稍後重試')
