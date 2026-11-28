"""不受理文件的單Case政策；承接文件分類，不推論新代碼或人工批准。"""
import copy
import re
from .core import CODES,compact,source_chunks

POLICY_VERSION='inadmissible-one-case-v1'


def summary_options(chunks):
    """補足有主張、無『請求』二字的原文選項，不產生新的案情敘述。"""
    from .requests import request_options
    options=request_options(chunks)
    seen={(o['text'],o['snippet_id']) for o in options}
    for c in chunks:
        if c.get('context_role')!='case_fact':continue
        text=compact(c['text'])
        for m in re.finditer(r'(?:申請人(?:主張|陳稱)|其主張(?:略)?以[：:]?|主張向相對人申請)[^。；]{4,238}',text):
            if m.end()==len(text) or text[m.end()] not in '。；':continue
            value=m[0].strip('「」『』：:，,。；; ')
            value=re.split(r'惟本中心|然本中心|惟經查|經查|從而|準此',value,maxsplit=1)[0].rstrip('，,')
            if not re.search(r'給付|返還|退還|理賠|請領|申請.{2,35}保險金|豁免|退費',value):continue
            if (value,c['snippet_id']) not in seen:
                options.append({'text':value,'snippet_id':c['snippet_id'],'kind':'claim_summary'});seen.add((value,c['snippet_id']))
    return options


def current_summary_options(chunks):
    """前案請求不冒充本案；有多個不同實體選項時交由複核，不自選其一。"""
    mapping={c['snippet_id']:c for c in chunks};prefixes={};prefix=''
    for c in chunks:
        prefixes[c['snippet_id']]=prefix;prefix+=compact(c['text'])
    result=[]
    for o in summary_options(chunks):
        # 新補簡述須有實際救濟內容；程序動作、病名及保單名稱不能代替請求。
        if o['kind']=='procedure':continue
        direct=r'請求(?!權|內容|事項|範圍|標的|目的|為何)|要求|聲請|則請|本件求償標的|行為(?:應)?無效|不應收取|追討|理應還本|抵還債務|訴求欲重新認定|應.{0,12}(?:給付|賠償|補還|返還|退還|理賠|豁免)'
        actions=list(re.finditer(r'(?:申請(?!人)|請領).{0,30}(?:保險金|理賠)',o['text']))
        actions=[m for m in actions if not re.search(r'(?:尚未|並未|未曾|沒有|未|不曾|不得再|不得|不再)(?:向[^，。；]{0,20})?$',o['text'][:m.start()])]
        declared=o.get('origin')=='explicit_request_column' and bool(re.search(r'保險理賠|^申請[^。；]{0,20}(?:身故|失能|醫療|理賠)',o['text']))
        if not re.search(direct,o['text']) and not actions and not declared:continue
        if re.search(r'未(?:提出|載明|具體說明).{0,8}(?:具體)?請求|無從得知.{0,10}請求',o['text']):continue
        if re.search(r'請求(?:內容|事項|標的|範圍)?.{0,12}(?:不明確|不明|無從確定)',o['text']):continue
        if re.search(r'(?:已|業已)(?:獲|經)?(?:全額|全部)(?:理賠|給付)',o['text']) and not re.search(direct,o['text']):continue
        if re.fullmatch(r'請求(?:資料|內容|標的|目的|為何|事項)',o['text']):continue
        c=mapping[o['snippet_id']];text=compact(c['text']);at=text.find(o['text'])
        if at<0:continue
        if re.search(r'(?:無從|無法)(?:確切)?得知其?$',text[max(0,at-20):at]):continue
        # 適格權利人的一般法理與中心否定結論，並非申請人的請求原文。
        if re.search(r'始得向相對人$|始得.{0,12}$',text[max(0,at-35):at]):continue
        if re.search(r'實與上開規定有間|然相對人實非|自無.{0,20}義務',o['text']):continue
        if re.match(r'要求(?:申請人|他|她)|請求(?:已獲滿足|難謂|尚難謂|，均不應准許)',o['text']):continue
        if re.search(r'(?:不|未|不再|並不|不得|無意)$',text[:at]):continue
        if re.search(r'不(?:會|再)?以[^。；]{0,45}$',text[:at]):continue
        if re.search(r'欠缺法律依據|(?:請求[^。；]{0,70})(?:無理由|為無理由)',o['text']):continue
        if re.match(r'請求[^。；]{0,30}[，,](?:必以|須以|應以).{0,100}(?:為斷|為要件)',o['text']):continue
        context=prefixes[o['snippet_id']]+text[:at]
        context=re.sub(r'「[^」]*」|『[^』]*』','',context)
        old=[m.start() for m in re.finditer(r'前案|另案|先前案件',context)]
        current=[m.start() for m in re.finditer(r'本件|本案|本次|此次|本中心[^。；]{0,60}收受[^。；]{0,20}評議|申請人[^。；]{0,45}(?:提出|提起)[^。；]{0,10}評議',context)]
        if old and (not current or old[-1]>current[-1]):continue
        result.append(o)
    # 完整原文自帶主備位條件時，不能再把其中一肢獨立成無條件請求。
    alternatives=[o for o in result if re.search(r'若|如',o['text']) and re.search(r'則請|則請求',o['text'])]
    result=[o for o in result if not any(o is not full and o['snippet_id']==full['snippet_id'] and o['text'] in full['text'] for full in alternatives)]
    # 同一來源已保留較完整原句時，不把內嵌的理賠動作算成第二個請求。
    return [o for o in result if not any(o['text']!=full['text'] and o['snippet_id']==full['snippet_id'] and o['text'] in full['text'] for full in result)]


