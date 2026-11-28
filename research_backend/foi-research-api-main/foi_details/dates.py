"""原文日期事件驗證與選值。曆法、角色、日期順位分開；不從案號補日期。"""
import re
from datetime import date

CONTRACT_VERSION='date-events-v8'
ROLES=('complaint_registered','complaint','evaluation_submitted','center_received','complaint_received','business_reply','reply_received')
ROLE_FIELDS={'complaint':'申訴日期','evaluation_submitted':'評議日期','center_received':'評議中心收文日期','complaint_received':'金融服務業收受申訴日期','business_reply':'相對人回覆日期','reply_received':'申請人收受處理結果日期'}
DATE_RE=re.compile(r'(?<!\d)(?:(?P<calendar>民國|西元|公元)(?:[（(<〈]下同[）)>〉])?)?(?P<y>\d{1,4})(?:年|[./-])(?P<m>\d{1,2})(?:月|[./-])(?P<d>\d{1,2})日?(?!\d)')
CALENDAR_RE=re.compile(r'民國|西元|公元')


def compact(text):return re.sub(r'\s','',text)

def compact_map(text):
    indices=[i for i,c in enumerate(text) if not c.isspace()]
    return ''.join(text[i] for i in indices),indices


def chunk_context(chunks,chunk):
    """只合併同頁且座標相接的片段，缺口不可補字或跨來源拼接。"""
    ordered=sorted((c for c in chunks if c['page']==chunk['page']),key=lambda c:c['start'])
    center=next(i for i,c in enumerate(ordered) if c['snippet_id']==chunk['snippet_id']);lo=hi=center
    while lo>0 and ordered[lo-1].get('end',ordered[lo-1]['start']+len(ordered[lo-1]['text']))==ordered[lo]['start']:lo-=1
    while hi+1<len(ordered) and ordered[hi].get('end',ordered[hi]['start']+len(ordered[hi]['text']))==ordered[hi+1]['start']:hi+=1
    group=ordered[lo:hi+1];prefix=sum(len(compact(c['text'])) for c in ordered[lo:center])
    return compact(''.join(c['text'] for c in group)),prefix,group


def role_context(chunks,chunk):
    """僅在頁尾當事人欄、次頁頁碼及收文動作斷詞均可核對時接續比對。

    日期仍在原chunk定位；此視圖只供角色查核，不能拿來重建原文座標。
    """
    text,offset,group=chunk_context(chunks,chunk)
    # 回覆處理結果跨頁斷詞：只移除可核對的次頁頁碼，不跨未知頁面或座標缺口。
    first=group[0]
    if first['start']==0:
        header=re.match(r'\s*-第'+str(first['page'])+r'頁，共\d+頁-\s*\n',first['text'])
        prevs=[c for c in chunks if c['page']==first['page']-1]
        if header and prevs:
            prev=max(prevs,key=lambda c:c['end']);left,_,preceding=chunk_context(chunks,prev)
            right=text[len(compact(header[0])):]
            if left.endswith('回覆處') and right.startswith('理結果'):
                return left+right,len(left)+offset-len(compact(header[0])),preceding+group
    if any(c['page']==chunk['page'] and c['start']>=group[-1]['end'] for c in chunks):return text,offset,group
    raw=''.join(c['text'] for c in group)
    furniture=re.search(r'\n申\s*請\s*人\s',raw)
    if not furniture:return text,offset,group
    tail=compact(raw[furniture.start():])
    if not re.fullmatch(r'申請人[^。；：]{1,100}(?:住|設)詳卷相對人[^。；：]{1,150}(?:住|設)詳卷(?:法定代理人[^。；：]{1,80}住(?:同上|詳卷))?',tail):return text,offset,group
    nxt=next((c for c in chunks if c['page']==chunk['page']+1 and c['start']==0),None)
    if nxt is None:return text,offset,group
    header=re.match(r'\s*(?:-第'+str(nxt['page'])+r'頁，共\d+頁-|'+str(nxt['page'])+r')\s*\n',nxt['text'])
    if header is None:return text,offset,group
    right,_,following=chunk_context(chunks,nxt)
    left=compact(raw[:furniture.start()]);right=right[len(compact(header[0])):]
    # 必須是收文動作本身跨頁斷詞，不將任意兩段因頁碼相鄰而拼成句子。
    boundary=len(left[-35:]);joined=left[-35:]+right[:35]
    if not any(m.start()<boundary<m.end() for m in re.finditer(r'(?:收受|收到)(?:申請人)?(?:提出之)?評議申請',joined)):return text,offset,group
    return left+right,offset,group+following


