"""限定細表失敗欄位；已驗證的自動候選以Schema固定，人工答案不傳入。"""
import copy
import json
from foi_details.contract import NEW_CODES, FIELDS


def dependent_recheck_flags(code, previous, candidate, chunks):
    """新情境有獨立來源時，才允許重核相依角色；不刪除另一方的有效依據。"""
    if code!='R06' or candidate.get('scenario_selection')==previous.get('scenario_selection'):return []
    from foi_details.pipeline import validate_proposal
    from foi_details.tasks import task_errors,tasks_for
    from foi_details.procedures import scenario_witness_ids
    from foi_details.contract import SCENARIOS
    labels=candidate.get('scenario_selection',[])
    if not labels:return []
    _,_,flags=validate_proposal(code,candidate,chunks)
    task=next(t for t in tasks_for(code) if t.task_id=='scenario')
    if task_errors(code,task,flags):return []
    opponent='相對人不是該項爭議的適格對象'
    expected='雙方' if opponent in labels and len(labels)>1 else '相對人' if opponent in labels else '申請人'
    if previous.get('party_selection')==expected or candidate.get('party_selection')!=expected:return []
    # 單方修正不得消除另一方已有的本案角色依據。
    if expected=='相對人' and any(scenario_witness_ids(chunks,label) for label in SCENARIOS[code] if label!=opponent):return []
    if expected=='申請人' and scenario_witness_ids(chunks,opponent):return []
    return ['DEPENDENT_FIELD_RECHECK:不適格對象']


def affected_fields(code, errors):
    if 'SOURCE_SECTION_BOUNDARY_REPAIRED' in errors:return set(FIELDS[code])
    affected = {field for field in FIELDS[code] if any(field in error for error in errors)}
    for error in errors:
        kind=error.split(':',1)[0]
        if kind in ('AVAILABLE_SCENARIO_OMITTED','SCENARIO_ITEM_SUPPORT_REVIEW','SCENARIO_EVIDENCE_REVIEW','INVALID_SCENARIO_ENUM'):
            affected.add('程序情境類型')
        if kind in ('INVALID_PARTY_ENUM','PARTY_EVIDENCE_REVIEW','PARTY_SCOPE_CONFLICT','PARTY_SCENARIO_CONFLICT'):
            affected.add('不適格對象')
        if kind in ('R01_CORRECTION_CONFLICT','R01_FINAL_NEW_DEFECT_REVIEW'):
            affected.update(('初始程式缺失','最終剩餘缺失','補正結果'))
    return affected


def repair_prompt_candidate(code, previous, errors):
    """提示遮去失敗欄位，避免舊空值錨定；原候選與保護檢核不變。"""
    candidate=copy.deepcopy(previous)
    affected=affected_fields(code,errors)
    for field in affected:
        for key in ('fields','field_selections','evidence'):
            if isinstance(candidate.get(key),dict):candidate[key].pop(field,None)
    if '程序情境類型' in affected:
        for key in ('scenario_selection','scenario_support'):candidate.pop(key,None)
    for field,keys in (('不適格對象',('party_selection','party_evidence')),('初始程式缺失',('initial_defects',)),('最終剩餘缺失',('remaining_defects',))):
        if field in affected:
            for key in keys:candidate.pop(key,None)
    return candidate


