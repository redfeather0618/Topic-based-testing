"""追加式使用事件；掃描、推論及訓練不得混稱。"""
import hashlib,json,re
from pathlib import Path
import portalocker

KINDS={'metadata_only','scanned','model_attempted','model_inferred','not_run','compared','development','trained','legacy_referenced'}
FILES={'audit.json':'scanned','selection.json':'scanned','candidates.json':'scanned',
       'sealed-predictions.json':'model_inferred','sealed-inference.json':'model_inferred',
       'sealed.json':'legacy_referenced','inference.json':'model_inferred','results.json':'legacy_referenced'}
SKIP={'pool','metadata','sources','exclusion_sources','code','exclusions','used_pdf_hashes','expected','mismatches','protected_hashes'}

def records(value):
    if isinstance(value,dict):
        raw=value.get('document_id') or value.get('case_id')
        match=re.fullmatch(r'(\d{2,3})-(\d+)(?:-[Cc]\d+)?',str(raw))
        if match:
            yield f'{int(match[1])}-{int(match[2])}',value.get('pdf_sha256'),value
        for key,item in value.items():
            if key not in SKIP:yield from records(item)
    elif isinstance(value,list):
        for item in value:yield from records(item)

def import_usage(output_root):
    events={}
    for path in sorted(Path(output_root).rglob('usage-events.jsonl')):
        if 'frozen-code' in path.parts:continue
        for line in path.read_text(encoding='utf8').splitlines():
            event=json.loads(line)
            if event.get('event_type') not in KINDS:raise ValueError('非法使用事件')
            events.setdefault(event['event_id'],event)
    for path in sorted(Path(output_root).rglob('*.json')):
        if 'frozen-code' in path.parts:continue
        kind=FILES.get(path.name)
        if kind is None and re.fullmatch(r'\d{3,}\.json',path.name):
            freeze=path.parent/'freeze.json'
            if freeze.exists():
                try:
                    if json.loads(freeze.read_bytes()).get('method')=='historical_prompted_baseline_not_training':kind='model_inferred'
                except (ValueError,AttributeError):pass
        if kind is None:continue
        raw=path.read_bytes()
        try:value=json.loads(raw)
        except (ValueError,UnicodeDecodeError):continue
        for doc,pdf_hash,item in records(value):
            actual_kind=kind
            if kind=='model_inferred':
                if item.get('error')=='not_run':actual_kind='not_run'
                elif item.get('error'):actual_kind='model_attempted'
                elif path.name=='sealed-predictions.json' or re.fullmatch(r'\d{3,}\.json',path.name):
                    if item.get('prediction') is None:actual_kind='legacy_referenced'
            event={'schema_version':1,'document_id':doc,'pdf_sha256':pdf_hash,
                   'event_type':actual_kind,'source_path':str(path.resolve()),
                   'source_sha256':hashlib.sha256(raw).hexdigest(),
                   'certainty':'artifact_inferred','human_approved':False}
            event['event_id']=hashlib.sha256(json.dumps(event,sort_keys=True).encode()).hexdigest()
            events.setdefault(event['event_id'],event)
    return list(events.values())

def append_events(path,events):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with portalocker.Lock(str(path),mode='a+',encoding='utf8',timeout=5) as stream:
        stream.seek(0);previous=[json.loads(line) for line in stream if line.strip()]
        known={e['event_id'] for e in previous}
        for event in events:
            if event['event_type'] not in KINDS:raise ValueError('非法使用事件')
            if event['event_id'] not in known:
                # 修正匯入語意時追加取代關係，保留原事件bytes而不改寫歷史。
                old=[e['event_id'] for e in previous if all(e.get(k)==event.get(k) for k in ('source_path','source_sha256','document_id','pdf_sha256')) and e['event_type']!=event['event_type']]
                if old:event={**event,'supersedes':old}
                stream.write(json.dumps(event,ensure_ascii=False)+'\n');known.add(event['event_id'])

def exclusions(events,mode='never_inferred'):
    if mode not in ('never_read','never_inferred'):raise ValueError('抽樣模式錯誤')
    kinds={'model_attempted','model_inferred','compared','development','trained','legacy_referenced'}
    if mode=='never_read':kinds.add('scanned')
    superseded={uid for e in events for uid in e.get('supersedes',[])}
    selected=[e for e in events if e['event_type'] in kinds and e['event_id'] not in superseded]
    return {e['document_id'] for e in selected},{e['pdf_sha256'] for e in selected if e.get('pdf_sha256')}