def corroborated_receipt_year(context,start,end):
    """同件申請書的括號收文日，須有當年完整同角色重述才解消省年。

    不接受同月日巧合、他案、另次申請、不同年份或來源缺口。
    """
    md=re.fullmatch(r'(\d{1,2})月(\d{1,2})日',context[start:end])
    if md is None or not re.search(r'提出評議申請書[（(]本中心於$',context[:start]):return False
    if not context[end:].startswith('收文'):return False
    prior=list(DATE_RE.finditer(context[:start]));anchor=prior[-1] if prior else None
    if anchor is None or not re.fullmatch(r'向本中心提出評議申請書[（(]本中心於',context[anchor.end():start]):return False
    if not context[:anchor.start()].endswith('本件申請人於'):return False
    candidates=[]
    for full in DATE_RE.finditer(context,end):
        if (full['y'],int(full['m']),int(full['d']))!=(anchor['y'],int(md[1]),int(md[2])):continue
        between=context[end:full.start()]
        if re.search(r'前案|另案|他案|另次|再次|第二次|補正|補充',between):continue
        if not between.endswith('本中心於') or not re.match(r'(?:始)?收受申請人提出之評議申請',context[full.end():]):continue
        if 'center_received' in roles_at(context,full.start(),full.end()):candidates.append(full)
    return len(candidates)==1


