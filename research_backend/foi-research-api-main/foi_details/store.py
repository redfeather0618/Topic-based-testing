"""獨立工作佇列及不可變輸出，不覆寫來源分類或人工快照。"""
import hashlib,json,sqlite3,time,uuid
from contextlib import contextmanager
from pathlib import Path
from foi_api.models import ApiError
from foi_rcode.integration import load_result
from foi_rcode.sections import VERSION as SV
from .pipeline import VERSION,CODES

class DetailStore:
    def __init__(self,root):self.root=Path(root).resolve();self.path=self.root/'api/details/jobs.sqlite3'
    @contextmanager
    def db(self,write=False):
        if not write and not self.path.exists():yield None;return
        if not self.path.resolve().is_relative_to(self.root):raise ApiError(503,'details_store_unavailable','細表工作庫位置不合法')
        db=None
        try:
            if write:
                self.path.parent.mkdir(parents=True,exist_ok=True);db=sqlite3.connect(self.path,timeout=10,isolation_level=None);db.execute('BEGIN IMMEDIATE')
                db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY,fingerprint TEXT UNIQUE NOT NULL,document_id TEXT NOT NULL,payload TEXT NOT NULL,status TEXT NOT NULL,created REAL NOT NULL,started REAL,finished REAL,error TEXT)')
                db.execute('CREATE TABLE IF NOT EXISTS outputs (job_id TEXT PRIMARY KEY,payload TEXT NOT NULL,sha256 TEXT NOT NULL)')
                for action in ('UPDATE','DELETE'):db.execute(f"CREATE TRIGGER IF NOT EXISTS immutable_output_{action} BEFORE {action} ON outputs BEGIN SELECT RAISE(ABORT,'immutable detail output'); END")
            else:db=sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=10,isolation_level=None);db.execute('BEGIN')
            yield db
            if write:db.commit()
        except (sqlite3.Error,OSError,ValueError):
            if db:db.rollback()
            raise ApiError(503,'details_store_unavailable','細表工作或結果無法驗證') from None
        finally:
            if db:db.close()

    def enqueue(self,result,*,source_fingerprint='unavailable',model_fingerprint='default',retry_of=None):
        for key in ('r_codes','uncertain_codes','case_numbers'):
            if not isinstance(result.get(key),list) or any(not isinstance(v,str) for v in result[key]):raise ApiError(422,'classification_invalid','原分類欄位型別不符')
        if result.get('status')=='out_of_scope' or not ((set(result.get('r_codes',[]))|set(result.get('uncertain_codes',[])))&set(CODES)):return None
        doc=result['document_id'];version=result['version']
        # 先以既有loader驗證ID，才讀取路徑；不接受外部指定來源位置。
        load_result(self.root,doc,version)
        rp=self.root/'api/rcode'/version/(doc+'.json');sp=self.root/'api/sections'/SV/(doc+'.json')
        if not rp.resolve().is_relative_to(self.root) or not sp.resolve().is_relative_to(self.root):raise ApiError(503,'details_source_unavailable','來源位置不可驗證')
        raw=rp.read_bytes();load_result(self.root,doc,version,raw=raw)
        section=sp.read_bytes() if sp.exists() else None
        payload={'document_id':doc,'classification_version':version,'classification_sha256':hashlib.sha256(raw).hexdigest(),'section_sha256':hashlib.sha256(section).hexdigest() if section else None,'rule_source_version':source_fingerprint,'model_fingerprint':model_fingerprint,'workflow_version':VERSION}
        if retry_of:
            parent=self.get(retry_of)
            if parent['document_id']!=doc or parent['source']['classification_version']!=version or parent['status'] in ('queued','running'):raise ApiError(409,'detail_retry_conflict','只能為同文件已結束工作建立重試版本')
            payload['retry_of']=retry_of
        digest=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
        with self.db(True) as db:
            found=db.execute('SELECT id FROM jobs WHERE fingerprint=?',(digest,)).fetchone()
            jid=found[0] if found else str(uuid.uuid4())
            if not found:db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)',(jid,digest,doc,json.dumps(payload), 'queued',time.time(),None,None,None))
        return self.get(jid)

    def _view(self,row,output=None):
        return {'job_id':row[0],'document_id':row[2],'status':row[4],'created_at':row[5],'started_at':row[6],'finished_at':row[7],'error':row[8],'source':json.loads(row[3]),'result':output}
    def get(self,jid):
        with self.db() as db:
            row=db.execute('SELECT id,fingerprint,document_id,payload,status,created,started,finished,error FROM jobs WHERE id=?',(jid,)).fetchone() if db else None
            if row is None:raise ApiError(404,'detail_job_not_found','尚無此細表工作')
            saved=db.execute('SELECT payload,sha256 FROM outputs WHERE job_id=?',(jid,)).fetchone()
            out=None
            if saved:
                if hashlib.sha256(saved[0].encode()).hexdigest()!=saved[1]:raise ValueError('細表結果雜湊不符')
                out=json.loads(saved[0])
            return self._view(row,out)
    def latest(self,doc,version=None):
        # 由路由驗證doc格式；不從案號取代PDF版本。
        with self.db() as db:
            rows=db.execute('SELECT id,payload FROM jobs WHERE document_id=? ORDER BY created DESC,id DESC',(doc,)).fetchall() if db else []
        target=next((j for j,p in rows if version is None or json.loads(p)['classification_version']==version),None)
        if not target:raise ApiError(404,'detail_job_not_found','此文件尚未排入細表流程')
        return self.get(target)
    def claim(self):
        with self.db() as db:
            if db is None:return None
        with self.db(True) as db:
            # 2小時lease涵蓋五碼、每碼最多2次模型逾時；程序中斷後可恢復。
            db.execute("UPDATE jobs SET status='queued',started=NULL WHERE status='running' AND started<?",(time.time()-7200,))
            row=db.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY created LIMIT 1").fetchone()
            if not row:return None
            db.execute("UPDATE jobs SET status='running',started=? WHERE id=?",(time.time(),row[0]))
        return self.get(row[0])
    def finish(self,jid,result=None,error=None,*,expected_started=None):
        raw=json.dumps(result,ensure_ascii=False,sort_keys=True) if result is not None else None
        with self.db(True) as db:
            current=db.execute('SELECT status,started FROM jobs WHERE id=?',(jid,)).fetchone()
            if current is None:raise ApiError(404,'detail_job_not_found','尚無此細表工作')
            if current[0]!='running' or (expected_started is not None and current[1]!=expected_started):raise ApiError(409,'detail_worker_lease_changed','工作已被其他工作者接管或結束')
            if raw is not None:db.execute('INSERT INTO outputs VALUES (?,?,?)',(jid,raw,hashlib.sha256(raw.encode()).hexdigest()))
            db.execute('UPDATE jobs SET status=?,finished=?,error=? WHERE id=?',('failed' if error else result['status'],time.time(),error,jid))
        return self.get(jid)
