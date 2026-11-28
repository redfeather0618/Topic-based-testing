"""細表候選的結構、enum、日期與逐字原文驗證；不改主表代碼。"""
import hashlib,json,re
from datetime import date
from .contract import FIELDS,ENUMS

CODES=tuple(FIELDS)
VERSION='detail-workflows-v17'
BASIS=('當事人／相對人相同','金融商品或服務／法律關係相同','核心事實／交易事件相同','實質請求目的相同','其他同一性依據')
STARTS=('收受申訴處理結果','30日處理期限屆滿','無法判斷')
CALCULATED={'R04':'相隔日數','R05':'可確認相隔日數'}


def snippets(sections,*,include_header=False):
    from foi_rcode.sections import repair_legacy_closing
    sections=repair_legacy_closing(sections)
    out=[]
    for s in sections.get('sections',[]):
        if s.get('kind')!='reasons' and not(include_header and s.get('kind')=='header'):continue
        for sp in s.get('spans',[]):
            text=sp.get('text','');start=sp.get('start');page=sp.get('page')
            if not isinstance(text,str) or type(start) is not int or type(page) is not int or sp.get('end')!=start+len(text):raise ValueError('INVALID_SECTION_SPAN')
            # 全部判斷理由均保留，僅按連續座標分塊，不截斷全文。
            for offset in range(0,len(text),700):
                part=text[offset:offset+700]
                out.append({'snippet_id':f'p{page}-{start+offset}','page':page,'start':start+offset,'end':start+offset+len(part),'text':part})
    if len({x['snippet_id'] for x in out})!=len(out):raise ValueError('DUPLICATE_SECTION_SPAN')
    return out


def date_value(value):
    if value is None:return None
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}[-/]\d{1,2}[-/]\d{1,2}',value):raise ValueError('DATE_FORMAT')
    return date(*map(int,re.split(r'[-/]',value)))


def date_in_text(value,text):
    d=date_value(value);flat=re.sub(r'\s','',text)
    for year in (d.year,d.year-1911):
        if re.search(fr'(?<!\d){year}(?:年|[./-])0?{d.month}(?:月|[./-])0?{d.day}(?:日)?(?!\d)',flat):return True
    return False


def evidence_anchors(value,allowed):
    """將模型逐欄來源ID轉為既有格式；不猜補缺少的欄或來源。"""
    if isinstance(value,list):return value
    if not isinstance(value,dict) or set(value)!=set(allowed):return None
    if any(not isinstance(refs,list) or not 1<=len(refs)<=5 or any(not isinstance(r,str) for r in refs) or len(set(refs))!=len(refs) for refs in value.values()):return None
    return [{'snippet_id':ref,'fields':[field]} for field,refs in value.items() for ref in refs]