def roles_at(text,start,end):
    """檢查日期所在句的動作，避免只因同段同時出現幾個事件就混用。"""
    previous=list(DATE_RE.finditer(text[:start]));begin=max(0,start-60,previous[-1].end() if previous else 0)
    before=text[begin:start]
    following=DATE_RE.search(text,end);after=text[end:min(len(text),end+95,following.start() if following else len(text))]
    head=re.split(r'[，,。；;（(）)]|同(?:年(?:月)?|月)\d',after,maxsplit=1)[0]
    roles=[]
    # 同一句『分別於D透過A及於D透過B向相對人提出申訴』保留兩次提出。
    tail=text[end:]
    coordinated=bool(re.match(r'透過[^。；]{0,110}(?:及於|以及於)',tail) and re.search(r'向相對人提出申訴',tail[:180]))
    if coordinated:roles.append('complaint')
    cleaned=re.sub(r'(民國|西元|公元)(?:[（(]下同[）)])?','',before)
    if re.search(r'(?:未|尚未|並未|不曾)(?:曾)?(?:於|在)?$',cleaned):return roles
    if re.search(r'(?:提出.{0,12}評議|申請評議|向.{0,10}提出評議)',head) or re.search(r'評議(?:提出|申請)(?:日期|日)(?:為|係|[:：])?$',before):roles.append('evaluation_submitted')
    receipt=bool(re.search(r'收文|收受.{0,10}評議|送達.{0,5}本中心|到達.{0,5}本中心',head))
    subject=before.rfind('申請人')>before.rfind('本中心')
    complaint_only=before.rfind('申訴')>before.rfind('評議') and '評議' not in head
    if receipt and not complaint_only and ('本中心' in before or '本中心' in head or '評議' in head) and not (subject and re.search(r'收受.{0,10}(?:結果|回覆)',head)):roles.append('center_received')
    if re.search(r'提出申訴|向.{0,12}申訴|移交.{0,20}(?:申訴|處理)|寄.{0,12}(?:申訴|郵件|EMAIL)',head,re.I) or (re.search(r'申訴(?:日期|日)(?:為|係|[:：])?$|郵件日期為$',before) and ('申訴' in before+after or '郵件' in before)):roles.append('complaint')
    if 'center_received' in roles and re.search(r'(?:收文|收受|送達|到達)',head):roles=[r for r in roles if r!='evaluation_submitted']
    business_subject=bool(re.search(r'相對人|該公司|業者|金融服務業',re.split(r'[，,。；;]',before)[-1]))
    center_notice=bool(re.search(r'本中心(?:於)?$',cleaned) and re.search(r'通知申請人.{0,25}補正',head))
    if center_notice:roles=[r for r in roles if r!='complaint']
    if re.match(r'(?:為)?申訴立案|立案',head):roles.append('complaint_registered')
    if (re.search(r'收受.{0,10}申訴',head) and re.search(r'業者|相對人|金融服務業',before+head)):roles.append('complaint_received')
    if re.search(r'收受申訴之日[（(]即(?:民國(?:[（(]下同[）)])?)?$',before) and not re.search(r'如|若|假設|無法確認',before):roles.append('complaint_received')
    business_subject=bool(re.search(r'相對人|該公司|業者|金融服務業',re.split(r'[，,。；;]',before)[-1]))
    actor=re.split(r'[，,。；;]',before)[-1]
    applicant_actor=actor.rfind('申請人')>max(actor.rfind('相對人'),actor.rfind('該公司'),actor.rfind('業者'),actor.rfind('金融服務業'))
    center_actor=actor.rfind('本中心')>max(actor.rfind('相對人'),actor.rfind('該公司'),actor.rfind('業者'),actor.rfind('金融服務業'))
    reply_actor=not applicant_actor and not center_actor
    explicit_delivery=bool(re.search(r'相對人(?:最後)?回覆送達日[:：]?$',before))
    bare_reply=business_subject and bool(re.match(r'(?:再次|再度|另行)?(?:以.{0,45}函)?(?:回覆|回函|函覆|覆函)',head))
    if reply_actor and (bare_reply or re.search(r'函覆|回覆.{0,15}(?:處理|結果|申訴)|告以.{0,20}(?:決定|結果)|告知.{0,20}(?:決定|結果)',head)) and not re.search(r'收受|收到',head):roles.append('business_reply')
    if re.search(r'回覆(?:陳述|答辯)意見|提出(?:陳述|答辯)意見',head):roles=[r for r in roles if r!='business_reply']
    delivery_context=re.split(r'[。；]',text[max(0,start-250):start])[-1]
    if re.search(r'投遞成功',head) and re.search(r'(?:函|函覆|回覆)[^。；]{0,50}(?:申訴|處理結果|決定)',delivery_context) and not re.search(r'通知[^。；]{0,30}補正',delivery_context):roles.append('reply_received')
    receipt_question=bool(re.search(r'(?:詢問|確認).{0,12}(?:是否|有無)',before+head)) or bool(re.search(r'(?:尚未|並未|未|沒有)(?:曾)?(?:收受|收到|接獲)',head))
    if not receipt_question and ((re.search(r'收受.{0,15}(?:結果|回覆|函)|收到.{0,15}(?:結果|回覆)|送達.{0,10}申請人',head) and ('申請人' in before or '申請人' in head)) or re.search(r'電話.{0,25}告(?:以|知).{0,20}(?:決定|結果)',head)):roles.append('reply_received')
    phone_delivered=bool(re.search(r'電話.{0,6}回覆申請人.{0,8}(?:申訴)?處理結果',head))
    adopted=bool(re.search(r'申請人(?:至遲)?(?:須|應).{0,8}(?:於|自)(?:接獲|收受)前開.{0,10}申訴處理結果.{0,12}(?:60|六十)日',text))
    phone_disputed=bool(re.search(r'否認.{0,15}(?:當日|同日|接獲|收受|收到)|(?:尚無法|無法|難以|未能)確認.{0,8}(?:實際)?(?:收受|接獲|收到)(?:日期|時間)?|(?:收受|接獲)日期.{0,8}(?:不明|無法確認)',text))
    if phone_delivered and adopted and not phone_disputed and not receipt_question and 'reply_received' not in roles:roles.append('reply_received')
    if explicit_delivery:
        roles=[r for r in roles if r!='business_reply']
        if 'reply_received' not in roles:roles.append('reply_received')
    # 補正資料的收件並不是原評議申請的收件或提出。
    if re.search(r'收文[（(]申請人(?:提出)?(?:補正|補充)(?:資料|文件)?',after) or re.search(r'(?:收受|提出|送達)[^。；]{0,30}(?:評議)?補正(?:資料|文件|函|書)',head) or re.search(r'(?:補正(?:資料|文件|函|書)?|補充(?:資料|文件|函|書))[（(]本中心(?:於)?(?:民國(?:[（(]下同[）)])?)?$',before):
        roles=[r for r in roles if r not in ('center_received','evaluation_submitted')]
    return roles