def request_parts(content,chunks):
    """按原文選項還原簡述；選項內自帶分號不被錯拆成新請求。"""
    from functools import lru_cache
    options=sorted({compact(o['text']) for o in summary_options(chunks)},key=len,reverse=True)
    @lru_cache(maxsize=None)
    def split(text):
        for option in options:
            if text==option:return (option,)
            if text.startswith(option+'；'):
                tail=split(text[len(option)+1:])
                if tail:return (option,*tail)
        return ()
    return list(split(compact(content)))


def applies(sections):
    header=compact(''.join(sp['text'] for sec in sections.get('sections',[]) if sec.get('kind')=='header' for sp in sec.get('spans',[])))
    return bool(re.search(r'金融消費評議中心不受理決定(?:書)?(?=【|申請人|相對人|$)',header))


def _anchor(sp,field):
    return {'field':field,'snippet_id':f"{field}-p{sp['page']}-{sp['start']}",
            'page':sp['page'],'start':sp['start'],'end':sp['end'],'quote':sp.get('text',sp.get('quote',''))}


def document_case(classification,sections,*,previous=None,human=None):
    if not applies(sections):return None
    human_conflict=human is not None and (len(human.get('cases',[]))!=1 or human['cases'][0].get('case_count')!=1)
    if human is not None and not human_conflict:
        # 原人工的Case與檢核紀錄只讀保留，衝突另列，不自行重寫。
        return copy.deepcopy(human)
    doc=classification['document_id']
    if sections.get('document_id')!=doc or sections.get('pdf_sha256')!=classification.get('pdf_sha256'):
        raise ValueError('DOCUMENT_POLICY_SOURCE_MISMATCH')
    numbers=classification.get('analysis_case_numbers') or classification.get('case_numbers',[])
    codes=classification.get('r_codes',[]);uncertain=classification.get('uncertain_codes',[])
    if (len(set(codes))!=len(codes) or not set(codes+uncertain)<=set(CODES) or set(codes)&set(uncertain)):
        raise ValueError('DOCUMENT_POLICY_INVALID_CODES')
    disposition=[sp for sec in sections.get('sections',[]) if sec.get('kind')=='disposition' for sp in sec.get('spans',[])]
    text=compact(''.join(sp['text'] for sp in disposition))
    result='不受理' if re.search(r'不(?:予|予以|應|得)?受理',text) and not re.search(r'(?<!不)(?:應予|准予|予以)受理',text) else 'UNCLEAR'
    errors=[];evidence=[_anchor(sp,'case_result') for sp in disposition]
    if human_conflict:errors.append('HUMAN_CASE_POLICY_CONFLICT')
    labels={c:'YES' if c in codes else 'UNCLEAR' if c in uncertain else 'NO' for c in CODES}
    if result=='UNCLEAR':
        errors.append('DOCUMENT_RESULT_REVIEW_REQUIRED')
        labels={c:'UNCLEAR' if c in codes+uncertain else 'NO' for c in CODES}
    for ev in classification.get('evidence',[]):
        for code in ev.get('r_codes',[]):
            if code in codes+uncertain:evidence.append(_anchor(ev,code))
    if len(numbers)!=1:errors.append('COMBINED_DOCUMENT_IDENTIFIER')
    if not codes and result=='不受理':errors.append('INADMISSIBLE_WITHOUT_CONFIRMED_CODE')
    errors.extend('DOCUMENT_CODE_STILL_UNCERTAIN:'+code for code in uncertain)
    errors.extend('DOCUMENT_CLASSIFICATION_REVIEW:'+str(value) for value in classification.get('review_reasons',[]))
    if classification.get('status')=='needs_review' and not classification.get('review_reasons',[]):errors.append('DOCUMENT_CLASSIFICATION_REVIEW_REQUIRED')
    # 只沿用可在本案原文核對的既有簡述；沒有可靠簡述時留空，不編造請求。
    chunks=source_chunks(sections);parts=[];content_refs=[]
    for scope in (previous or {}).get('cases',[]):
        content=scope.get('case_content')
        if not content:continue
        refs=[e for e in scope.get('evidence',[]) if e.get('field')=='case_content']
        selected=[c for c in chunks if any(e['page']==c['page'] and e['start']<=c['start'] and e['end']>=c['end'] for e in refs) and c.get('context_role')=='case_fact']
        fragments=request_parts(content,selected)
        if not fragments:continue
        for part in fragments:
            if part not in parts:parts.append(part)
        for c in selected:
            a=_anchor(c,'case_content')
            if a not in content_refs:content_refs.append(a)
    content='；'.join(parts) or None
    if content is None:
        options=current_summary_options(chunks)
        substantive=[o for o in options if o['kind']!='procedure']
        choices=substantive or options
        distinct=list(dict.fromkeys(o['text'] for o in choices))
        # 僅消除逐字被其他選項完整包含的重複，不做語意猜補或截斷。
        distinct=[v for v in distinct if not any(v!=other and v in other for other in distinct)]
        same_source=len({o['snippet_id'] for o in choices if o['text'] in distinct})==1
        explicit_multiple=1<len(distinct)<=3 and same_source and all(re.match(r'請求|要求相對人|聲請',p) for p in distinct)
        if len(distinct)==1 or explicit_multiple or (choices and not substantive):
            parts=distinct if explicit_multiple else [distinct[0]];content='；'.join(parts)
            ids={o['snippet_id'] for o in choices if o['text'] in parts}
            content_refs=[_anchor(c,'case_content') for c in chunks if c['snippet_id'] in ids]
    if content is None:errors.append('CASE_CONTENT_REVIEW_REQUIRED')
    evidence.extend(content_refs)
    case={'case_id':f'{numbers[0]}-C1' if len(numbers)==1 else None,'draft_scope_id':'S01','case_count':1,
          'case_content':content,'case_result':result,'r_code_results':labels,
          'final_r_codes':[c for c in CODES if labels[c]=='YES'],'condition':None,'evidence':evidence,
          'validation_errors':list(dict.fromkeys(errors)),'formal_case_mapping':False,'human_review_status':'not_performed'}
    value={'document_id':doc,'pdf_sha256':classification['pdf_sha256'],'case_policy':POLICY_VERSION,
            'policy_authority':'maintainer_conversation_20261124','result_source':'document_policy_projection',
            'status':'needs_review' if errors else 'validated_draft','cases':[case],
            'validation_errors':list(dict.fromkeys(errors)),'new_model_calls':0,'formal_case_mapping':False,
            'human_review_status':'not_performed','policy_content_parts':parts}
    if human_conflict:value['original_human_reference']=copy.deepcopy(human)
    return value


