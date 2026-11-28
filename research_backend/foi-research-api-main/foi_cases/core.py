"""共通標註規則、原文片段與獨立Case驗證。"""
import re
from pydantic import BaseModel,ConfigDict,Field,ValidationError
from typing import Literal
from foi_rcode.core import citations

VERSION='case-screening-v11'
CODES=tuple(f'R{i:02}' for i in range(1,10))
LABELS={
 'R01':r'申請不合程式|未.*補正', 'R02':r'非屬(?:因)?金融消費(?:所生之民事)?爭議|不(?:存在|具).*金融消費關係',
 'R03':r'未先.*申訴|未.*提出申訴|先行申訴', 'R04':r'三十日|30日|處理期間尚未屆滿',
 'R05':r'六十日|60日|逾.*期限', 'R06':r'當事人不適格|金融消費者.*身分',
 'R07':r'曾.*申請評議.*不成立|曾.*撤回', 'R08':r'判決確定|調處成立|和解|調解|仲裁|評議成立',
 'R09':r'其他主管機關規定|金融消費評議委員會組織及評議程序辦法',
}

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)

class CodeEvidence(Strict):
    r_code:Literal['R01','R02','R03','R04','R05','R06','R07','R08','R09']
    refs:list[str]=Field(min_length=1,max_length=8)

class Scope(Strict):
    request_quote:str=Field(min_length=4,max_length=400)
    request_refs:list[str]=Field(min_length=1,max_length=8)
    request_parts:list[str]|None=None
    case_result:Literal['受理','不受理','UNCLEAR']
    result_refs:list[str]=Field(min_length=1,max_length=8)
    codes:list[CodeEvidence]=Field(max_length=9)
    condition_quote:str|None
    condition_refs:list[str]=Field(max_length=8)

class Proposal(Strict):
    cases:list[Scope]=Field(min_length=1,max_length=30)
    issues:list[str]=Field(max_length=20)


def compact(text):return re.sub(r'\s+','',text)


def common_rules(source):
    if source is None:raise ValueError('CASE_RULE_SOURCE_UNAVAILABLE')
    sheet=next((s for s in source.snapshot['sheets'] if s['title']=='標註規則與欄位說明'),None)
    if not sheet:raise ValueError('CASE_RULE_SOURCE_UNAVAILABLE')
    rows=[{'source_sheet':sheet['title'],'source_row':i+1,'cells':r} for i,r in enumerate(sheet['values']) if r and (re.fullmatch(r'G(?:0[1-9]|1[01])|R0[1-9]',str(r[0])) or str(r[0]) in ('5','6','7','8'))]
    if {r['cells'][0] for r in rows if str(r['cells'][0]).startswith('G')}!={f'G{i:02}' for i in range(1,12)}:raise ValueError('CASE_RULE_SOURCE_UNAVAILABLE')
    return rows


def source_chunks(sections):
    from foi_details.procedures import chunks_for
    out=[]
    for c in chunks_for(sections):
        text=c['text'];quoted=[(m.start(),m.end()) for m in re.finditer(r'「[^」]*」|『[^』]*』',text)]
        cuts=[m.start() for m in re.finditer(r'就申請人請求[\s\S]{1,70}?(?:乙節|部分)[，,]',text) if not any(a<=m.start()<b for a,b in quoted)] if c.get('context_role')=='case_fact' else []
        bounds=sorted(set([0,len(text),*cuts]))
        for a,b in zip(bounds,bounds[1:]):
            if a==b:continue
            out.append({**c,'snippet_id':f"p{c['page']}-{c['start']+a}",'start':c['start']+a,'end':c['start']+b,'text':text[a:b],'kind':'reasons'})
    for section in sections.get('sections',[]):
        if section['kind'] not in ('header','disposition','facts','claims'):continue
        for s in section['spans']:
            if s['end']!=s['start']+len(s['text']):raise ValueError('INVALID_SECTION_SPAN')
            out.append({**s,'snippet_id':f"{section['kind']}-p{s['page']}-{s['start']}",'kind':section['kind'],'context_role':'case_fact' if section['kind'] in ('facts','claims') else section['kind']})
    out.sort(key=lambda c:(c['page'],c['start']))
    if len({c['snippet_id'] for c in out})!=len(out):raise ValueError('DUPLICATE_SNIPPET_ID')
    return out


