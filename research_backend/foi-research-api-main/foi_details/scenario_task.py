"""逐條程序情境判斷契約；程式只彙整模型選值，不補造分類答案。"""
import copy
from .contract import SCENARIOS

def schema(code,chunks,*,retained=()):
    from .procedures import scenario_witness_ids
    ids=[c['snippet_id'] for c in chunks if c.get('context_role')!='statute_template'];fixed={s['scenario']:s['snippet_ids'] for s in retained}
    props={}
    for label in SCENARIOS[code]:
        branches=[]
        for decision in ('YES','NO','UNCLEAR'):
            if label in fixed and decision!='YES':continue
            if decision=='YES' and (not ids or (label not in fixed and not scenario_witness_ids(chunks,label))):continue
            refs={'type':'array','uniqueItems':True,'maxItems':5,'minItems':1 if decision=='YES' else 0,'items':{'type':'string','enum':ids} if ids else {'type':'string'}}
            if not ids:refs['maxItems']=0
            if label in fixed:refs={'type':'array','enum':[copy.deepcopy(fixed[label])]}
            branches.append({'type':'object','additionalProperties':False,'required':['decision','snippet_ids','reason'],'properties':{'decision':{'type':'string','enum':[decision]},'snippet_ids':refs,'reason':{'type':'string','minLength':1,'maxLength':240}}})
        props[label]={'anyOf':branches}
    return {'type':'object','additionalProperties':False,'required':['scenario_decisions'],'properties':{'scenario_decisions':{'type':'object','additionalProperties':False,'required':list(props),'properties':props}}}

def project(code,decisions,*,legacy=False):
    expected=SCENARIOS[code][:dict(R02=17,R06=7,R09=4)[code]] if legacy else SCENARIOS[code]
    if not isinstance(decisions,dict) or set(decisions)!=set(expected):raise ValueError('SCENARIO_DECISION_SET_INVALID')
    labels=[];proofs=[]
    for label in expected:
        item=decisions[label]
        if not isinstance(item,dict) or set(item)!={'decision','snippet_ids','reason'}:raise ValueError('SCENARIO_DECISION_SCHEMA_INVALID')
        if item['decision'] not in ('YES','NO','UNCLEAR'):raise ValueError('SCENARIO_DECISION_VALUE_INVALID')
        if item['decision']=='YES':labels.append(label);proofs.append({'scenario':label,'snippet_ids':copy.deepcopy(item['snippet_ids'])})
    return labels,proofs

def flags(code,proposal,chunks):
    if 'scenario_decisions' not in proposal:return [] # 歷史封存不倒填新格式。
    from .tasks import schema_errors
    decisions=proposal['scenario_decisions'];spec=schema(code,chunks)
    historical=SCENARIOS[code][:dict(R02=17,R06=7,R09=4)[code]]
    legacy=isinstance(decisions,dict) and set(decisions)==set(historical) and set(historical)!=set(SCENARIOS[code])
    if legacy:
        spec['properties']['scenario_decisions']['required']=list(historical)
        spec['properties']['scenario_decisions']['properties']={k:v for k,v in spec['properties']['scenario_decisions']['properties'].items() if k in historical}
    errors=schema_errors({'scenario_decisions':decisions},spec)
    if errors:return ['SCENARIO_DECISION_SCHEMA_INVALID']
    labels,proofs=project(code,decisions,legacy=legacy)
    if labels!=proposal.get('scenario_selection') or proofs!=proposal.get('scenario_support'):errors.append('SCENARIO_DECISION_PROJECTION_MISMATCH')
    from .procedures import scenario_witness_ids
    cmap={c['snippet_id']:c for c in chunks}
    for proof in proofs:
        selected=[cmap[sid] for sid in proof['snippet_ids'] if sid in cmap]
        chosen=set(scenario_witness_ids(selected,proof['scenario']));full=set(scenario_witness_ids(chunks,proof['scenario']))
        if not chosen or not chosen&full:errors.append('SCENARIO_DECISION_UNSUPPORTED_YES:'+proof['scenario'])
    errors+=['SCENARIO_DECISION_UNCLEAR:'+label for label,item in decisions.items() if item['decision']=='UNCLEAR']
    return errors