def incomplete_events(chunks):
    """找出原文本身缺年月日的事件，不能因模型省略就當作不存在。"""
    from .relative_dates import relative_events
    resolved={(e['snippet_id'],e['raw_date'],e['event_type']) for e in relative_events(chunks) if e['validation_status']=='source_and_role_checked'}
    found=[]
    pattern=re.compile(r'(?<!\d)(?:\d{1,4}年\d{1,2}月|\d{1,2}月\d{1,2}日)(?!\d)')
    for c in chunks:
        text=compact(c['text']);complete=list(DATE_RE.finditer(text))
        for m in pattern.finditer(text):
            if re.match(r'(?:之)?(?:前|後)',text[m.end():]):continue
            if any(d.start()<=m.start() and m.end()<=d.end() for d in complete):continue
            for role in roles_at(text,m.start(),m.end()):
                if (c['snippet_id'],'同年'+m[0],role) in resolved:continue
                context,offset,_=role_context(chunks,c)
                pos=offset+m.start();earlier=list(DATE_RE.finditer(context[:pos]))
                if role=='center_received' and corroborated_receipt_year(context,pos,offset+m.end()):continue
                same_year=context[max(0,pos-2):pos]=='同年'
                md=re.fullmatch(r'(\d{1,2})月(\d{1,2})日',m[0])
                if same_year and md and earlier:
                    anchor_year=earlier[-1]['y']
                    corroborated=any(d['y']==anchor_year and (int(d['m']),int(d['d']))==tuple(map(int,md.groups())) and role in roles_at(context,d.start(),d.end()) for d in DATE_RE.finditer(context))
                    if corroborated:continue
                found.append({'event_type':role,'raw_date':m[0],'snippet_id':c['snippet_id']})
    return found


def source_has_submission(chunks):
    text=compact('\n'.join(c['text'] for c in chunks))
    from .relative_dates import relative_events
    return any('evaluation_submitted' in roles_at(text,m.start(),m.end()) for m in DATE_RE.finditer(text)) or any(e['event_type']=='evaluation_submitted' for e in incomplete_events(chunks)) or any(e['event_type']=='evaluation_submitted' and e['validation_status']=='source_and_role_checked' for e in relative_events(chunks))


