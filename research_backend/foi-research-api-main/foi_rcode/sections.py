"""依原始行首標題切分章節；保留所有文字與跨頁位置，不判斷R Code。"""
import re
VERSION="sections-v2"
CLOSING_LINE=r'(?m)^[ \t]*中[ \t]*華[ \t]*民[ \t]*國[ \t]*(?:[0-9○〇零一二三四五六七八九十百][ \t]*){1,5}年[ \t]*(?:[0-9○〇零一二三四五六七八九十][ \t]*){1,3}月[ \t]*(?:[0-9○〇零一二三四五六七八九十][ \t]*){1,3}日[ \t]*\r?$'

def repair_legacy_closing(value):
    """唯讀重建舊快取誤切的落款；所有字元與頁面座標保留，不覆寫快取。"""
    closing=next((s for s in value.get('sections',[]) if s.get('kind')=='closing'),None)
    if not closing:return value
    text=''.join(sp['text'] for sp in closing['spans'])
    if re.match(CLOSING_LINE,text):return value
    if not re.match(r'\s*中\s*華\s*民\s*國',text):return value
    pages={}
    for s in value['sections']:
        for sp in s['spans']:pages.setdefault(sp['page'],[]).append(sp)
    if sorted(pages)!=list(range(1,len(pages)+1)):raise ValueError('SECTION_RECONSTRUCTION_PAGE_GAP')
    rebuilt=[]
    for page in sorted(pages):
        parts=[];end=0
        for sp in sorted(pages[page],key=lambda x:x['start']):
            if sp['start']!=end or sp['end']!=sp['start']+len(sp['text']):raise ValueError('SECTION_RECONSTRUCTION_GAP')
            parts.append(sp['text']);end=sp['end']
        rebuilt.append(''.join(parts))
    parsed=split_sections(rebuilt)
    return {**value,**parsed,'section_view_correction':'closing-date-v1'}

def split_sections(pages):
    text="\n".join(pages);starts=[];offset=0
    for page in pages:starts.append(offset);offset+=len(page)+1
    def spans(a,b):
        result=[]
        for i,(start,page) in enumerate(zip(starts,pages),1):
            lo=max(a,start);hi=min(b,start+len(page))
            if hi>lo:result.append({"page":i,"start":lo-start,"end":hi-start,"text":page[lo-start:hi-start]})
        return result
    headings=list(re.finditer(r"(?m)^[ \t]*((?:主[ \t]*文[ \t]*){1,4}|(?:判[ \t]*斷[ \t]*){1,4}(?:理[ \t]*由[ \t]*){1,4}|事實及理由)[ \t]*\r?$",text))
    disposition=[m for m in headings if re.sub(r"\s","",m[1]).startswith("主文")]
    reasons=[m for m in headings if not re.sub(r"\s","",m[1]).startswith("主文")]
    issues=[]
    if len(disposition)!=1 or len(reasons)!=1 or disposition[0].start()>=reasons[0].start():
        return {"version":VERSION,"status":"needs_review","issues":["SECTION_BOUNDARY_UNKNOWN"],
                "sections":[{"id":"s1","kind":"unclassified","title":None,"spans":spans(0,len(text)),"paragraphs":[]}]}
    d=disposition[0];r=reasons[0]
    body=text[r.end():];depth=0;positions=set()
    for i,ch in enumerate(body):
        if depth==0:positions.add(i)
        if ch in '「『':depth+=1
        elif ch in '」』':depth=max(0,depth-1)
    dates=[m for m in re.finditer(CLOSING_LINE,body) if m.start() in positions]
    closing=dates[-1] if dates else None
    finish=r.end()+closing.start() if closing else len(text)
    bounds=[(0,d.start(),"header",None),(d.start(),r.start(),"disposition","主文"),(r.start(),finish,"reasons",("事實及理由" if r[1]=="事實及理由" else "判斷理由"))]
    if closing:bounds.append((finish,len(text),"closing",None))
    sections=[]
    for n,(a,b,kind,title) in enumerate(bounds,1):
        section={"id":f"s{n}","kind":kind,"title":title,"spans":spans(a,b),"paragraphs":[]}
        if kind=="reasons":
            depth=0;anchors=[]
            candidates={m.start():m for m in re.finditer(r"(?m)^[ \t]*([一二三四五六七八九十]+)、",text[r.end():finish])}
            body=text[r.end():finish]
            for i,ch in enumerate(body):
                if i in candidates and depth==0:anchors.append(candidates[i])
                if ch in "「『":depth+=1
                elif ch in "」』":depth=max(0,depth-1)
            if depth:issues.append("UNBALANCED_QUOTES")
            if not anchors:issues.append("REASON_PARAGRAPHS_UNKNOWN")
            for k,m in enumerate(anchors):
                lo=r.end()+m.start();hi=r.end()+anchors[k+1].start() if k+1<len(anchors) else finish
                section["paragraphs"].append({"id":f"s{n}-p{k+1}","label":m[1],
                    "role":"conclusion" if re.match(r"\s*[一二三四五六七八九十]+、\s*(?:據上論結|綜上所述)",text[lo:hi]) else "reason",
                    "spans":spans(lo,hi)})
        sections.append(section)
    return {"version":VERSION,"status":"needs_review" if issues else "segmented","issues":issues,"sections":sections}


def store_sections(root,raw):
    """與分類版本分開保存，先切章節再分類；原始PDF不改寫。"""
    import hashlib,io,json,os,tempfile
    from pathlib import Path
    from pypdf import PdfReader
    if len(raw)>20_000_000:raise ValueError("PDF_TOO_LARGE")
    digest=hashlib.sha256(raw).hexdigest()
    folder=Path(root)/"api"/"sections"/VERSION
    path=folder/("doc-"+digest+".json")
    if path.exists():return repair_legacy_closing(json.loads(path.read_text(encoding="utf8")))
    reader=PdfReader(io.BytesIO(raw),strict=True)
    if not 0<len(reader.pages)<=100:raise ValueError("PDF_PAGE_LIMIT")
    pages=[p.extract_text() or "" for p in reader.pages]
    if sum(map(len,pages))>100_000:raise ValueError("PDF_TEXT_LIMIT")
    value={**split_sections(pages),"document_id":"doc-"+digest,"pdf_sha256":digest,"page_count":len(pages)}
    folder.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(dir=folder,suffix=".tmp")
    try:
        with os.fdopen(fd,"w",encoding="utf8") as f:json.dump(value,f,ensure_ascii=False,indent=2)
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)
    return value
