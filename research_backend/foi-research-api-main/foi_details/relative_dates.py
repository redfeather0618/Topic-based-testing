"""僅解讀同頁連續來源內明確的「同年M月D日」，保留年份指涉證據。"""
import re
from datetime import date

RELATIVE_RE=re.compile(r'同年(?P<m>\d{1,2})月(?P<d>\d{1,2})日')

def relative_events(chunks):
    from .dates import DATE_RE,CALENDAR_RE,compact_map,chunk_context,roles_at
    found=[]
    for c in chunks:
        local,local_indices=compact_map(c['text'])
        context,offset,group=chunk_context(chunks,c)
        raw_context=''.join(g['text'] for g in group)
        _,context_indices=compact_map(raw_context)
        def spans(lo,hi):
            start,end=context_indices[lo],context_indices[hi-1]+1
            records=[];base=0
            for g in group:
                a,b=max(start-base,0),min(end-base,len(g['text']))
                if a<b:records.append({'snippet_id':g['snippet_id'],'page':g['page'],'start':g['start']+a,'end':g['start']+b,'quote':g['text'][a:b]})
                base+=len(g['text'])
            return records
        for m in RELATIVE_RE.finditer(local):
            pos=offset+m.start();prior=list(DATE_RE.finditer(context[:pos]));anchor=prior[-1] if prior else None
            # 不跨句回溯可能屬其他事件的年份，也不使用案號、路徑年度。
            if anchor and anchor.end()<=context.rfind('。',0,pos):
                between=context[anchor.end():pos]
                if re.search(r'前案|另案|他案|翌年|次年|去年|[一二三四五六七八九十]+、(?:本件|查|經查|據上|按)',between):anchor=None
            if anchor:
                between=context[anchor.end():pos]
                years=re.findall(r'(?<!\d)(\d{1,4})年',between)
                if any(int(y)!=int(anchor['y']) for y in years):anchor=None
            normalized=None;calendar=None;reference=None
            if anchor:
                marker=anchor['calendar'];markers=list(CALENDAR_RE.finditer(context[:anchor.start()]))
                if marker is None and markers:marker=markers[-1][0]
                from .date_observations import calendar_reference
                declaration=calendar_reference(chunks,c['snippet_id'],max(0,m.start()))
                if marker is None and declaration:marker=declaration['marker']
                year=int(anchor['y'])
                if marker=='民國' and year<1912:year+=1911;calendar='ROC'
                elif marker in ('西元','公元') or (marker is None and year>=1912):calendar='CE'
                if calendar:
                    try:normalized=date(year,int(m['m']),int(m['d'])).isoformat()
                    except ValueError:pass
                if normalized:reference={'raw_date':anchor[0],'normalized_year':year,'calendar':calendar,'calendar_source':declaration,'source_spans':spans(anchor.start(),anchor.end())}
            lo,hi=local_indices[m.start()],local_indices[m.end()-1]+1
            source={'page':c['page'],'start':c['start']+lo,'end':c['start']+hi,'quote':c['text'][lo:hi]}
            roles=roles_at(context,pos,pos+len(m[0]))
            if re.match(r'(?:之)?(?:前|後)',context[pos+len(m[0]):]):roles=[]
            for role in roles or [None]:
                found.append({'event_type':role,'raw_date':m[0],'snippet_id':c['snippet_id'],'normalized_date':normalized,'calendar':calendar,'validation_status':'source_and_role_checked' if normalized and role else 'needs_review','source':source,'year_reference':reference,'resolution':'explicit_same_year','context_quote':raw_context,'context_snippet_ids':[g['snippet_id'] for g in group]})
    return found