def scope_terms(parts):
    terms=set()
    for part in parts:
        part=compact(part);m=re.match(r'就(.{2,40}?)(?:部分|乙節)',part)
        if m:terms.add(m[1])
        for match in re.finditer(r'(?:給付|支付|返還|退還|提供|賠償)([^，,。；「」]{2,40})',part):
            term=re.split(r'共計|合計|新臺幣|乙節|部分|及|暨|並|[0-9（(]',match[1],maxsplit=1)[0]
            term=re.sub(r'^(?:系爭|公司|相對人|該|本件|本案)','',term)
            if len(term)>=2:terms.add(term)
        m=re.search(r'請求([^，,。；「」]{4,30})',part)
        if m:terms.add(m[1])
    return terms-{'資料','費用','款項','公司','本件','申請','請求','評議'}


def validate(value,chunks,numbers,document_codes,uncertain_codes):
    errors=[];cases=[];mapping={c['snippet_id']:c for c in chunks}
    try:p=Proposal.model_validate(value)
    except ValidationError as e:return {'status':'needs_review','cases':[],'validation_errors':['INVALID_CASE_SCHEMA:'+str(e.errors(include_url=False))]}
    def refs(ids,field):
        if len(ids)!=len(set(ids)) or any(i not in mapping for i in ids):errors.append('INVALID_REFERENCE:'+field)
        return [mapping[i] for i in ids if i in mapping]
    def fact(cs):return any(c.get('context_role')=='case_fact' for c in cs)
    from .requests import request_options
    all_options=request_options(chunks);numbered={o['numbered_item']:o['text'] for o in all_options if o.get('numbered_item')}
    required_numbered={k:v for k,v in numbered.items() if sum(other.rsplit('/',1)[0]==k.rsplit('/',1)[0] for other in numbered)>=2}
    seen=set();covered=set();selected_request_parts=set()
    for n,c in enumerate(p.cases,1):
        local=[];start=len(errors)
        req=refs(c.request_refs,'request');res=refs(c.result_refs,'result');cond=refs(c.condition_refs,'condition')
        q=compact(c.request_quote)
        parts=c.request_parts or [c.request_quote]
        selected_request_parts.update(compact(part) for part in parts)
        if any(compact(part).startswith('請求標的') for part in parts):errors.append('CORRECTION_NOTICE_AS_REQUEST')
        if any(re.search(r'給付|支付',part) for part in parts) and any(re.search(r'返還|退還|退回|退處',part) for part in parts) and len(parts)>1:
            errors.append('INDEPENDENT_REQUEST_ACTIONS_REQUIRE_SPLIT_REVIEW')
        if any(re.search(r'給付|支付|返還|退還',part) for part in parts) and any(re.search(r'懲處|裁罰|移送.{0,15}(?:司法|偵辦)',part) for part in parts) and len(parts)>1:
            errors.append('FINANCIAL_AND_ADMINISTRATIVE_REQUESTS_REQUIRE_SPLIT_REVIEW')
        eligible={compact(o['text']) for o in request_options(req)}
        if any(compact(part).strip('「」『』：:，,。；; ') not in eligible for part in parts):errors.append('REQUEST_SCOPE_NOT_ELIGIBLE')
        if c.request_parts and c.request_quote!='；'.join(c.request_parts):errors.append('REQUEST_PARTS_MISMATCH')
        if not fact(req) or not all(any(compact(part) in compact(x['text']) for x in req) for part in parts):errors.append('REQUEST_NOT_IN_SOURCE')
        if q in seen:errors.append('DUPLICATE_REQUEST_SCOPE')
        seen.add(q)
        result_text=compact(''.join(x['text'] for x in res))
        if c.case_result=='不受理' and not re.search(r'不(?:予|予以|應|得)?受理',result_text):errors.append('RESULT_NOT_SUPPORTED')
        if c.case_result=='受理' and (c.codes or not re.search(r'(?<!不)(?:應予|予以|得予|應|准予)受理',result_text)):errors.append('RESULT_CONFLICT')
        if c.case_result=='UNCLEAR' and c.codes:errors.append('UNCLEAR_RESULT_HAS_CODES')
        if c.condition_quote and (not cond or not any(compact(c.condition_quote) in compact(x['text']) for x in cond)):errors.append('CONDITION_NOT_IN_SOURCE')
        selected=[];evidence=[];bad_codes=set();structural_errors=bool(errors[start:])
        for item in c.codes:
            code_start=len(errors)
            code=item.r_code;cs=refs(item.refs,code);text=compact(''.join(x['text'] for x in cs))
            if not fact(cs):errors.append('TEMPLATE_CODE_EVIDENCE:'+code)
            if code not in set(document_codes)|set(uncertain_codes):errors.append('CODE_NOT_IN_DOCUMENT:'+code)
            if code not in citations(text) and not re.search(LABELS[code],text):errors.append('CODE_NOT_SUPPORTED:'+code)
            if len(p.cases)>1:
                terms=scope_terms(parts)
                if not any(x.get('context_role')=='case_fact' and (code in citations(compact(x['text'])) or re.search(LABELS[code],compact(x['text']))) and any(t in compact(x['text']) for t in terms) for x in cs):
                    errors.append(f'CASE_SPECIFIC_CODE_EVIDENCE_REQUIRED:{code}:C{n}')
            if code in selected:errors.append('DUPLICATE_CODE:'+code)
            if len(errors)>code_start:bad_codes.add(code)
            selected.append(code)
        if c.case_result=='不受理' and not selected:errors.append('INADMISSIBLE_WITHOUT_CODE')
        local=errors[start:]
        labels={code:'NO' for code in CODES}
        if c.case_result=='UNCLEAR':labels={code:'UNCLEAR' for code in CODES}
        for code in selected:labels[code]='UNCLEAR' if code in uncertain_codes or structural_errors or code in bad_codes else 'YES'
        for code in selected:
            if labels[code]=='YES':covered.add(code)
        for field,cs in [('case_content',req),('case_result',res),('condition',cond),*[(i.r_code,[mapping[x] for x in i.refs if x in mapping]) for i in c.codes]]:
            for chunk in cs:evidence.append({'field':field,'snippet_id':chunk['snippet_id'],'page':chunk['page'],'start':chunk['start'],'end':chunk['end'],'quote':chunk['text']})
        cases.append({'case_id':f'{numbers[0]}-C{n}' if len(numbers)==1 else None,'draft_scope_id':f'S{n:02}','case_count':len(p.cases),'case_content':re.sub(r'\s+','',c.request_quote),'case_result':c.case_result,'r_code_results':labels,'final_r_codes':[code for code in CODES if labels[code]=='YES'],'condition':c.condition_quote,'evidence':evidence,'validation_errors':local,'formal_case_mapping':False,'human_review_status':'not_performed'})
    for code in document_codes:
        if code not in covered:errors.append('DOCUMENT_CODE_NOT_COVERED:'+code)
    for item,text in required_numbered.items():
        if compact(text) not in selected_request_parts:errors.append('NUMBERED_REQUEST_NOT_COVERED:'+item)
    if len(numbers)!=1:errors.append('COMBINED_DOCUMENT_IDENTIFIER')
    errors += ['SEGMENTATION_UNCLEAR:'+s for s in p.issues]
    for code in uncertain_codes:errors.append('DOCUMENT_CODE_STILL_UNCERTAIN:'+code)
    # 完整性未能確認時，不將候選數量包裝成定案數量。
    if errors:
        for c in cases:c['case_count']=None
    return {'status':'needs_review' if errors else 'validated_draft','cases':cases,'validation_errors':list(dict.fromkeys(errors))}


