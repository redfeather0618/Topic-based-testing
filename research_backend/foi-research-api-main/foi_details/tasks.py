"""九碼細表任務所有權、來源片段與可回放組裝；不產生人工批准。"""
import copy
import hashlib
import json
from dataclasses import dataclass
from .contract import FIELDS,NEW_CODES,SCENARIOS,EXTRACTIVE

VERSION='detail-field-tasks-v28'

def fingerprint(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

@dataclass(frozen=True)
class Task:
    task_id:str
    fields:tuple=()
    keys:tuple=()
    date_roles:tuple=()
    check_keys:tuple=()

def tasks_for(code):
    if code not in FIELDS:raise ValueError('UNSUPPORTED_DETAIL_CODE')
    field=lambda ident,name,*keys:Task(ident,(name,),keys)
    date=lambda role,name:Task('date_'+role,(name,),(),(role,))
    if code=='R01':return [field('initial','初始程式缺失','initial_defects'),field('correction','補正結果'),field('remaining','最終剩餘缺失','remaining_defects')]
    if code=='R03':return [Task('complaint_target',check_keys=('target',)),Task('complaint_timing',check_keys=('prior_complaint','before_evaluation')),Task('complaint_scope',check_keys=('covers_case','opponent_received')),field('complaint_type','先行申訴缺失類型')]
    if code=='R04':return [date('complaint','申訴日期'),date('evaluation_submitted','評議日期'),date('center_received','評議日期'),date('complaint_registered','申訴日期')]
    if code=='R05':return [field('deadline_start','60日期限起算類型'),date('complaint_received','金融服務業收受申訴日期'),date('business_reply','相對人回覆日期'),date('reply_received','申請人收受處理結果日期'),date('center_received','評議中心收文日期')]
    if code=='R07':return [field('prior_result','前案終結情形'),field('same_event','同一事件判斷基礎'),field('difference','本案新增／差異事項')]
    if code=='R08':return [field('procedure','既有程序類型'),field('summary','既有程序處理內容','summary_selection')]
    result=[field('scenario','程序情境類型','scenario_selection','scenario_support')]
    if code=='R06':result.append(field('party','不適格對象','party_selection','party_evidence'))
    result += [field('request','本次請求範圍'),field('reason','判斷理由'),field('condition','適用條件')]
    if code=='R09':result.append(field('legal_basis','適用依據'))
    return result

def empty_proposal(code):
    obj={'fields':dict.fromkeys(FIELDS[code]),'evidence':{f:[] for f in FIELDS[code]} if code in (*NEW_CODES,'R07','R08') else []}
    if code not in ('R02','R06','R09'):obj['missing']=[]
    if code=='R01':obj.update(initial_defects=[],remaining_defects=[])
    if code in ('R02','R06','R09'):
        obj.update(scenario_selection=[],scenario_support=[],field_selections={f:[] for f in FIELDS[code] if f not in ('程序情境類型','不適格對象')})
    if code=='R06':obj.update(party_selection=None,party_evidence=[])
    if code in ('R04','R05'):obj['date_events']=[]
    if code=='R03':obj['complaint_checks']={**dict.fromkeys(('target','prior_complaint','before_evaluation','covers_case','opponent_received'),'UNCLEAR'),'source_snippet_ids':[]}
    if code=='R08':obj['summary_selection']=[]
    return obj

def r01_stage_schema(task,chunks,*,reuse=False):
    """各階段只承接正式允許值與自己的原文，不繼承整張表跨欄oneOf。"""
    import re
    from .contract import DEFECTS,CORRECTIONS
    from .procedures import r01_fact_view,r01_initial_view,r01_remaining_view,has_correction_response,has_explicit_no_correction,correction_response_from_chunks,constrain_small_reference_sets,r01_stage_chunks,witness_ids,PATTERNS
    ids=[c['snippet_id'] for c in chunks]
    refs={'type':'array','maxItems':5,'uniqueItems':True,'items':{'type':'string','enum':ids} if ids else {'type':'string'}}
    field=task.fields[0]
    props={'fields':{'type':'object','additionalProperties':False,'required':[field],'properties':{field:{'type':'null'}}},'evidence':{'type':'object','additionalProperties':False,'required':[field],'properties':{field:refs}}}
    factual=r01_fact_view(''.join(c['text'] for c in chunks if c.get('context_role')!='statute_template'),retain_responses=True)
    if task.task_id in ('initial','remaining'):
        from .procedures import PATTERNS,defect_source_supported,defect_witness_ids
        key=task.keys[0];view=r01_fact_view(r01_initial_view(factual) if task.task_id=='initial' else r01_remaining_view(factual))
        labels=list(DEFECTS) if reuse else [label for label in DEFECTS if defect_source_supported(chunks,label,task.task_id)]
        props[key]={'type':'array','maxItems':len(labels) if labels else len(DEFECTS),'uniqueItems':True,'items':{'type':'string','enum':labels or list(DEFECTS)}}
        if not reuse and labels:
            # 原文明示的缺失不可因另一欄的集合關係而被刪掉；跨欄矛盾交給完整Validator。
            props[key]['enum']=[labels]
            refs['minItems']=1 if labels else 0
            pools={label:defect_witness_ids(chunks,label,task.task_id) for label in labels}
            pool=list(dict.fromkeys(sid for label in labels for sid in pools[label]));mapping={c['snippet_id']:c for c in chunks}
            from itertools import combinations
            for size in range(1,min(3,len(pool))+1):
                options=[list(combo) for combo in combinations(pool,size) if all(defect_source_supported([mapping[sid] for sid in combo],label,task.task_id) for label in labels)]
                if options:
                    refs.update(enum=options,minItems=size,maxItems=size,items={'type':'string','enum':pool});break
    else:
        values=list(CORRECTIONS)
        if not reuse:
            response=correction_response_from_chunks(chunks)
            if not response:values=[v for v in values if v not in ('部分補正','補正不足')]
            if not has_explicit_no_correction(factual):values=[v for v in values if v!='未補正']
            if not re.search(r'(?:未|沒有|不經).{0,8}通知.{0,8}補正',factual):values=[v for v in values if v!='未通知補正']
            views=r01_stage_chunks(chunks,'response')
            pattern=r'補正|補充|補件|回文|回函|回應'
            if not response and '未補正' in values:
                pattern=r'未補正|未為補正|未獲[^。；]{0,15}補正|(?:遲未|仍未|尚未|未)(?:收受|收到)[^。；]{0,12}補正|無補正意願'
            elif response:
                pattern=r'補正資料|所補資料|補充資料|補充陳述|補正文件|補正申請書|再行提出|再次提出|補正函|提出資料及陳述'
            pool=witness_ids(views,pattern)
            if response:
                # 完整的實際回應可能跨頁；引用組合須同時涵蓋主詞與動作，
                # 不讓模型只選到「寄回」之後半句而再次被完整Validator拒絕。
                from itertools import combinations
                from .procedures import correction_response_boundaries
                mapping={c['snippet_id']:c for c in views}
                positions={c['snippet_id']:n for n,c in enumerate(views)}
                pool=list(mapping)
                options=[]
                for size in range(1,min(3,len(pool))+1):
                    options=[list(combo) for combo in combinations(pool,size) if positions[combo[-1]]-positions[combo[0]]==size-1 and all((mapping[b]['page']==mapping[a]['page'] and mapping[b]['start']==mapping[a]['end']) or (mapping[b]['page']==mapping[a]['page']+1 and mapping[b]['start']==0) for a,b in zip(combo,combo[1:])) and correction_response_boundaries(''.join(mapping[sid]['text'] for sid in combo))]
                    if options:break
                if options:refs.update(enum=options,minItems=len(options[0]),maxItems=len(options[0]))
            if pool:refs.update(items={'type':'string','enum':pool},minItems=1,maxItems=min(5,len(pool)))
        props['fields']['properties'][field]={'type':['string','null'],'enum':values+[None]}
    result={'type':'object','additionalProperties':False,'required':list(props),'properties':props}
    if not reuse:constrain_small_reference_sets(result)
    return result

def task_schema(code,task,schema,chunks,*,reuse=False):
    if code=='R01':return r01_stage_schema(task,chunks,reuse=reuse)
    if code in SCENARIOS and task.task_id=='scenario' and not reuse:
        from .scenario_task import schema as decision_schema
        return decision_schema(code,chunks)
    if 'oneOf' in schema or 'anyOf' in schema:
        branches=[task_schema(code,task,s,chunks,reuse=reuse) for s in schema.get('oneOf',schema.get('anyOf',[]))]
        branches=[s for s in branches if s is not None]
        if not branches:return {'type':'object','enum':[answer_for_task(code,empty_proposal(code),task)]}
        return {'anyOf':list({fingerprint(b):b for b in branches}.values())}
    props=schema['properties'];out={}
    if code in SCENARIOS and len(task.fields)==1 and task.fields[0] in EXTRACTIVE[code] and not reuse:
        field=task.fields[0];refs=copy.deepcopy(props['field_selections']['properties'][field])
        if code=='R09' and field=='適用條件':
            from .procedures import adopted_condition,exclusive_other_code
            ids=[c['snippet_id'] for c in chunks if c.get('context_role')!='statute_template' and adopted_condition(c['text']) and not exclusive_other_code(c['text'],code,chunks=chunks,snippet_id=c['snippet_id'])]
            if ids:refs={'type':'array','minItems':1,'maxItems':3,'uniqueItems':True,'items':{'type':'string','enum':ids}}
        return {'type':'object','additionalProperties':False,'required':['source_snippet_ids'],'properties':{'source_snippet_ids':refs}}
    if task.date_roles:
        from .dates import observed_events,DATE_RE
        spec=copy.deepcopy(props['date_events']);spec['items']['properties']['event_type']['enum']=list(task.date_roles)
        candidates=[e for role in task.date_roles for e in observed_events(chunks,role)]
        # 日期、事件及來源是同一組觀測，不讓模型任意交叉配對。
        branches=[]
        for event in candidates:
            forms=[event['raw_date']];match=DATE_RE.fullmatch(event['raw_date'])
            if match and match['calendar']:forms.append(event['raw_date'][match.start('y'):])
            for raw in forms:
                branch=copy.deepcopy(spec['items'])
                for key in ('event_type','raw_date','snippet_id'):branch['properties'][key]={'type':'string','enum':[raw if key=='raw_date' else event[key]]}
                branches.append(branch)
        spec['minItems']=1 if candidates else 0
        if branches:spec['items']={'anyOf':list({fingerprint(b):b for b in branches}.values())}
        else:spec['maxItems']=0
        out['date_events']=spec
    elif task.check_keys:
        spec=copy.deepcopy(props['complaint_checks']);keys=(*task.check_keys,'source_snippet_ids')
        spec['properties']={k:spec['properties'][k] for k in keys};spec['required']=list(keys);out['complaint_checks']=spec
    else:
        out['fields']={'type':'object','additionalProperties':False,'required':list(task.fields),'properties':{f:copy.deepcopy(props['fields']['properties'][f]) for f in task.fields}}
        if code=='R07' and task.task_id=='prior_result' and not reuse:
            from .guards import silent_nonacceptance
            if not silent_nonacceptance(''.join(c['text'] for c in chunks)):
                field=out['fields']['properties']['前案終結情形']
                field['enum']=[v for v in field['enum'] if v!='未表示接受而不成立']
        refs={'type':'array','maxItems':5,'uniqueItems':True,'items':{'type':'string','enum':[c['snippet_id'] for c in chunks]}}
        if code=='R05' and task.task_id=='deadline_start' and chunks and not reuse:refs['minItems']=1
        out['evidence']={'type':'object','additionalProperties':False,'required':list(task.fields),'properties':{f:copy.deepcopy(props['evidence']['properties'][f] if code in ('R07','R08') else refs) for f in task.fields}}
        if code=='R03' and task.task_id=='complaint_type' and not reuse:
            from .guards import flat
            ids=[c['snippet_id'] for c in chunks if '申訴' in flat(c['text'])]
            if ids:out['evidence']['properties']['先行申訴缺失類型']={**refs,'minItems':1,'items':{'type':'string','enum':ids}}
        for key in task.keys:out[key]=copy.deepcopy(props[key])
        if code in SCENARIOS and task.task_id=='scenario' and not out['scenario_selection'].get('maxItems'):
            # 檢索未命中不是規則不存在；仍讓模型讀正式規則提出候選，完整驗證及未確認旗標繼續把關。
            out['scenario_selection']={'type':'array','maxItems':len(SCENARIOS[code]),'uniqueItems':True,'items':{'type':'string','enum':list(SCENARIOS[code])}}
            out['scenario_support']={'type':'array','maxItems':len(SCENARIOS[code]),'items':{'type':'object','additionalProperties':False,'required':['scenario','snippet_ids'],'properties':{'scenario':{'type':'string','enum':list(SCENARIOS[code])},'snippet_ids':{**copy.deepcopy(refs),'minItems':1}}}}
        if not reuse and code in ('R02','R06','R09') and set(task.keys)&{'scenario_support','party_evidence'}:
            for field in task.fields:out['evidence']['properties'][field]={'type':'array','maxItems':0,'items':{'type':'string'}}
        if reuse and 'scenario_support' in out:
            # 新生成的最短引用組合不是歷史資料有效性的判準；仍須原完整Validator通過。
            # 只用於重驗舊候選，不更動實際送給模型的生成Schema或語意／引文檢核。
            out['scenario_support']={'type':'array','maxItems':len(SCENARIOS[code]),'items':{'type':'object','additionalProperties':False,'required':['scenario','snippet_ids'],'properties':{'scenario':{'type':'string','enum':list(SCENARIOS[code])},'snippet_ids':{'type':'array','minItems':1,'maxItems':5,'uniqueItems':True,'items':{'type':'string','enum':[c['snippet_id'] for c in chunks]}}}}}
        if 'field_selections' in props:
            selected=[f for f in task.fields if f in props['field_selections']['properties']]
            if selected:out['field_selections']={'type':'object','additionalProperties':False,'required':selected,'properties':{f:copy.deepcopy(props['field_selections']['properties'][f]) for f in selected}}
            if reuse and selected:
                # 歷史引用順序不代表事件順序；仍限制同一來源ID與數量，並由完整Validator核對內容。
                for field in selected:out['field_selections']['properties'][field].pop('enum',None)
            if not reuse:
                # 正文引用由原文選取器讀回；新回答不再另填一套可能矛盾的引用。
                for field in selected:out['evidence']['properties'][field]={'type':'array','maxItems':0,'items':{'type':'string'}}
                if code=='R09' and '適用條件' in selected:
                    from .procedures import adopted_condition,exclusive_other_code
                    ids=[c['snippet_id'] for c in chunks if c.get('context_role')!='statute_template' and adopted_condition(c['text']) and not exclusive_other_code(c['text'],code,chunks=chunks,snippet_id=c['snippet_id'])]
                    if ids:out['field_selections']['properties']['適用條件']={'type':'array','minItems':1,'maxItems':3,'uniqueItems':True,'items':{'type':'string','enum':ids}}
    result={'type':'object','additionalProperties':False,'required':list(out),'properties':out}
    if code=='R07' and task.task_id=='prior_result' and not reuse:
        from itertools import combinations
        from .guards import silent_nonacceptance
        options=[]
        for size in range(1,min(3,len(chunks))+1):
            for group in combinations(chunks,size):
                ids=[c['snippet_id'] for c in group]
                if any(set(v)<=set(ids) for v in options):continue
                if silent_nonacceptance(''.join(c['text'] for c in group)):options.append(ids)
        if options:
            silence=copy.deepcopy(result);other=copy.deepcopy(result)
            silence['properties']['fields']['properties']['前案終結情形']['enum']=['未表示接受而不成立']
            silence['properties']['evidence']['properties']['前案終結情形']['enum']=options
            prop=other['properties']['fields']['properties']['前案終結情形']
            prop['enum']=[v for v in prop['enum'] if v!='未表示接受而不成立']
            result={'anyOf':[silence,other]}
    if not reuse:
        from .procedures import constrain_small_reference_sets
        constrain_small_reference_sets(result)
    return result

def retain_support_schema(schema,supports):
    """只加入已通過原驗證的原樣證據組合，不放寬新證據的限制。"""
    result=copy.deepcopy(schema)
    for branch in result.get('anyOf',result.get('oneOf',[])):
        branch.update(retain_support_schema(branch,supports))
    props=result.get('properties',{})
    if 'scenario_support' in props and supports:
        item=props['scenario_support']['items']
        props['scenario_support']['items']={'anyOf':[item]+[{'type':'object','enum':[copy.deepcopy(s)]} for s in supports]}
    return result

def schema_errors(value,schema,path='$'):
    """驗證本模組實際使用的Schema子集；未知限制不靜默放行。"""
    supported={'type','enum','anyOf','oneOf','properties','required','additionalProperties','items','minItems','maxItems','uniqueItems','minLength','maxLength'}
    if set(schema)-supported:return ['TASK_SCHEMA_UNSUPPORTED:'+path]
    if 'anyOf' in schema and not any(not schema_errors(value,s,path) for s in schema['anyOf']):return ['TASK_SCHEMA_ANYOF:'+path]
    if 'oneOf' in schema and sum(not schema_errors(value,s,path) for s in schema['oneOf'])!=1:return ['TASK_SCHEMA_ONEOF:'+path]
    if 'enum' in schema and not any(type(value)==type(v) and value==v for v in schema['enum']):return ['TASK_SCHEMA_ENUM:'+path]
    kinds={'object':dict,'array':list,'string':str,'null':type(None),'integer':int,'boolean':bool,'number':(int,float)}
    types=schema.get('type');types=[types] if isinstance(types,str) else types
    if types and not any((type(value) in kinds[t] if isinstance(kinds[t],tuple) else type(value)==kinds[t]) for t in types):return ['TASK_SCHEMA_TYPE:'+path]
    errors=[]
    if isinstance(value,dict):
        props=schema.get('properties',{})
        if set(schema.get('required',()))-set(value):errors.append('TASK_SCHEMA_REQUIRED:'+path)
        if schema.get('additionalProperties') is False and set(value)-set(props):errors.append('TASK_SCHEMA_EXTRA:'+path)
        for k,v in value.items():
            if k in props:errors+=schema_errors(v,props[k],path+'.'+k)
    if isinstance(value,list):
        if len(value)<schema.get('minItems',0) or len(value)>schema.get('maxItems',10**9):errors.append('TASK_SCHEMA_LENGTH:'+path)
        if schema.get('uniqueItems') and len({fingerprint(v) for v in value})!=len(value):errors.append('TASK_SCHEMA_DUPLICATE:'+path)
        if 'items' in schema:
            for i,v in enumerate(value):errors+=schema_errors(v,schema['items'],path+f'[{i}]')
    if isinstance(value,str) and (len(value)<schema.get('minLength',0) or len(value)>schema.get('maxLength',10**9)):errors.append('TASK_SCHEMA_LENGTH:'+path)
    return errors

def apply_answer(code,previous,task,answer,*,legacy_scenarios=False):
    """按所有權套用原模型選值；禁止夾帶其他任務欄位。"""
    out=copy.deepcopy(previous)
    if code in SCENARIOS and len(task.fields)==1 and task.fields[0] in EXTRACTIVE[code] and isinstance(answer,dict) and 'source_snippet_ids' in answer:
        if set(answer)!={'source_snippet_ids'}:raise ValueError('TASK_OWNERSHIP_VIOLATION')
        field=task.fields[0];out['field_selections'][field]=copy.deepcopy(answer['source_snippet_ids'])
        out['fields'][field]=None;out['evidence'][field]=[]
        return out
    if task.task_id=='scenario' and code in SCENARIOS and isinstance(answer,dict) and 'scenario_decisions' in answer:
        if set(answer)!={'scenario_decisions'}:raise ValueError('TASK_OWNERSHIP_VIOLATION')
        from .scenario_task import project
        labels,proofs=project(code,answer['scenario_decisions'],legacy=legacy_scenarios)
        out.update(scenario_decisions=copy.deepcopy(answer['scenario_decisions']),scenario_selection=labels,scenario_support=proofs)
        out['fields']['程序情境類型']=None;out['evidence']['程序情境類型']=[]
        return out
    allowed={'date_events'} if task.date_roles else {'complaint_checks'} if task.check_keys else {'fields','evidence',*task.keys,'field_selections'}
    if not isinstance(answer,dict) or set(answer)-allowed:raise ValueError('TASK_OWNERSHIP_VIOLATION')
    if task.date_roles:
        events=answer.get('date_events',[])
        if any(e.get('event_type') not in task.date_roles for e in events):raise ValueError('TASK_DATE_ROLE_VIOLATION')
        out['date_events']=[e for e in out['date_events'] if e['event_type'] not in task.date_roles]+copy.deepcopy(events)
    elif task.check_keys:
        checks=answer.get('complaint_checks',{})
        if set(checks)-set((*task.check_keys,'source_snippet_ids')):raise ValueError('TASK_CHECK_OWNERSHIP_VIOLATION')
        out['complaint_checks'].update({k:v for k,v in checks.items() if k!='source_snippet_ids'})
        out['complaint_checks']['source_snippet_ids']=list(dict.fromkeys(out['complaint_checks']['source_snippet_ids']+checks.get('source_snippet_ids',[])))
    else:
        for key in ('fields','evidence','field_selections'):
            incoming=answer.get(key,{})
            if not isinstance(incoming,dict) or set(incoming)-set(task.fields):raise ValueError('TASK_FIELD_OWNERSHIP_VIOLATION')
            if key=='evidence' and isinstance(out[key],list):
                out[key]=[{**a,'fields':[f for f in a['fields'] if f not in task.fields]} for a in out[key] if set(a['fields'])-set(task.fields)]
                out[key]+=[{'snippet_id':sid,'fields':[field]} for field,refs in incoming.items() for sid in refs]
            elif incoming:out.setdefault(key,{}).update(copy.deepcopy(incoming))
        for key in task.keys:
            if key in answer:out[key]=copy.deepcopy(answer[key])
        if 'missing' in out:out['missing']=[f for f in out['missing'] if f not in task.fields]
    return out

def answer_for_task(code,proposal,task):
    """從原候選取出任務部分供重驗，不補造日期、分類或引文。"""
    if task.date_roles:return {'date_events':[copy.deepcopy(e) for e in proposal.get('date_events',[]) if e.get('event_type') in task.date_roles]}
    if task.check_keys:
        checks=proposal.get('complaint_checks',{})
        return {'complaint_checks':{k:copy.deepcopy(checks[k]) for k in (*task.check_keys,'source_snippet_ids') if k in checks}}
    evidence=proposal.get('evidence',{});result={'fields':{f:proposal.get('fields',{}).get(f) for f in task.fields},'evidence':{f:copy.deepcopy(evidence.get(f,[])) if isinstance(evidence,dict) else [a['snippet_id'] for a in evidence if f in a.get('fields',[])] for f in task.fields}}
    result.update({key:copy.deepcopy(proposal[key]) for key in task.keys if key in proposal})
    selections=proposal.get('field_selections',{});values={f:copy.deepcopy(selections[f]) for f in task.fields if f in selections}
    if values:result['field_selections']=values
    return result

def task_errors(code,task,flags):
    out=[]
    from .dates import ROLE_FIELDS,ROLES
    for flag in flags:
        if code=='R01' and flag.startswith(('R01_CORRECTION','R01_FINAL_')):
            if task.task_id=='correction':out.append(flag)
        elif flag.startswith('DATE_') or flag.startswith('R04_DAY_'):
            if not task.date_roles:continue
            if ':' in flag and flag.split(':',1)[1] in ROLES:
                if flag.split(':',1)[1] in task.date_roles:out.append(flag)
            elif any(f in flag for f in task.fields) or ':' not in flag:out.append(flag)
        elif code=='R03' and ('CHECKS' in flag or 'COMPLAINT_SUBTYPE_CONFLICT' in flag):out.append(flag)
        elif any(f in flag for f in task.fields):out.append(flag)
        elif task.task_id=='scenario' and flag.startswith(('SCENARIO_','AVAILABLE_SCENARIO','INVALID_SCENARIO','PROFESSIONAL_IDENTITY')):out.append(flag)
        elif task.task_id=='party' and flag.startswith(('PARTY_','INVALID_PARTY')):out.append(flag)
        elif task.task_id=='prior_result' and flag.startswith('PRIOR_RESULT_'):out.append(flag)
        elif task.task_id=='same_event' and flag.startswith('INVALID_SAME_EVENT'):out.append(flag)
        elif task.task_id=='procedure' and flag=='PROCEDURE_EVIDENCE_REVIEW':out.append(flag)
        elif task.task_id=='summary' and flag.startswith(('SUMMARY_','UNSUPPORTED_SUMMARY')):out.append(flag)
        elif task.task_id=='complaint_type' and flag=='COMPLAINT_EVIDENCE_REVIEW':out.append(flag)
    return list(dict.fromkeys(out))

def replay_tasks(code,attempts):
    if not attempts or attempts[0].get('task_version') not in ('detail-field-tasks-v1','detail-field-tasks-v2','detail-field-tasks-v3','detail-field-tasks-v4','detail-field-tasks-v5','detail-field-tasks-v6','detail-field-tasks-v7','detail-field-tasks-v8','detail-field-tasks-v9','detail-field-tasks-v10','detail-field-tasks-v11','detail-field-tasks-v12','detail-field-tasks-v13','detail-field-tasks-v14','detail-field-tasks-v15','detail-field-tasks-v16','detail-field-tasks-v17','detail-field-tasks-v18','detail-field-tasks-v19','detail-field-tasks-v20','detail-field-tasks-v21','detail-field-tasks-v22','detail-field-tasks-v23','detail-field-tasks-v24','detail-field-tasks-v25','detail-field-tasks-v26','detail-field-tasks-v27',VERSION) or attempts[0].get('status')!='task_baseline':raise ValueError('TASK_BASELINE_MISSING')
    base=attempts[0];proposal=json.loads(base['baseline_json']) if 'baseline_json' in base else copy.deepcopy(base['baseline'])
    if proposal!=base['baseline']:raise ValueError('TASK_BASELINE_JSON_CHANGED')
    if fingerprint(proposal)!=base['baseline_sha256'] or base['code']!=code:raise ValueError('TASK_BASELINE_CHANGED')
    if base['origin']=='empty_contract' and proposal!=empty_proposal(code):raise ValueError('TASK_EMPTY_BASELINE_CHANGED')
    byid={t.task_id:t for t in tasks_for(code)}
    for record in attempts[1:]:
        if record.get('status')=='task_final':
            if proposal!=record['assembled_candidate']:raise ValueError('TASK_ASSEMBLY_CHANGED')
            continue
        if record.get('accepted'):
            task=byid[record['task_id']];answer=json.loads(record['raw_content'])
            if record['request']['format']!=record['task_schema'] or fingerprint(record['request'])!=record['request_sha256']:raise ValueError('TASK_REQUEST_CHANGED')
            if schema_errors(answer,record['task_schema']):raise ValueError('TASK_RAW_SCHEMA_INVALID')
            proposal=apply_answer(code,proposal,task,answer,legacy_scenarios=int(base['task_version'].rsplit('v',1)[1])<=26 and task.task_id=='scenario')
    return proposal