def resolve_dates(code,events,chunks,*,start_type=None):
    fields={'申訴日期':None,'評議日期':None,'相隔日數':None} if code=='R04' else dict.fromkeys(('金融服務業收受申訴日期','相對人回覆日期','申請人收受處理結果日期','評議中心收文日期','可確認相隔日數'))
    errors=[];audits=[];selection={};valid=[];chunkmap={c['snippet_id']:c for c in chunks}
    if not isinstance(events,list) or len(events)>30:return {'fields':fields,'events':[],'errors':['DATE_EVENT_SCHEMA'],'selection':selection}
    from .relative_dates import relative_events
    relative=relative_events(chunks)
    prefix='';prefixes={}
    for c in chunks:prefixes[c['snippet_id']]=prefix;prefix+=compact(c['text'])+'\n'
    for item in events:
        if not isinstance(item,dict) or set(item)-{'event_type','raw_date','snippet_id','condition_note'} or item.get('event_type') not in ROLES or not isinstance(item.get('raw_date'),str) or len(item['raw_date'])>128 or not isinstance(item.get('snippet_id'),str) or item.get('snippet_id') not in chunkmap or not isinstance(item.get('condition_note',''),str) or len(item.get('condition_note',''))>1000:
            errors.append('DATE_EVENT_SCHEMA');continue
        role=item['event_type'];raw=compact(item['raw_date']);entry={**item,'normalized_date':None,'validation_status':'needs_review'};audits.append(entry)
        if raw.startswith('同年'):
            choices=[e for e in relative if e['raw_date']==raw and e['snippet_id']==item['snippet_id']]
            match=next((e for e in choices if e['event_type']==role),None)
            if not choices:errors.append('DATE_RAW_NOT_IN_SOURCE:'+role)
            elif match is None:errors.append('DATE_EVENT_ROLE_MISMATCH:'+role)
            elif match['validation_status']!='source_and_role_checked':errors.append('DATE_RELATIVE_REFERENCE_UNKNOWN:'+role)
            else:
                entry.update(match);valid.append(entry)
            continue
        m=DATE_RE.fullmatch(raw)
        if not m:errors.append('DATE_INCOMPLETE:'+role);continue
        chunk=chunkmap[item['snippet_id']];text,indices=compact_map(chunk['text'])
        full_dates=list(DATE_RE.finditer(text))
        positions=[hit.start() for hit in re.finditer(re.escape(raw),text) if any(hit.start() in (m.start(),m.start('y')) and hit.end() in (m.end(),m.end()-1 if m[0].endswith('日') else m.end()) for m in full_dates)]
        if not positions:errors.append('DATE_RAW_NOT_IN_SOURCE:'+role);continue
        context,context_offset,context_chunks=role_context(chunks,chunk)
        if any(re.match(r'(?:之)?(?:前|後)',context[context_offset+p+len(raw):]) for p in positions):
            errors.append('DATE_RELATIVE_REFERENCE_UNKNOWN:'+role);continue
        matches=[p for p in positions if role in roles_at(context,context_offset+p,context_offset+p+len(raw))]
        if not matches:
            entry['observed_event_types']=sorted({r for p in positions for r in roles_at(context,context_offset+p,context_offset+p+len(raw))})
            errors.append('DATE_EVENT_ROLE_MISMATCH:'+role);continue
        pos=matches[0];before=prefixes[item['snippet_id']]+text[:pos]
        marker=m['calendar'];calendar_evidence=marker
        if marker is None:
            markers=list(CALENDAR_RE.finditer(before))
            if markers:marker=markers[-1][0];calendar_evidence=before[max(0,markers[-1].start()-5):markers[-1].end()+12]
        year,month,day=int(m['y']),int(m['m']),int(m['d'])
        if marker=='民國' and m['calendar'] is None and year>=1912:
            errors.append('DATE_CALENDAR_CONFLICT:'+role);continue
        if marker=='民國':year+=1911;calendar='ROC'
        elif marker in ('西元','公元') or year>=1912:calendar='CE'
        else:errors.append('DATE_CALENDAR_UNKNOWN:'+role);continue
        try:normalized=date(year,month,day).isoformat()
        except ValueError:errors.append('DATE_INVALID_VALUE:'+role);continue
        start=indices[pos];end=indices[pos+len(raw)-1]+1
        entry.update(normalized_date=normalized,calendar=calendar,calendar_evidence=calendar_evidence,validation_status='source_and_role_checked',source={'page':chunk['page'],'start':chunk['start']+start,'end':chunk['start']+end,'quote':chunk['text'][start:end]},context_quote=''.join(c['text'] for c in context_chunks),context_snippet_ids=[c['snippet_id'] for c in context_chunks])
        valid.append(entry)
    from .date_policy import conditional_prefix,explicit_selection
    from .date_observations import event_scope,current_receipt_conflict
    for entry in valid:
        context=compact(entry.get('context_quote',''));pos=context.find(compact(entry['raw_date']))
        entry['conditional']=conditional_prefix(context,pos) if pos>=0 else False
        entry['event_scope']=event_scope(context,pos,pos+len(compact(entry['raw_date'])),entry['event_type']) if pos>=0 else 'unconfirmed'
    coverage={role:set() for role in ROLES}
    for c in chunks:
        local=compact(c['text']);context,offset,_=role_context(chunks,c)
        for m in DATE_RE.finditer(local):
            if re.match(r'(?:之)?(?:前|後)',context[offset+m.end():]) or conditional_prefix(context,offset+m.start()):continue
            marker=m['calendar'];markers=list(CALENDAR_RE.finditer(prefixes[c['snippet_id']]+local[:m.start()]))
            if marker is None and markers:marker=markers[-1][0]
            year=int(m['y'])+(1911 if marker=='民國' else 0)
            key=(year,int(m['m']),int(m['d']))
            for role in roles_at(context,offset+m.start(),offset+m.end()):
                if event_scope(context,offset+m.start(),offset+m.end(),role)=='current_event':coverage[role].add(key)
    for e in relative:
        if e['validation_status']=='source_and_role_checked' and not conditional_prefix(compact(e.get('context_quote','')),compact(e.get('context_quote','')).find(compact(e['raw_date']))):
            d=date.fromisoformat(e['normalized_date']);coverage[e['event_type']].add((d.year,d.month,d.day))
    incomplete_roles={e['event_type'] for e in incomplete_events(chunks)}
    null_reasons={}
    def pick(role):
        field=ROLE_FIELDS.get(role,role)
        if role in incomplete_roles:
            null_reasons[field]='原文日期不完整'
            errors.append('DATE_SOURCE_INCOMPLETE:'+role);return None
        candidates=[e for e in valid if e['event_type']==role and not e.get('conditional') and e.get('event_scope')=='current_event']
        values={e['normalized_date'] for e in candidates}
        observed=coverage[role]
        extracted={(date.fromisoformat(v).year,date.fromisoformat(v).month,date.fromisoformat(v).day) for v in values}
        if observed-extracted:errors.append('DATE_EVENT_MISSING:'+role)
        invalid=any(e['event_type']==role and e['validation_status']!='source_and_role_checked' for e in audits)
        selected=explicit_selection(chunks,role,candidates)
        if selected is not None and not invalid:
            selection[field]={'event_type':role,'normalized_date':selected,'basis':'中心明示選定'}
            return selected
        if len(observed)>1 or len(values)>1:
            context=''.join(e.get('context_quote','') for e in candidates)
            conflict=bool(re.search(r'同一(?:事件|次|筆)[^。；]{0,20}(?:日期矛盾|日期衝突)|該次[^。；]{0,18}(?:矛盾|衝突)|日期[^。；]{0,15}(?:互相矛盾|記載矛盾)',context))
            conflict=conflict or (role=='center_received' and current_receipt_conflict(chunks,candidates))
            distinct=bool(re.search(r'再次|再度|另次|兩次|分別|又於|先後|第二次',context))
            null_reasons[field]='同一事件日期衝突' if conflict else '多筆事件未選定' if distinct else '同類事件日期關係未明'
            if conflict:errors.append('DATE_SAME_EVENT_CONFLICT:'+role)
            elif not distinct or role not in ('complaint','business_reply'):errors.append('DATE_EVENT_AMBIGUOUS:'+role)
            return None
        if invalid:
            null_reasons[field]='事件尚未通過來源驗證';return None
        if not values:null_reasons[field]='申訴主張未獲中心採認，實際日期未載' if any(e['event_type']==role and e.get('event_scope')=='rejected_complaint_claim' for e in valid) else '僅條件式日期，未證實實際事件' if any(e['event_type']==role and e.get('conditional') for e in valid) else '原文未載' if not observed else '原文明載但尚未完整擷取'
        return next(iter(values)) if values else None
    if code=='R04':
        if observed_events(chunks,'complaint') and not any(e['event_type']=='complaint' for e in audits):errors.append('DATE_EVENT_MISSING:complaint')
        fields['申訴日期']=pick('complaint');submitted=pick('evaluation_submitted')
        registered=observed_events(chunks,'complaint_registered')
        if registered:
            if not any(e['event_type']=='complaint_registered' for e in valid):errors.append('DATE_EVENT_MISSING:complaint_registered')
            # 提出與立案是不同事件；未有明示起算選定時不得任取其一。
            combined=coverage['complaint']|coverage['complaint_registered']
            if len(combined)>1 and '申訴日期' not in selection:
                fields['申訴日期']=None;null_reasons['申訴日期']='多筆事件未選定'
        any_submitted=any(e['event_type']=='evaluation_submitted' for e in audits) or source_has_submission(chunks)
        if any_submitted:
            fields['評議日期']=submitted;selection['評議日期']='evaluation_submitted'
            if submitted is None and not any(e['event_type']=='evaluation_submitted' for e in audits):errors.append('DATE_EVENT_MISSING:evaluation_submitted')
        else:fields['評議日期']=pick('center_received');selection['評議日期']='center_received' if fields['評議日期'] else None
        if fields['申訴日期'] and fields['評議日期']:
            n=(date.fromisoformat(fields['評議日期'])-date.fromisoformat(fields['申訴日期'])).days
            if n<0:errors.append('DATE_ORDER_CONFLICT')
            else:fields['相隔日數']=n
            if n>=30:errors.append('R04_DAY_BOUNDARY_REVIEW')
    else:
        # 原文明載的R05日期若被模型漏抽，回饋漏項；不由規則代填模型事件。
        for role in ('complaint_received','business_reply','reply_received','center_received'):
            if observed_events(chunks,role) and not any(e['event_type']==role for e in audits):
                errors.append('DATE_EVENT_MISSING:'+role)
        for role,field in ROLE_FIELDS.items():
            if field in fields:fields[field]=pick(role)
        if start_type=='收受申訴處理結果' and fields['申請人收受處理結果日期'] and fields['評議中心收文日期']:
            n=(date.fromisoformat(fields['評議中心收文日期'])-date.fromisoformat(fields['申請人收受處理結果日期'])).days
            if n<0:errors.append('DATE_ORDER_CONFLICT')
            else:fields['可確認相隔日數']=n
    from .date_policy import annotate_policy
    return annotate_policy(code,chunks,{'fields':fields,'events':audits,'errors':list(dict.fromkeys(errors)),'selection':selection,'null_reasons':null_reasons})

