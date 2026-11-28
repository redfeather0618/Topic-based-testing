"""細表語意衝突與逐欄Evidence防護；只報錯，不改模型答案。"""
import re


def flat(text):return re.sub(r'\s','',text)


def silent_nonacceptance(text):
    """期限內未表明與明示拒絕分開；一般法條引句不當個案。"""
    text=flat(text)
    text=re.sub(r'(?:按|規定(?:略謂|謂|為|[:：])?)[「『][^」』]*[」』]','',text)
    return bool(re.search(r'(?:未|逾期未)[^。；]{0,50}(?:回覆|表示|表明)[^。；]{0,28}(?:接受|拒絕|同意)[^。；]{0,30}不成立',text))


def explicit_no_difference(text):
    text=flat(text)
    return bool(re.search(r'請求標的.{0,12}事實.{0,8}理由.{0,12}(?:並無二致|均相同|完全相同)|(?:新增|差異|變更).{0,12}(?:均無|並無|不存在)|(?:並無|沒有)(?:新增|差異|變更)',text))


def semantic_flags(code,fields,evidence,chunks,proposal=None):
    flags=[]
    support=lambda field:flat('\n'.join(e['quote'] for e in evidence if field in e['fields']))
    if code=='R03' and fields['先行申訴缺失類型']=='無本案先行申訴紀錄':
        text=flat('\n'.join(c['text'] for c in chunks))
        named=re.search(r'向[A-Za-z○\u4e00-\u9fff]{1,28}(?:銀行|人壽|保險公司|證券公司)(?:股份有限公司)?(?:提出|為)申訴',text)
        denied=re.search(r'相對人.{0,25}(?:未有|並無|無|未見|未接獲).{0,25}申訴(?:之)?(?:任何)?(?:資料|紀錄)',text)
        if named and denied:flags.append('COMPLAINT_SUBTYPE_CONFLICT:先行申訴缺失類型')
    if code=='R03' and fields['先行申訴缺失類型']=='既有申訴未涵蓋本 Case':
        text=flat('\n'.join(c['text'] for c in chunks))
        if not re.search(r'(?:未包含|未涵蓋|不包含|不在).{0,16}申訴範圍|申訴(?:內容|範圍).{0,16}(?:未包含|未涵蓋|不含)|新增.{0,25}(?:未申訴|未包含|未涵蓋)',text):
            flags.append('COMPLAINT_SCOPE_NOT_ESTABLISHED:先行申訴缺失類型')
    if code=='R03' and proposal and 'complaint_checks' in proposal:
        checks=proposal['complaint_checks'];keys={'prior_complaint','before_evaluation','covers_case','target','opponent_received','source_snippet_ids'}
        valid=isinstance(checks,dict) and set(checks)==keys
        if valid:
            valid=all(checks[k] in ('YES','NO','UNCLEAR') for k in keys-{'target','source_snippet_ids'}) and checks['target'] in ('本案相對人','其他金融服務業','UNCLEAR')
            refs=checks['source_snippet_ids'];valid=valid and isinstance(refs,list) and bool(refs) and all(isinstance(x,str) and x in {c['snippet_id'] for c in chunks} for x in refs)
        if not valid:flags.append('INVALID_COMPLAINT_CHECKS:先行申訴缺失類型')
        else:
            prior=all(checks[k]=='YES' for k in ('prior_complaint','before_evaluation','covers_case'))
            label=fields['先行申訴缺失類型']
            if (label=='無本案先行申訴紀錄' and prior) or (label=='先行申訴對象非本案相對人' and not(prior and checks['target']=='其他金融服務業' and checks['opponent_received']=='NO')):
                flags.append('COMPLAINT_CHECKS_CONFLICT:先行申訴缺失類型')
    if code=='R07':
        difference=fields['本案新增／差異事項']
        if difference=='無重要差異' and not explicit_no_difference(support('本案新增／差異事項')):
            flags.append('DIFFERENCE_NOT_ESTABLISHED:本案新增／差異事項')
        basis=fields['同一事件判斷基礎'] or ''
        if '金融商品或服務／法律關係相同' in basis:
            text=support('同一事件判斷基礎')
            if not re.search(r'(?:同一|相同|同)(?:一份|一張|之)?(?:保單|契約|金融商品|商品|金融服務|法律關係)|(?:保單|契約|金融商品|金融服務|法律關係).{0,12}(?:相同|同一)|(?:保險契約|保單|法律關係)[、，及與\u4e00-\u9fff]{0,18}與前案無明顯不同',text):
                flags.append('SAME_EVENT_BASIS_SUPPORT_REVIEW:同一事件判斷基礎')
        result=fields['前案終結情形'];text=support('前案終結情形')
        if result=='明示拒絕而不成立' and (silent_nonacceptance(text) or re.search(r'(?:逾期未|未獲|未).{0,25}回覆.{0,25}(?:視為|拒絕|不成立)',text)):
            flags.append('PRIOR_RESULT_NOT_EXPLICIT:前案終結情形')
        if result=='未表示接受而不成立' and not silent_nonacceptance(text):
            flags.append('PRIOR_RESULT_FIELD_EVIDENCE_REVIEW:前案終結情形')
    return flags