def validate_document_case(value,classification,sections):
    """獨立檢查文件政策與來源；內容／款次待確認不等於Case數待確認。"""
    errors=[]
    try:
        expected=document_case(classification,sections)
        if expected is None:return ['DOCUMENT_POLICY_TYPE_MISMATCH']
        if value.get('case_policy')!=POLICY_VERSION or value.get('document_id')!=classification['document_id']:
            return ['DOCUMENT_POLICY_IDENTITY_MISMATCH']
        if len(value.get('cases',[]))!=1:return ['DOCUMENT_POLICY_CASE_COUNT_MISMATCH']
        case=value['cases'][0];baseline=expected['cases'][0]
        for key in ('case_id','draft_scope_id','case_count','case_result','r_code_results','final_r_codes','condition','formal_case_mapping','human_review_status'):
            if case.get(key)!=baseline[key]:errors.append('DOCUMENT_POLICY_FIELD_MISMATCH:'+key)
        required=[e for e in baseline['evidence'] if e['field']!='case_content']
        if [e for e in case.get('evidence',[]) if e['field']!='case_content']!=required:errors.append('DOCUMENT_POLICY_EVIDENCE_MISMATCH')
        parts=value.get('policy_content_parts',[]);quotes=[compact(e['quote']) for e in case.get('evidence',[]) if e['field']=='case_content']
        if case.get('case_content')!=('；'.join(parts) or None) or any(compact(p) not in ''.join(quotes) for p in parts):errors.append('DOCUMENT_POLICY_CONTENT_MISMATCH')
        content_chunks=[]
        for ev in case.get('evidence',[]):
            if ev['field']!='case_content':continue
            content_chunks.extend(c for c in source_chunks(sections) if c.get('context_role')=='case_fact' and c['page']==ev['page'] and ev['start']<=c['start'] and ev['end']>=c['end'])
            if not any(c.get('context_role')=='case_fact' and c.get('kind') in ('reasons','facts','claims') and c['page']==ev['page'] and c['start']<=ev['start']<ev['end']<=c['end'] and c['text'][ev['start']-c['start']:ev['end']-c['start']]==ev['quote']
                       for c in source_chunks(sections)):
                errors.append('DOCUMENT_POLICY_CONTENT_ANCHOR_MISMATCH')
        if parts and request_parts(case['case_content'],content_chunks)!=parts:errors.append('DOCUMENT_POLICY_CONTENT_NOT_REQUEST')
        required_errors=set(expected['validation_errors'])-{'CASE_CONTENT_REVIEW_REQUIRED'}
        if not case.get('case_content'):required_errors.add('CASE_CONTENT_REVIEW_REQUIRED')
        if not required_errors<=set(value.get('validation_errors',[])):errors.append('DOCUMENT_POLICY_REVIEW_REASON_DROPPED')
        if value.get('status')!=('needs_review' if value.get('validation_errors') else 'validated_draft'):errors.append('DOCUMENT_POLICY_STATUS_MISMATCH')
        if value.get('pdf_sha256')!=classification['pdf_sha256']:errors.append('DOCUMENT_POLICY_PDF_MISMATCH')
        if value.get('formal_case_mapping') is not False or value.get('human_review_status')!='not_performed':errors.append('DOCUMENT_POLICY_APPROVAL_FORBIDDEN')
    except (ValueError,KeyError,TypeError):errors.append('DOCUMENT_POLICY_INVALID')
    return errors