def observed_events(chunks,role):
    """只用於找漏抽／順位線索，不直接補進模型事件。"""
    found=[]
    for c in chunks:
        text=compact(c['text']);context,offset,_=role_context(chunks,c)
        for m in DATE_RE.finditer(text):
            if not re.match(r'(?:之)?(?:前|後)',context[offset+m.end():]) and role in roles_at(context,offset+m.start(),offset+m.end()):found.append({'event_type':role,'raw_date':m[0],'snippet_id':c['snippet_id']})
    from .relative_dates import relative_events
    for e in relative_events(chunks):
        if e['event_type']==role and e['validation_status']=='source_and_role_checked':
            found.append({k:e[k] for k in ('event_type','raw_date','snippet_id')})
    return found


def repair_context(code,candidate,chunks,errors):
    result=resolve_dates(code,candidate.get('date_events',[]),chunks,start_type=candidate.get('fields',{}).get('60日期限起算類型'))
    blocked={e.split(':',1)[1] for e in errors if ':' in e and e.split(':',1)[1] in ROLES}
    verified=[e for e in result['events'] if e['validation_status']=='source_and_role_checked' and e['event_type'] not in blocked]
    verified_roles={e['event_type'] for e in verified}
    from .pipeline import validate_proposal
    checked_fields,_,field_errors=validate_proposal(code,candidate,chunks)
    blocked_fields={e.split(':',1)[1] for e in field_errors if ':' in e}
    verified_fields={k:v for k,v in checked_fields.items() if v is not None and k not in blocked_fields and not k.endswith('日期') and k not in ('相隔日數','可確認相隔日數')}
    repair_fields=sorted({e.split(':',1)[1] for e in errors if ':' in e and e.split(':',1)[1] in candidate.get('fields',{})})
    target=set()
    for error in errors:
        suffix=error.split(':',1)[-1]
        if suffix in ROLES:target.add(suffix)
        else:
            target.update(r for r,f in ROLE_FIELDS.items() if f==suffix)
    if code=='R04' and any(e.startswith('DATE_EVENT_ROLE_MISMATCH:') for e in errors) and observed_events(chunks,'complaint') and not any(e['event_type']=='complaint' for e in result['events']):target.add('complaint')
    if code=='R04' and result['fields']['評議日期'] is None and source_has_submission(chunks):target.add('evaluation_submitted')
    target-=verified_roles
    messages=[]
    for error in errors:
        if error.startswith('DATE_EVENT_ROLE_MISMATCH:'):
            role=error.split(':',1)[1];wrong=[e for e in result['events'] if e['event_type']==role and e['validation_status']!='source_and_role_checked']
            messages.append({'error':error,'explanation':'原文該日期的動作與標示事件不符；致電／聯絡日不是業者收受申訴日，立案日屬complaint_registered；沒有明載收受不得當作complaint_received，不要以一般提出申訴日或聯絡日替代。','observed':wrong,'source_candidates':observed_events(chunks,role)})
        elif error.startswith('DATE_EVENT_MISSING:'):
            role=error.split(':',1)[1];messages.append({'error':error,'explanation':'原文明載此事件，請依片段補抽原文日期，不要以另一日期替代。','source_candidates':observed_events(chunks,role)})
        elif error.startswith('DATE_RAW_NOT_IN_SOURCE:'):
            role=error.split(':',1)[1];messages.append({'error':error,'explanation':'日期字串不在原文中；不得自行加民國／西元前綴，也不得刪掉下同或改寫年月日。請從source_candidates逐字抄錄，再核對snippet_id，曆法由程式處理。','source_candidates':observed_events(chunks,role)})
        elif error.startswith('DATE_CALENDAR_UNKNOWN:'):messages.append({'error':error,'explanation':'請檢視原文前文的民國／西元及下同宣告；曆法由程式驗證，不要自行換算或因格式不同聲稱日期缺失。'})
        elif error.startswith('DATE_INCOMPLETE:'):messages.append({'error':error,'explanation':'需完整原文年月日；只修正抄錄，不得猜補。'})
        else:messages.append({'error':error,'explanation':'只修正此項；保留已驗證的其他欄位與事件。'})
    return {'previous_candidate':candidate,'unresolved_events':[e for e in result['events'] if e['validation_status']!='source_and_role_checked' and any(e.get('event_type')==x['event_type'] and compact(e.get('raw_date',''))==x['raw_date'] and e.get('snippet_id')==x['snippet_id'] for x in incomplete_events(chunks))],'verified_events':verified,'verified_fields':{**{k:v for k,v in result['fields'].items() if v is not None},**verified_fields},'retained_fields':verified_fields,'repair_fields':repair_fields,'repair_event_types':sorted(target),'errors':messages,'instruction':'只補修repair_event_types及repair_fields；已驗證事件與非日期欄位由伺服器保留，不需重抽。若事件本身有矛盾，維持待確認，不得刪掉另一個日期湊唯一答案。'}