def human_reference(records,numbers):
    if len(numbers)!=1:return None
    matched=[r for r in records if r['annotation_document_id']==numbers[0]]
    if not matched or any(r.get('annotation_status')!='已完成' or r.get('review_status')!='已完成' or not r.get('case_content') or r.get('case_result') not in ('受理','不受理') for r in matched):return None
    matched.sort(key=lambda r:int(r['case_id'].rsplit('-C',1)[1]))
    if [r['case_id'] for r in matched]!=[f'{numbers[0]}-C{i}' for i in range(1,len(matched)+1)]:return None
    cases=[]
    for n,r in enumerate(matched,1):
        labels={code:r.get('supported_r_labels',{}).get(code) or 'UNCLEAR' for code in CODES}
        cases.append({'case_id':r['case_id'],'draft_scope_id':f'S{n:02}','case_count':len(matched),'case_content':r['case_content'],'case_result':r['case_result'],'r_code_results':labels,'final_r_codes':[c for c in CODES if labels[c]=='YES'],'evidence':[],'condition':None,'validation_errors':['HUMAN_REFERENCE_NOT_NEW_PDF_APPROVAL'],'source_sheet':r['source_sheet'] if 'source_sheet' in r else '01_Case_Screening','source_row':r.get('source_row'),'formal_case_mapping':False,'human_review_status':'not_performed'})
    return {'status':'human_reference','result_source':'human_existing_reference','cases':cases,'validation_errors':['HUMAN_REFERENCE_NOT_NEW_PDF_APPROVAL'],'human_review_status':'not_performed'}
