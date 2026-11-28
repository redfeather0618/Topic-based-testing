"""日期的明示曆法與事件範圍；只讀原文，不從案號或資料夾補值。"""
import re

def calendar_reference(chunks,chunk_id,position):
    from .dates import DATE_RE,compact_map
    target=next(c for c in chunks if c['snippet_id']==chunk_id)
    found=[]
    for c in sorted(chunks,key=lambda c:(c['page'],c['start'])):
        if (c['page'],c['start'])>(target['page'],target['start']):break
        text,indices=compact_map(c['text']);limit=position if c['snippet_id']==chunk_id else len(text)
        for m in DATE_RE.finditer(text[:limit]):
            if not m['calendar']:continue
            lo,hi=indices[m.start()],indices[m.end()-1]+1
            found.append({'marker':m['calendar'],'snippet_id':c['snippet_id'],'page':c['page'],'start':c['start']+lo,'end':c['start']+hi,'quote':c['text'][lo:hi]})
    return found[-1] if found else None

def event_scope(context,start,end,role):
    before=context[max(0,start-80):start];after=context[end:end+400]
    if role=='evaluation_submitted' and re.search(r'申請人(?:前|曾|先前|前曾)(?:於)?$',before):return 'prior_application'
    if role=='complaint':
        rejected=bool(re.search(r'(?:未載明訊息時間|未表明[^。；]{0,15}申訴[^。；]{0,8}意思)',after) and re.search(r'本中心(?:實)?(?:難憑採|不採|難以採信)',after))
        if rejected:return 'rejected_complaint_claim'
    return 'current_event'

def current_receipt_conflict(chunks,candidates):
    """本件提出括號收文與後段同件收文重述相矛盾；不替文件改正日期。"""
    if len({e['normalized_date'] for e in candidates})<2:return False
    text=''.join(re.sub(r'\s','',c['text']) for c in chunks)
    intro=re.search(r'本件申請人於[^。；]{0,80}提出評議申請[（(]本中心於([^）)]{1,35})收文[）)]',text)
    if intro is None:return False
    later=re.search(r'本中心於[^。；]{1,35}始收受申請人提出之評議申請',text[intro.end():])
    return later is not None and not re.search(r'另案|另次|再次[^。；]{0,30}評議|第二次[^。；]{0,30}評議',text[intro.end():intro.end()+later.start()])