def text_repair_context(code,candidate,chunks,errors):
    from .pipeline import validate_proposal
    values,_,_=validate_proposal(code,candidate,chunks)
    generic={'INVALID_SAME_EVENT_BASIS':'同一事件判斷基礎','PRIOR_RESULT_EVIDENCE_REVIEW':'前案終結情形','UNSUPPORTED_SUMMARY_NUMBER':'既有程序處理內容','PROCEDURE_EVIDENCE_REVIEW':'既有程序類型','COMPLAINT_EVIDENCE_REVIEW':'先行申訴缺失類型'}
    target=set()
    for error in errors:
        if ':' in error and error.split(':',1)[1] in values:target.add(error.split(':',1)[1])
        elif error in generic:target.add(generic[error])
        else:target.update(values)
    kept={k:v for k,v in values.items() if v is not None and k not in target}
    explanations={
        'COMPLAINT_SUBTYPE_CONFLICT':'原文可見向具名金融服務業提出申訴，但本案相對人否認收受；請逐項核對申訴時間、對象、範圍及收受，不得直接歸成沒有任何先行申訴，也不可只憑名稱不同自動選類型C。',
        'COMPLAINT_SCOPE_NOT_ESTABLISHED':'原文沒有足以證明原申訴範圍與本Case不同的比較；申訴對象不同不是Case範圍不同。請讀PDF首頁相對人身分，與原文實際申訴對象核對，不能把對象差異誤當新增請求。',
        'PRIOR_RESULT_NOT_EXPLICIT':'逾期未回覆而視為拒絕，不是明示拒絕；核對前案當事人實際是否表明拒絕，不得只看拒絕二字。',
        'COMPLAINT_CHECKS_CONFLICT':'先以本次提出評議日與本件申訴日核對before_evaluation，評議後才申訴必為NO；不要為配合類型而改事實。申訴事實核對與選定類型矛盾；請先逐欄核對complaint_checks，再選正式類型，不能把向其他業者的本Case先行申訴當成不存在。',
        'DIFFERENCE_NOT_ESTABLISHED':'原文認定同一事件，不代表已確認沒有新增證據或理由。未具體描述前後差異時依規則填無法判斷；僅明確認定無重要差異才可填該值。',
        'SAME_EVENT_BASIS_SUPPORT_REVIEW':'逐個核對多值依據；僅同一事件／同段住院不能自行增加相同商品或法律關係的輔助依據。',
        'PRIOR_RESULT_FIELD_EVIDENCE_REVIEW':'前案終結情形必須綁到含個案終結事實的片段，不能只綁法條，亦不能借用另一欄的引用。'}
    messages=[]
    for error in errors:
        message={'error':error,'explanation':explanations.get(error.split(':')[0],'修正此欄及其原文綁定，保留其他已檢查欄位。')}
        if error.startswith('COMPLAINT_CHECKS_CONFLICT'):
            message['source_candidates']=[{'snippet_id':c['snippet_id'],'quote':c['text']} for c in chunks if re.search(r'評議|申訴',c['text'])]
        if code=='R08' and error.startswith(('SUMMARY_CURRENT_EVENT_MISSING','SUMMARY_CONCISENESS_REVIEW','SUMMARY_SUPPORT_REVIEW','SUMMARY_SCOPE_MISSING','SUMMARY_SCOPE_CONDITION_MISSING','SUMMARY_REQUEST_SCOPE_MISSING','SUMMARY_SELECTION_REQUIRED','SUMMARY_SELECTION_INVALID')):
            from .summaries import summary_candidates
            from .summaries import summary_requirements
            message['required_groups']=summary_requirements(chunks)
            message['source_candidates']=summary_candidates(chunks)
            message['explanation']='依R08-F03／E01，required_groups每個非空群組至少選一ID，包括本次current_event_hint；總長不超過300非空白字，用最少句數涵蓋具體事件、限制及本次請求。不能只選泛稱和解或引用法律通則；只修此欄選取，其他已驗證欄位保留。'
        if error.startswith(('PRIOR_RESULT_FIELD_EVIDENCE_REVIEW','PRIOR_RESULT_NOT_EXPLICIT')):
            message['source_candidates']=[{'snippet_id':c['snippet_id'],'quote':c['text']} for c in chunks if re.search(r'(?:未|逾期未).{0,24}(?:回覆|表示|表明).{0,28}(?:接受|拒絕).{0,30}不成立',flat(c['text']))]
        messages.append(message)
    retained_summary=None
    if code=='R08' and 'summary_selection' in candidate and '既有程序處理內容' in kept:
        kept.pop('既有程序處理內容');retained_summary=candidate['summary_selection']
    return {'retained_summary_selection':retained_summary,'previous_candidate':candidate,'retained_fields':kept,'repair_fields':sorted(target),'errors':messages,'instruction':'只修repair_fields，返回完整schema；其餘欄位由伺服器保留。原文明確不足時用規則允許的空白／無法判斷，不捏造。'}


def assemble_text_patch(previous,patch,repair):
    if not isinstance(patch,dict) or not isinstance(patch.get('fields'),dict):return patch,{'candidate_assembled':False}
    kept=repair.get('retained_fields',{});merged={**patch,'fields':{**patch['fields'],**kept}}
    if repair.get('retained_summary_selection') is not None:
        merged['summary_selection']=repair['retained_summary_selection']
        merged['fields']['既有程序處理內容']=None
    from .pipeline import evidence_anchors
    anchors=evidence_anchors(patch.get('evidence',[]),merged['fields'])
    previous_anchors=evidence_anchors(previous.get('evidence',[]),previous.get('fields',{}))
    if anchors is None or previous_anchors is None:return patch,{'candidate_assembled':False}
    anchors=list(anchors)
    for anchor in previous_anchors:
        selected=[f for f in anchor.get('fields',[]) if f in kept]
        if selected:
            value={**anchor,'fields':selected}
            if value not in anchors:anchors.append(value)
    merged['evidence']=anchors
    if isinstance(patch.get('missing'),list):merged['missing']=[f for f in patch['missing'] if f not in kept]
    return merged,{'candidate_assembled':True,'retained_fields':sorted(kept),'repair_fields':repair.get('repair_fields',[])}
