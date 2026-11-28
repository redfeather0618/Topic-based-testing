"""受控本機草稿登錄：先驗證整包，再原子保存；不啟動模型或工作者。"""
import argparse,json,re,time,uuid
from pathlib import Path
from pypdf import PdfReader
import io
from foi_api.models import ApiError
from foi_storage.documents import checked
from foi_rcode.review_store import sha,encode,now
from .registry import pdf_bytes,fail,within
from .models import Outcome
from .store import DetailStore

def import_bundle(root,bundle,*,apply=False):
    root=Path(root).resolve();bundle=Path(bundle).resolve();prepared=[]
    try:
        manifest=json.loads((bundle/'manifest.json').read_text(encoding='utf8'))
        seal=json.loads((bundle/'predictions-sealed.json').read_text(encoding='utf8'))
        if seal.get('all_model_runs_finished') is not True:raise ValueError('未封存')
        sealed={r['trial_id']:r['prediction_sha256'] for r in seal['records']}
        trials=manifest['trial_inputs']
        if not trials or len({t['trial_id'] for t in trials})!=len(trials):raise ValueError('重複試次')
        for t in trials:
            tid=t['trial_id']
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',tid):raise ValueError('試次名稱')
            inpraw=within(bundle,f'inputs/{tid}.json').read_bytes();predraw=within(bundle,f'predictions/{tid}.json').read_bytes()
            if sha(inpraw)!=t['sha256'] or sha(predraw)!=sealed[tid]:raise ValueError('包雜湊')
            inp=json.loads(inpraw);pred=json.loads(predraw)
            if pred.get('trial_id')!=tid or pred.get('input_sha256')!=sha(inpraw):raise ValueError('預測綁定不同輸入')
            result=inp['classification'];sections=inp['sections'];item=pred['item'];doc=result['document_id'];version=result['version']
            from foi_rcode.result_models import StoredResult
            StoredResult.model_validate(result)
            if t['r_code']!=item['r_code'] or inp['r_code']!=item['r_code'] or item['r_code'] not in result['r_codes']:raise ValueError('代碼身分')
            if item['result_source']!='automatic_draft' or item['case_id'] is not None or item['formal_case_mapping'] is not False or item['human_review_status']!='not_performed':raise ValueError('不接受人工批准或Case映射')
            rp=within(root,f'api/rcode/{version}/{doc}.json');sp=within(root,f'api/sections/sections-v2/{doc}.json');rraw=rp.read_bytes();sraw=sp.read_bytes()
            if json.loads(rraw)!=result or json.loads(sraw)!=sections:raise ValueError('來源版本不符')
            if sections['document_id']!=doc or sections['pdf_sha256']!=doc[4:]:raise ValueError('章節身分')
            rawpdf=pdf_bytes(root,doc);pages={i+1:p.extract_text() or '' for i,p in enumerate(PdfReader(io.BytesIO(rawpdf)).pages)}
            for sec in sections['sections']:
                for anchor in sec['spans']:
                    if pages[anchor['page']][anchor['start']:anchor['end']]!=anchor['text']:raise ValueError('章節原文')
            for e in item['evidence']:
                if pages[e['page']][e['start']:e['end']]!=e['quote']:raise ValueError('引文')
            if pred['workflow_version']!=manifest['workflow_version']:raise ValueError('流程版本')
            source={'origin':'verified_artifact_import','classification_version':version,'classification_sha256':sha(rraw),'section_sha256':sha(sraw),'rule_source_version':manifest['rule_source_fingerprint'],'workflow_version':pred['workflow_version'],'model_fingerprint':manifest.get('model_digest'),'artifact_sha256':sha(predraw),'input_sha256':sha(inpraw),'rule_definition':inp['rules'],'imported_at':now()}
            outcome={'workflow_version':pred['workflow_version'],'document_id':doc,'pdf_sha256':doc[4:],'classification_version':version,'rule_source_version':manifest['rule_source_fingerprint'],'rule_source_conflicts':{},'status':'needs_review','formal_case_mapping':False,'human_review_status':'not_performed','items':[item],'source':source}
            Outcome.model_validate(outcome)
            fingerprint=sha(encode(['verified_artifact_import',doc,sha(predraw),sha(inpraw)]).encode())
            prepared.append((fingerprint,doc,source,outcome))
    except ApiError:raise
    except (OSError,ValueError,TypeError,KeyError,IndexError):fail(422,'detail_import_invalid','資料包、PDF或原文來源驗證失敗；未登錄任何工作')
    # 同一來源版本的一份PDF一次登錄所有碼，避免單碼工作互相遮蔽。
    trial_count=len(prepared);groups={}
    for _,doc,source,outcome in prepared:
        key=(doc,source['classification_sha256'],source['section_sha256'],source['workflow_version'],source['rule_source_version'])
        groups.setdefault(key,[]).append((source,outcome))
    prepared=[]
    for key,members in groups.items():
        source=dict(members[0][0]);outcome=dict(members[0][1]);items=[o['items'][0] for _,o in members]
        if len({i['r_code'] for i in items})!=len(items):fail(422,'detail_import_invalid','同PDF同來源同碼有多份草稿，須先確認版本；未登錄')
        source['artifact_refs']=sorted([{'r_code':o['items'][0]['r_code'],'artifact_sha256':s['artifact_sha256'],'input_sha256':s['input_sha256']} for s,o in members],key=lambda x:x['r_code'])
        source['rule_definitions']={o['items'][0]['r_code']:s['rule_definition'] for s,o in members}
        for field in ('artifact_sha256','input_sha256','rule_definition'):source.pop(field,None)
        outcome.update(items=sorted(items,key=lambda i:i['r_code']),source=source)
        Outcome.model_validate(outcome)
        fingerprint=sha(encode(['verified_artifact_import',*key,source['artifact_refs']]).encode())
        prepared.append((fingerprint,key[0],source,outcome))
    jobs=[]
    if apply:
        with DetailStore(root).db(True) as db:
            for fingerprint,doc,source,outcome in prepared:
                found=db.execute('SELECT id FROM jobs WHERE fingerprint=?',(fingerprint,)).fetchone()
                jid=found[0] if found else str(uuid.uuid4())
                if not found:
                    stamp=time.time();raw=encode(outcome)
                    db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)',(jid,fingerprint,doc,encode(source),'needs_review',stamp,None,stamp,None))
                    db.execute('INSERT INTO outputs VALUES (?,?,?)',(jid,raw,sha(raw.encode())))
                jobs.append(jid)
    return {'validated':trial_count,'document_jobs':len(prepared),'applied':apply,'job_ids':jobs,'model_calls':0,'human_confirmations':0}

def main():
    p=argparse.ArgumentParser(description='驗證及登錄既有草稿，預設唯讀檢查')
    p.add_argument('--data-root',required=True);p.add_argument('--bundle',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
    print(json.dumps(import_bundle(a.data_root,a.bundle,apply=a.apply),ensure_ascii=False))
if __name__=='__main__':main()
