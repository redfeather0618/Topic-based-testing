"""封存候選回放與回歸：唯讀來源、不重新生成、不產生人工批准。"""
import argparse,hashlib,io,json,re
from pathlib import Path
from .contract import NEW_CODES
from .pipeline import validate_proposal,snippets
from .procedures import chunks_for


def digest(raw):return hashlib.sha256(raw).hexdigest()

def replay_candidate(code,attempts):
    """只以原始回答重建；歷史patch也要逐次重算，不能信任保存投影。"""
    if attempts and attempts[0].get('status')=='task_baseline':
        from .tasks import replay_tasks
        return replay_tasks(code,attempts)
    previous=None
    for attempt in attempts:
        if 'raw_content' not in attempt:continue
        candidate=json.loads(attempt['raw_content'])
        if 'assembled_candidate' in attempt:
            if code in NEW_CODES or previous is None:raise ValueError('本契約不可用組裝值取代模型原回答')
            repair=json.loads(attempt['request']['messages'][-1]['content'])['repair']
            if code in ('R04','R05'):
                from .dates import assemble_patch
                rebuilt,_=assemble_patch(previous,candidate,repair)
            else:
                from .guards import assemble_text_patch
                rebuilt,_=assemble_text_patch(previous,candidate,repair)
            if rebuilt!=attempt['assembled_candidate']:raise ValueError('歷史patch無法從原回答重建')
            candidate=rebuilt
        previous=candidate
    if previous is None:raise ValueError('沒有可重建的原始模型回答')
    return previous

def audit_bundle(bundle,data_root=None):
    bundle=Path(bundle).resolve()
    def read(relative):
        p=(bundle/relative).resolve()
        if not p.is_relative_to(bundle):raise ValueError('資料包路徑越界')
        return p.read_bytes()
    try:
        manifest=json.loads(read('manifest.json'));seal=json.loads(read('predictions-sealed.json'))
        if seal.get('all_model_runs_finished') is not True:raise ValueError('模型尚未封存')
        trials=manifest['trial_inputs'];ids=[t['trial_id'] for t in trials]
        sealed={r['trial_id']:r['prediction_sha256'] for r in seal['records']}
        if len(ids)!=len(set(ids)) or len(sealed)!=len(seal['records']) or set(ids)!=set(sealed):raise ValueError('重複或不完整試次')
        records=[]
        for t in trials:
            tid=t['trial_id']
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',tid):raise ValueError('試次路徑不合法')
            raw=read('inputs/'+tid+'.json');predraw=read('predictions/'+tid+'.json')
            if digest(raw)!=t['sha256'] or digest(predraw)!=sealed[tid]:raise ValueError('封存雜湊不符')
            inp=json.loads(raw);pred=json.loads(predraw);item=pred['item'];code=inp['r_code'];classification=inp['classification'];sections=inp['sections']
            if pred['trial_id']!=tid or pred['input_sha256']!=digest(raw) or item['r_code']!=code or t['r_code']!=code:raise ValueError('試次綁定不符')
            doc=classification['document_id']
            if sections['document_id']!=doc or classification['pdf_sha256']!=sections['pdf_sha256'] or doc!='doc-'+sections['pdf_sha256']:raise ValueError('文件身分不符')
            if item['result_source']!='automatic_draft' or item['human_review_status']!='not_performed' or item['formal_case_mapping'] is not False or item['case_id'] is not None:raise ValueError('不可將人工批准混入模型評估')
            if not item['attempts']:raise ValueError('沒有模型原始回答')
            attempt=item['attempts'][-1]
            # 舊日期等契約可能有正式patch組裝，保存其原始組裝結果，不以item欄位冒充候選。
            proposal=replay_candidate(code,item['attempts'])
            chunks=chunks_for(sections) if code in NEW_CODES else snippets(sections,include_header=code in ('R03','R04','R05'))
            fields,evidence,flags=validate_proposal(code,proposal,chunks)
            if not flags and (fields!=item['fields'] or evidence!=item['evidence']):raise ValueError('回放與保存欄位不同，需檢查來源或契約版本')
            if data_root is not None:
                from .registry import pdf_bytes
                from pypdf import PdfReader
                pdf=pdf_bytes(data_root,doc)
                if digest(pdf)!=doc[4:]:raise ValueError('PDF雜湊不符')
                pages={n+1:p.extract_text() or '' for n,p in enumerate(PdfReader(io.BytesIO(pdf)).pages)}
                for section in sections.get('sections',[]):
                    for span in section.get('spans',[]):
                        if pages[span['page']][span['start']:span['end']]!=span['text']:raise ValueError('章節來源不符')
                for anchor in evidence:
                    if pages[anchor['page']][anchor['start']:anchor['end']]!=anchor['quote']:raise ValueError('原文錨點不符')
            records.append({'trial_id':tid,'document_id':doc,'r_code':code,'validation_errors':flags,'passed':not flags,'prediction_sha256':digest(predraw),'model_attempts_preserved':len(item['attempts'])})
    except (OSError,KeyError,TypeError,IndexError,json.JSONDecodeError) as e:raise ValueError('資料包不完整或格式錯誤') from e
    return {'bundle':str(bundle),'cases':len(records),'passed':sum(r['passed'] for r in records),'blocked':sum(not r['passed'] for r in records),'source_pdf_verified':data_root is not None,'model_calls':0,'human_approvals':0,'formal_mapping_changes':0,'accuracy_against_human_gold':'not_computed','records':records}


def main():
    p=argparse.ArgumentParser(description='回放已封存細表候選；不重跑模型或改人工資料')
    p.add_argument('--bundle',required=True,action='append');p.add_argument('--data-root');p.add_argument('--output',required=True)
    a=p.parse_args();output=Path(a.output)
    if output.exists():raise FileExistsError('回歸紀錄不可覆寫，請提供新檔名')
    result=[audit_bundle(b,a.data_root) for b in a.bundle];output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'cases':sum(r['cases'] for r in result),'passed':sum(r['passed'] for r in result),'blocked':sum(r['blocked'] for r in result),'model_calls':0},ensure_ascii=False))

if __name__=='__main__':main()