def validate_proposal(code,proposal,chunks):
    from .contract import NEW_CODES
    if code in NEW_CODES:
        from .procedures import validate
        return validate(code,proposal,chunks)
    flags=[];fields={k:None for k in FIELDS[code]};evidence=[];allowed=set(fields)
    if not isinstance(proposal,dict) or set(proposal)-{'fields','evidence','missing','date_events','complaint_checks','summary_selection'}:return fields,[],['INVALID_MODEL_SCHEMA']
    values=proposal.get('fields');anchors=evidence_anchors(proposal.get('evidence'),allowed);missing=proposal.get('missing')
    if not isinstance(values,dict) or set(values)!=allowed or not isinstance(anchors,list) or not isinstance(missing,list) or any(not isinstance(v,str) or len(v)>1000 for v in missing):return fields,[],['INVALID_MODEL_SCHEMA']
    if len(anchors)>20:return fields,[],['EVIDENCE_LIMIT']
    for k,v in values.items():
        if v is not None and (not isinstance(v,str) or not v.strip() or len(v)>2000):flags.append('INVALID_FIELD:'+k)
        else:fields[k]=v
    chunkmap={s['snippet_id']:s for s in chunks}
    for a in anchors:
        if not isinstance(a,dict) or set(a)!={'snippet_id','fields'} or not isinstance(a.get('fields'),list) or not set(a['fields'])<=allowed or a.get('snippet_id') not in chunkmap:
            flags.append('INVALID_EVIDENCE_REFERENCE');continue
        sp=chunkmap[a['snippet_id']]
        evidence.append({'snippet_id':sp['snippet_id'],'page':sp['page'],'start':sp['start'],'end':sp['end'],'quote':sp['text'],'fields':a['fields']})
    if code=='R08' and 'summary_selection' not in proposal:
        flags.append('SUMMARY_SELECTION_REQUIRED:既有程序處理內容')
    if 'summary_selection' in proposal:
        if code!='R08':flags.append('INVALID_MODEL_SCHEMA')
        else:
            from .summaries import resolve_summary
            value,anchors,summary_errors=resolve_summary(proposal['summary_selection'],chunks)
            if fields['既有程序處理內容'] is not None:summary_errors.append('SUMMARY_FIELD_MUST_USE_SELECTION:既有程序處理內容')
            fields['既有程序處理內容']=value
            evidence.extend(e for e in anchors if e not in evidence);flags.extend(summary_errors)
    date_result=None
    if code in ('R04','R05') and 'date_events' in proposal:
        from .dates import resolve_dates
        date_result=resolve_dates(code,proposal['date_events'],chunks,start_type=fields.get('60日期限起算類型'))
        for key in date_result['fields']:
            if fields[key] is not None:flags.append('DATE_FIELD_MUST_USE_EVENT:'+key)
        fields.update(date_result['fields']);flags.extend(date_result['errors'])
        from .dates import ROLE_FIELDS
        for event in date_result['events']:
            if event['validation_status']!='source_and_role_checked':continue
            field=ROLE_FIELDS.get(event['event_type'])
            if code=='R04' and event['event_type']=='center_received':field='評議日期' if date_result['selection'].get('評議日期')=='center_received' else None
            if field in fields and fields[field]==event['normalized_date']:
                for sid in event.get('context_snippet_ids',[event['snippet_id']]):
                    c=chunkmap[sid]
                    anchor={'snippet_id':c['snippet_id'],'page':c['page'],'start':c['start'],'end':c['end'],'quote':c['text'],'fields':[field]}
                    if anchor not in evidence:evidence.append(anchor)
    if not evidence:flags.append('EVIDENCE_MISSING')
    calc=CALCULATED.get(code)
    if calc and date_result is None and fields[calc] is not None:flags.append('COMPUTED_FIELD_FROM_MODEL:'+calc)
    if calc and date_result is None:fields[calc]=None
    enum_field={'R03':'先行申訴缺失類型','R05':'60日期限起算類型','R07':'前案終結情形','R08':'既有程序類型'}.get(code)
    if enum_field:
        v=fields[enum_field];valid=STARTS if code=='R05' else ENUMS[code]
        if v is None:flags.append('FIELD_UNRESOLVED:'+enum_field)
        elif v not in valid:flags.append('INVALID_ENUM:'+enum_field)
    if code=='R07' and fields['同一事件判斷基礎']:
        parts=fields['同一事件判斷基礎'].split(';')
        if len(set(parts))!=len(parts) or any(v not in BASIS for v in parts):flags.append('INVALID_SAME_EVENT_BASIS')
    for k,v in fields.items():
        if v is None or k==calc:continue
        supporting=[e['quote'] for e in evidence if k in e['fields']]
        if not supporting:flags.append('FIELD_EVIDENCE_MISSING:'+k)
        if k.endswith('日期'):
            try:
                fields[k]=date_value(v).isoformat()
                if date_result is not None:continue
                if not any(date_in_text(v,t) for t in supporting):flags.append('DATE_NOT_IN_EVIDENCE:'+k)
            except ValueError:flags.append('INVALID_DATE:'+k)
    if code=='R04' and date_result is None and fields['評議日期']:
        from .dates import observed_events,resolve_dates
        observed=observed_events(chunks,'evaluation_submitted')
        if observed:
            expected=resolve_dates('R04',observed,chunks)['fields']['評議日期']
            if expected and fields['評議日期']!=expected:flags.append('DATE_EVENT_PRIORITY_CONFLICT:評議日期')
    try:
        if code=='R04' and fields['申訴日期'] and fields['評議日期']:
            n=(date_value(fields['評議日期'])-date_value(fields['申訴日期'])).days;fields['相隔日數']=n
            if n<0:flags.append('DATE_ORDER_CONFLICT')
            elif n>=30:flags.append('R04_DAY_BOUNDARY_REVIEW')
        if code=='R05' and fields['60日期限起算類型']=='收受申訴處理結果' and fields['申請人收受處理結果日期'] and fields['評議中心收文日期']:
            n=(date_value(fields['評議中心收文日期'])-date_value(fields['申請人收受處理結果日期'])).days
            if n<0:flags.append('DATE_ORDER_CONFLICT')
            else:fields['可確認相隔日數']=n
    except (ValueError,TypeError):pass
    # 原文位置正確不代表支持模型摘要。先阻止可確定的捏造，剩餘語意仍需人工。
    evidence_text='\n'.join(e['quote'] for e in evidence)
    compact=re.sub(r'[，,\s]','',evidence_text)
    if code=='R08':
        kind=fields['既有程序類型']
        patterns={'法院判決確定':r'(?:判決.{0,30}確定|確定.{0,10}判決)','和解成立':r'(?:和解.{0,30}(?:成立|達成)|(?:成立|達成).{0,30}和解)','評議成立':r'(?:評議.{0,20}成立|成立.{0,20}評議)','調處成立':r'(?:調處.{0,20}成立|成立.{0,20}調處)','調解成立':r'(?:調解.{0,20}成立|成立.{0,20}調解)','仲裁成立':r'(?:仲裁.{0,20}成立|成立.{0,20}仲裁)'}
        if kind in patterns and not re.search(patterns[kind],re.sub(r'\s','',evidence_text)):
            flags.append('PROCEDURE_EVIDENCE_REVIEW')
        summary=fields['既有程序處理內容']
        if summary and any(number not in compact for number in re.findall(r'\d+(?:\.\d+)?',re.sub(r'[,，]','',summary))):flags.append('UNSUPPORTED_SUMMARY_NUMBER')
    if code=='R04' and evidence and not re.search(r'處理中|處理階段|未.{0,15}(?:三十|30)|未完成',re.sub(r'\s','',evidence_text)):flags.append('PROCESSING_STATUS_EVIDENCE_REVIEW')
    if code=='R03' and evidence and not re.search(r'申訴',re.sub(r'\s','',evidence_text)):flags.append('COMPLAINT_EVIDENCE_REVIEW')
    if code=='R07' and fields['前案終結情形'] not in (None,'無法判斷'):
        if fields['前案終結情形']=='撤回' and '撤回' not in evidence_text:flags.append('PRIOR_RESULT_EVIDENCE_REVIEW')
        elif fields['前案終結情形']!='撤回' and '不成立' not in evidence_text:flags.append('PRIOR_RESULT_EVIDENCE_REVIEW')
    from .guards import semantic_flags
    flags.extend(semantic_flags(code,fields,evidence,chunks,proposal))
    summary_field={'R07':'本案新增／差異事項','R08':'既有程序處理內容'}.get(code)
    if summary_field and fields[summary_field]:
        value=fields[summary_field]
        if not (code=='R07' and value in ('無法判斷','無重要差異')):
            # 保守草稿採原句摘錄；能找到片段不等於摘要被片段支持。
            # 引用陣列順序不是PDF順序；依原文座標排序並去除重複來源。
            selected={(e['page'],e['start'],e['end']):e for e in evidence if summary_field in e['fields']}
            source=''.join(e['quote'] for _,e in sorted(selected.items()))
            flatten=lambda t:re.sub(r'[\s，,。；;：:「」『』（）()【】]','',t)
            parts=[flatten(t) for t in re.split(r'[。；;\n]',value) if flatten(t)]
            if not parts or any(part not in flatten(source) for part in parts):flags.append('SUMMARY_SUPPORT_REVIEW:'+summary_field)
    if missing:
        allowed_absences={k for k,v in fields.items() if v is None and (k.endswith('日期') or k==calc)} if code in ('R04','R05') else set()
        resolved_dates={k for k,v in fields.items() if k.endswith('日期') and v is not None and date_result is not None and not any(f.endswith(':'+k) for f in flags)}
        flags.extend('MODEL_UNRESOLVED:'+v for v in missing if v not in allowed_absences and v not in resolved_dates)
    return fields,evidence,list(dict.fromkeys(flags))


