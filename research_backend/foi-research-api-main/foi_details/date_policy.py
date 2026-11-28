"""已核准的事件保留與選值政策；不代填日期、不推算收受日。"""
import re,hashlib
from pathlib import Path
POLICY_VERSION='maintainer-date-selection-20261126-v1'

def policy_fingerprint():return hashlib.sha256(Path(__file__).with_name('date_selection_rules.json').read_bytes()).hexdigest()

def conditional_prefix(text,start):
    clause=re.split(r'[。；;]',text[:start])[-1]
    marker=re.search(r'(?:假設|假定|倘若|倘|若|如若|縱認|縱使|即使)[^。；]{0,80}$',clause)
    if marker is None:return False
    # 「縱認A，惟本中心於D實際收受」的轉折後已是另一個明示事實。
    return not re.search(r'(?:惟|然而|但是|但)(?:本中心|相對人|申請人)',clause[marker.start():])

def explicit_selection(chunks,role,candidates):
    """只接受中心明示選值；日期要已經通過來源與事件角色驗證。"""
    from .procedures import current_context_view
    label={'complaint':r'申訴(?:起算|日期|日)','business_reply':r'(?:申訴)?回覆(?:日期|日)'}
    if role not in label:return None
    text=current_context_view(''.join(re.sub(r'\s','',c['text']) for c in chunks))
    chosen=set()
    for e in candidates:
        raw=re.escape(re.sub(r'\s','',e['raw_date']))
        if re.search(r'本中心(?:明確)?(?:認定|採認|選定|採用)(?:應以)?'+raw+r'(?:為|作為|作)本案'+label[role],text):chosen.add(e['normalized_date'])
    return next(iter(chosen)) if len(chosen)==1 else None

def annotate_policy(code,chunks,result):
    for event in result['events']:
        context=event.get('context_quote','')
        compact=re.sub(r'\s','',context);raw=re.sub(r'\s','',event['raw_date']);pos=compact.find(raw)
        local=compact[max(0,pos-130):pos+len(raw)+40] if pos>=0 else ''
        # 僅看本日期動作附近的來源敘述，不能把段落後方電詢套到前方填載事件。
        prior=re.split(r'[。；]',compact[:pos])[-1][-600:] if pos>=0 else ''
        event['statement_source']='中心電詢業者' if re.search(r'本中心[^。；]{0,35}(?:電詢|致電|電話)',prior) else '所附申訴回函' if re.search(r'申訴回函|所附.{0,10}回函',prior) else '申請人填載' if re.search(r'(?:申請人|申請書)[^。；]{0,20}(?:填載|記載|主張)',prior) else '決定書記載'
        if event['event_type']=='center_received' and re.search(r'本中心(?:於)?$',prior):event['statement_source']='決定書記載'
        event['centre_adoption']='事件經中心確認' if re.search(r'本中心[^。；]{0,45}(?:確認|電詢|查證)',prior) else '未明示採為起算事件'
        event['selection_status']='保留事件；未自動選為單一日期'
    # 收文與提出保留不同角色；只有明示以收受遲延作結論才記錄採用。
    adopted=[]
    submitted=[]
    if code=='R05':
        # 補充原文定位不是模型新增答案，不寫入單一收文日期欄。
        from .dates import observed_events,resolve_dates
        literal=observed_events(chunks,'evaluation_submitted')
        if literal:
            submitted=[{**e,'origin':'deterministic_source_observation_not_llm'} for e in resolve_dates('R04',literal,chunks)['events'] if e.get('validation_status')=='source_and_role_checked']
        for e in result['events']:
            if e['event_type']=='center_received' and e.get('validation_status')=='source_and_role_checked' and re.search(r'始收受[^。；]{0,90}(?:逾|六十|60)',re.sub(r'\s','',e.get('context_quote',''))):
                adopted.append({'event_type':'center_received','raw_date':e['raw_date'],'normalized_date':e['normalized_date'],'snippet_id':e['snippet_id'],'basis_quote':e['context_quote']})
    result['policy']={'version':POLICY_VERSION,'sha256':policy_fingerprint(),'decision_ids':['D01','D03'] if code=='R04' else ['D02'],'adopted_application_events':adopted,'application_submitted_observations':submitted,'human_approval':False}
    return result
