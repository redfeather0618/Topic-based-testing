"""人工細表修訂驗證；共用來源、日期、enum，不套模型輸出契約。"""
import re
from datetime import date
from .contract import FIELDS,ENUMS
from .pipeline import CALCULATED,STARTS,BASIS,snippets
from .dates import observed_events,resolve_dates,ROLE_FIELDS,source_has_submission
from .guards import semantic_flags
from .registry import fail

def validate_revision(body,baseline,source,prior):
    code=baseline['r_code'];calculated=CALCULATED.get(code);editable=set(FIELDS[code])-{calculated}
    values=body['proposed_fields']
    if set(values)!=editable:fail(422,'invalid_detail_fields','須提供此碼全部可編輯欄位；計算欄不可手填')
    if any(v is not None and (not isinstance(v,str) or not v.strip() or len(v)>2000) for v in values.values()):fail(422,'invalid_detail_fields','欄位必須為文字或空白')
    if not set(body['null_reasons'])<=editable or not set(body['change_reasons'])<=editable:fail(422,'invalid_detail_fields','空白或修改理由含未知欄位')
    if any(not v.strip() or len(v)>2000 for v in body['change_reasons'].values()):fail(422,'change_reason_required','修改理由不可空白或過長')
    if any(not v.strip() or len(v)>2000 for v in body['unresolved_reasons']):fail(422,'invalid_unresolved_reason','未解事項不可空白或過長')
    for k,v in values.items():
        if v!=prior.get(k) and not body['change_reasons'].get(k):fail(422,'change_reason_required','每個修改欄位須附理由')
    flags=[];fields={**values};anchors=[];sections=source['sections']
    for e in body['evidence']:
        if e['document_id']!=baseline['document_id'] or e['pdf_sha256']!=baseline['pdf_sha256'] or e['section_sha256']!=baseline['section_sha256']:fail(422,'invalid_detail_evidence','引文不是此PDF與章節版本')
        if not set(e['field_names'])<=set(FIELDS[code]):fail(422,'invalid_detail_evidence','引文欄位不屬於此細表')
        valid=any(sp['page']==e['page'] and sp['start']<=e['start']<e['end']<=sp['end'] and sp['text'][e['start']-sp['start']:e['end']-sp['start']]==e['quote'] for s in sections['sections'] if s['kind']=='reasons' for sp in s['spans'])
        if not valid:fail(422,'invalid_detail_evidence','引文字元、頁碼或座標與原文不符')
        anchors.append({'page':e['page'],'start':e['start'],'end':e['end'],'quote':e['quote'],'fields':e['field_names'],'context_role':e['context_role']})
    enum_field={'R03':'先行申訴缺失類型','R05':'60日期限起算類型','R07':'前案終結情形','R08':'既有程序類型'}.get(code)
    if enum_field and fields[enum_field] not in (STARTS if code=='R05' else ENUMS[code]):flags.append('FIELD_UNRESOLVED:'+enum_field if fields[enum_field] is None else 'INVALID_ENUM:'+enum_field)
    if code=='R07' and fields.get('同一事件判斷基礎'):
        parts=fields['同一事件判斷基礎'].split(';')
        if len(set(parts))!=len(parts) or not set(parts)<=set(BASIS):flags.append('INVALID_SAME_EVENT_BASIS')
    chunks=snippets(sections,include_header=code in ('R03','R04','R05'))
    resolved=None
    if code in ('R04','R05'):
        roles=('complaint','complaint_registered','evaluation_submitted','center_received') if code=='R04' else ('complaint_received','business_reply','reply_received','center_received')
        events=[e for role in roles for e in observed_events(chunks,role)]
        resolved=resolve_dates(code,events,chunks,start_type=fields.get('60日期限起算類型'))
        for error in resolved['errors']:
            if error.startswith(('DATE_EVENT_AMBIGUOUS:','DATE_SOURCE_INCOMPLETE:','DATE_SAME_EVENT_CONFLICT:')):
                role=error.split(':')[1];field=ROLE_FIELDS[role]
                if code=='R04' and role=='center_received':
                    if not source_has_submission(chunks):field='評議日期'
                    else:continue
                if field in fields:flags.append('DATE_POLICY_PENDING:'+field)
    for field,value in fields.items():
        if value is None:
            why=body['null_reasons'].get(field)
            legal_absence=(field.endswith('日期') or (code in ('R02','R06','R09') and field=='適用條件')) and why=='legal_absence'
            if not legal_absence:
                flags.append(('DATE_POLICY_PENDING:' if why=='pending_policy' else 'FIELD_UNRESOLVED:')+field)
            elif resolved and resolved['fields'].get(field) is not None:flags.append('AVAILABLE_DATE_OMITTED:'+field)
            continue
        support=[e for e in anchors if field in e['fields'] and (e['context_role']!='statute_template' or (code=='R09' and field=='適用依據'))]
        if not support:flags.append('FIELD_EVIDENCE_MISSING:'+field)
        if field.endswith('日期'):
            try:
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):raise ValueError()
                date.fromisoformat(value)
            except ValueError:flags.append('INVALID_DATE:'+field);continue
            if not resolved or resolved['fields'].get(field)!=value:flags.append('DATE_VALUE_CONFLICT:'+field)
    from .contract import NEW_CODES
    if code in NEW_CODES:
        from .procedures import check_values,chunks_for
        flags.extend(check_values(code,fields,anchors,all_chunks=chunks_for(sections)))
    flags.extend(semantic_flags(code,fields,anchors,chunks))
    if calculated:
        fields[calculated]=None
        if code=='R04' and fields['申訴日期'] and fields['評議日期']:
            try:
                n=(date.fromisoformat(fields['評議日期'])-date.fromisoformat(fields['申訴日期'])).days
                fields[calculated]=n
                if n<0:flags.append('DATE_ORDER_CONFLICT')
                elif n>=30:flags.append('R04_DAY_BOUNDARY_REVIEW')
            except ValueError:pass
        if code=='R05' and fields['60日期限起算類型']=='收受申訴處理結果' and fields['申請人收受處理結果日期'] and fields['評議中心收文日期']:
            try:
                n=(date.fromisoformat(fields['評議中心收文日期'])-date.fromisoformat(fields['申請人收受處理結果日期'])).days
                if n<0:flags.append('DATE_ORDER_CONFLICT')
                else:fields[calculated]=n
            except ValueError:pass
    if not body['scope_notes'].strip():flags.append('SCOPE_REVIEW_REQUIRED')
    flags.extend('UNRESOLVED:'+v for v in body['unresolved_reasons'])
    return fields,list(dict.fromkeys(flags))