def build(result,sections,source,provider):
    doc=result['document_id'];chunks=snippets(sections);items=[]
    if sections.get('document_id')!=doc or sections.get('pdf_sha256')!=result['pdf_sha256']:raise ValueError('DETAIL_SECTION_IDENTITY_MISMATCH')
    matched=[c for c in (source.cases if source else []) if c['annotation_document_id'] in (result.get('analysis_case_numbers') or result.get('case_numbers',[]))]
    codes=sorted((set(result.get('r_codes',[]))|set(result.get('uncertain_codes',[])))&set(CODES))
    for code in codes:
        existing=[c for c in matched if c.get('supported_r_labels',{}).get(code)=='YES' and c.get('details',{}).get(code,{}).get('fields')]
        if existing:
            for case in existing:
                d=case['details'][code]
                items.append({'r_code':code,'case_id':case['case_id'],'case_link_status':'verified_existing_reference' if case.get('source_document_id')==doc else 'unconfirmed','pdf_binding_status':'verified_reference' if case.get('source_document_id')==doc else 'unverified_reference','source_review_completed':(d.get('annotation_status')==d.get('review_status')=='已完成' if code=='R01' else case.get('annotation_status')==case.get('review_status')==d.get('annotation_status')==d.get('review_status')=='已完成'),'formal_case_mapping':False,'result_source':'human_existing','status':'preserved','fields':d['fields'],'evidence':[],'existing_evidence_text':d.get('evidence'),'existing_annotation_status':d.get('annotation_status','unknown'),'existing_review_status':d.get('review_status','unknown'),'existing_annotator':d.get('annotator'),'existing_reviewer':d.get('reviewer'),'main_annotation_status':case.get('annotation_status'),'main_review_status':case.get('review_status'),'human_review_status':'not_performed','qc_flags':([] if case.get('source_document_id')==doc else ['HUMAN_REFERENCE_NOT_BOUND_TO_PDF_VERSION'])+(['MAIN_CLASSIFICATION_REVIEW_REQUIRED'] if code in result.get('uncertain_codes',[]) or result.get('status')=='needs_review' else []),'source_sheet':d.get('source_sheet'),'source_row':d.get('source_row'),'attempts':[],'note':'既有人工資料原樣承接，非本次重新檢核；PDF版本未因此建立正式Case映射。'})
            continue
        item={'r_code':code,'case_id':None,'case_link_status':'unconfirmed','formal_case_mapping':False,'result_source':'automatic_draft','status':'needs_review','fields':dict.fromkeys(FIELDS[code]),'evidence':[],'human_review_status':'not_performed','qc_flags':['CASE_SCOPE_UNCONFIRMED'],'attempts':[]}
        if code in result.get('uncertain_codes',[]) or result.get('status')=='needs_review':item['qc_flags'].append('MAIN_CLASSIFICATION_REVIEW_REQUIRED')
        if matched and not any(c.get('supported_r_labels',{}).get(code)=='YES' for c in matched):item['qc_flags'].append('EXISTING_MAIN_LABEL_CONFLICT')
        if not source or code not in source.rules:item['qc_flags'].append('RULE_SOURCE_UNAVAILABLE')
        elif not chunks:item['qc_flags'].append('REASONS_UNAVAILABLE')
        elif code in result.get('uncertain_codes',[]):item['qc_flags'].append('CODE_NOT_CONFIRMED')
        elif 'EXISTING_MAIN_LABEL_CONFLICT' not in item['qc_flags']:
            try:
                model_chunks=snippets(sections,include_header=True) if code in ('R03','R04','R05') else chunks
                from .contract import NEW_CODES
                if code in NEW_CODES:
                    from .procedures import chunks_for
                    model_chunks=chunks_for(sections)
                candidate=provider(code,model_chunks,source.rules[code])
                task_failures=getattr(candidate,'task_errors',None) or []
                if getattr(candidate,'task_results',None) is not None:
                    item['tasks']=candidate.task_results
                    from .tasks import VERSION as TASK_VERSION
                    item['task_workflow_version']=TASK_VERSION
                if hasattr(candidate,'attempts'):
                    item['attempts']=candidate.attempts;candidate=candidate.proposal
                fields,evidence,flags=validate_proposal(code,candidate,model_chunks)
                flags.extend(f for f in task_failures if f not in flags)
                if item['attempts']:
                    flags.extend(f for f in item['attempts'][-1].get('validation_errors',[]) if f.startswith('REPAIR_') and f not in flags)
                item.update(fields=fields,evidence=evidence);item['qc_flags'].extend(flags)
                item['validation_status']='structure_and_quote_checked' if not flags else 'needs_review'
                item['semantic_adjudication']='not_performed'
                if code in ('R04','R05') and 'date_events' in candidate:
                    from .dates import resolve_dates,CONTRACT_VERSION
                    resolved=resolve_dates(code,candidate['date_events'],chunks,start_type=candidate.get('fields',{}).get('60日期限起算類型'))
                    item.update(date_contract_version=CONTRACT_VERSION,date_events=resolved['events'],date_selection=resolved['selection'],date_null_reasons=resolved['null_reasons'],date_policy=resolved['policy'])
            except Exception:
                item['qc_flags'].append('MODEL_UNAVAILABLE_OR_INVALID')
        if source and code in source.rules:item['procedure_rule_version']=source.rules[code].get('rule_version',source.fingerprint)
        from .validation_summary import summarize
        item['validation_summary']=summarize(item['qc_flags'])
        items.append(item)
    return {'workflow_version':VERSION,'document_id':doc,'pdf_sha256':result['pdf_sha256'],'classification_version':result['version'],'rule_source_version':source.fingerprint if source else None,'rule_source_conflicts':source.conflicts if source else {},'status':'needs_review' if any(i['status']=='needs_review' for i in items) else 'reference_only' if any('HUMAN_REFERENCE_NOT_BOUND_TO_PDF_VERSION' in i['qc_flags'] for i in items) else 'preserved' if items else 'not_applicable','formal_case_mapping':False,'human_review_status':'not_performed','items':items}