def assemble_patch(previous,patch,repair):
    """合併已驗證來源元件與模型修補，原始回答另存，不冒稱模型完整重答。"""
    if not isinstance(patch,dict):return patch,{'retained_from_previous_attempt':0}
    kept=[{k:v for k,v in e.items() if k in ('event_type','raw_date','snippet_id','condition_note')} for e in repair['verified_events']]
    kept_roles={e['event_type'] for e in kept};requested=set(repair['repair_event_types'])
    incoming=patch.get('date_events',[])
    if not isinstance(incoming,list):return patch,{'retained_from_previous_attempt':0}
    changed=[e for e in incoming if isinstance(e,dict) and e.get('event_type') not in kept_roles]
    unresolved=[{k:v for k,v in e.items() if k in ('event_type','raw_date','snippet_id','condition_note')} for e in repair.get('unresolved_events',[])]
    combined=kept+changed
    for e in unresolved:
        if e not in combined:combined.append(e)
    merged={**patch,'date_events':combined}
    if isinstance(patch.get('fields'),dict):
        merged['fields']={**patch['fields'],**repair.get('retained_fields',{})}
    retained=set(repair.get('retained_fields',{}))
    if isinstance(patch.get('missing'),list):merged['missing']=[f for f in patch['missing'] if f not in retained]
    # 通用證據沿用真實片段引用，去重；不建立或改寫引文。
    anchors=[]
    for a in previous.get('evidence',[])+patch.get('evidence',[]):
        if a not in anchors:anchors.append(a)
    merged['evidence']=anchors
    return merged,{'retained_from_previous_attempt':len(kept),'retained_unresolved_events':len(unresolved),'retained_fields':sorted(retained),'retained_event_types':sorted(kept_roles),'requested_event_types':sorted(requested),'new_event_count':len(changed),'candidate_assembled':True}