def constrain_repair(schema, code, previous, errors):
    schema = copy.deepcopy(schema)
    affected = affected_fields(code, errors)
    if code=='R07':
        from foi_details.pipeline import evidence_anchors
        anchors=evidence_anchors(previous.get('evidence'),FIELDS[code]) or []
        for field,value in previous.get('fields',{}).items():
            if field in affected:continue
            schema['properties']['fields']['properties'][field]['enum']=[copy.deepcopy(value)]
            refs=list(dict.fromkeys(a['snippet_id'] for a in anchors if field in a['fields']))
            schema['properties']['evidence']['properties'][field]['enum']=[refs]
        return schema
    if code not in NEW_CODES:
        return schema
    if not affected:
        raise ValueError('REPAIR_FLAG_SCOPE_UNMAPPED')
    if 'oneOf' in schema and 'properties' not in schema:
        branches=[];seen=set()
        for branch in schema['oneOf']:
            try:value=constrain_repair(branch, code, previous, errors)
            except ValueError as exc:
                if str(exc)=='REPAIR_SCHEMA_BASELINE_CONFLICT':continue
                raise
            key=json.dumps(value,ensure_ascii=False,sort_keys=True)
            if key not in seen:branches.append(value);seen.add(key)
        if not branches:raise ValueError('REPAIR_SCHEMA_BASELINE_CONFLICT')
        schema['oneOf'] = branches
        return schema
    properties = schema['properties']
    def fixed(key, value):
        if key in properties:
            if 'enum' in properties[key] and value not in properties[key]['enum']:
                raise ValueError('REPAIR_SCHEMA_BASELINE_CONFLICT')
            properties[key]['enum'] = [copy.deepcopy(value)]
    selections = previous.get('field_selections', {})
    for field, value in selections.items():
        if field not in affected and value and field in properties.get('field_selections', {}).get('properties', {}):
            properties['field_selections']['properties'][field]['enum'] = [copy.deepcopy(value)]
    if '程序情境類型' not in affected:
        for key in ('scenario_selection', 'scenario_support'):
            if key in previous:fixed(key, previous[key])
    elif 'scenario_selection' in properties:
        selected=previous.get('scenario_selection',[])
        invalid={label for label in selected if any(label in e and e.startswith(('SCENARIO_ITEM_SUPPORT_REVIEW','SCENARIO_EVIDENCE_REVIEW','SCENARIO_DECISION_UNSUPPORTED_YES','PROFESSIONAL_IDENTITY_CONFLICT')) for e in errors)}
        protected=set(selected)-invalid
        if protected:
            spec=properties['scenario_selection']
            if 'enum' in spec:
                options=[v for v in spec['enum'] if protected<=set(v)]
                if not options:raise ValueError('REPAIR_SCHEMA_BASELINE_CONFLICT')
                spec['enum']=options
            spec['minItems']=max(spec.get('minItems',0),len(protected))
    if '不適格對象' not in affected:
        for key in ('party_selection', 'party_evidence'):
            if key in previous:fixed(key, previous[key])
    for key, field in (('initial_defects', '初始程式缺失'), ('remaining_defects', '最終剩餘缺失')):
        if field not in affected and key in previous:fixed(key, previous[key])
    for field, value in previous.get('fields', {}).items():
        if field not in affected and value is not None and field in properties.get('fields', {}).get('properties', {}):
            properties['fields']['properties'][field]['enum'] = [value]
    return schema


def repair_preservation_errors(code, previous, candidate, errors):
    """不改寫候選；修補若刪掉已支持的值，明確拒絕而非偷偷補回。"""
    if code=='R07':
        affected=affected_fields(code,errors)
        return ['REPAIR_CHANGED_VALID_FIELD:'+field for field,value in previous.get('fields',{}).items() if field not in affected and candidate.get('fields',{}).get(field)!=value]
    if code not in NEW_CODES:return []
    affected=affected_fields(code, errors);flags=[]
    for field,value in previous.get('field_selections',{}).items():
        if field not in affected and value and candidate.get('field_selections',{}).get(field)!=value:
            flags.append('REPAIR_CHANGED_VALID_FIELD:'+field)
    for field,value in previous.get('fields',{}).items():
        if field not in affected and value is not None and candidate.get('fields',{}).get(field)!=value:
            flags.append('REPAIR_CHANGED_VALID_FIELD:'+field)
    for key,field in [('party_selection','不適格對象'),('party_evidence','不適格對象'),
                      ('initial_defects','初始程式缺失'),('remaining_defects','最終剩餘缺失')]:
        if field not in affected and key in previous and candidate.get(key)!=previous[key]:flags.append('REPAIR_CHANGED_VALID_FIELD:'+field)
    selected=previous.get('scenario_selection',[])
    invalid={label for label in selected if any(label in e and e.startswith(('SCENARIO_ITEM_SUPPORT_REVIEW','SCENARIO_EVIDENCE_REVIEW','SCENARIO_DECISION_UNSUPPORTED_YES','PROFESSIONAL_IDENTITY_CONFLICT')) for e in errors)}
    protected=set(selected)-invalid
    if not protected<=set(candidate.get('scenario_selection',[])):
        flags.append('REPAIR_DROPPED_SUPPORTED_SCENARIO')
    for proof in previous.get('scenario_support',[]):
        if proof.get('scenario') in protected and proof not in candidate.get('scenario_support',[]):flags.append('REPAIR_CHANGED_SUPPORTED_SCENARIO_EVIDENCE')
    return list(dict.fromkeys(flags))
