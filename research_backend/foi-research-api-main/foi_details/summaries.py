"""R08原句候選與範圍涵蓋檢核，不代填分類或改寫原文。"""
import re

# 具體商品／事件線索；單獨「契約、理賠、給付」不足以說明處理範圍。
SCOPE_TERMS=re.compile(r'(?:要保人|受益人).{0,8}變更|行銷.{0,8}商品|保單復效|解除.{0,8}(?:保單|保險契約)|告知義務|信用卡|債務|保險金|住院|醫療|治療|手術|失能|事故|保費|清償|招攬|存款|貸款|借款|轉帳|匯款|交易|投資|基金|證券|帳戶|解約金|金融商品|分期付款|分期款項|課程契約')
RESOLUTION=re.compile(r'和解|調解|調處|評議成立|仲裁|判決確定|裁定確定')
CONDITION=re.compile(r'(?:同一|每)(?:一)?年度.{0,100}(?:次|為限)|以.{0,35}(?:次|日).{0,12}為限|不再以.{0,60}(?:事故|交易|事項).{0,50}(?:請求|主張)')
REQUEST=re.compile(r'請求標的|請求事項|請求.{0,30}(?:暫停收取|停止催收)|請求.{0,75}(?:給付|理賠|返還|賠償|補足|利息|差額)|主張.{0,40}(?:應再|應予|補足|無效)')
HEADING=re.compile(r'(?:^|(?<=\n))[ \t]*(?:[一二三四五六七八九十]+[、．.]|(?:經查|查，))')
LEGAL_START=re.compile(r'^(?:[一二三四五六七八九十]+[、．.])?(?:次按|又按|按[「『]|按(?:金融消費|民法|本法|保險法|消費者保護法)|稱和解者)')


def _blocks(chunks):
    blocks=[]
    for c in chunks:
        if blocks and blocks[-1]['page']==c['page'] and blocks[-1]['end']==c['start']:
            b=blocks[-1];b['text']+=c['text'];b['end']=c['end'];b['chunks'].append(c)
        else:blocks.append({'page':c['page'],'start':c['start'],'end':c['end'],'text':c['text'],'chunks':[c]})
    return blocks


def _phrases(text):
    # 以句號保留核心事件與修飾條件；過長句才按原逗號分組，不補字。
    for sentence in re.finditer(r'[^。！？]+[。！？]?',text):
        raw=sentence[0];base=sentence.start()
        if len(raw)<=120:
            yield base,base+len(raw);continue
        start=0;end=0
        for part in re.finditer(r'[^，；]+[，；]?',raw):
            if part.end()-start>120 and end>start:
                yield base+start,base+end;start=part.start()
            if part.end()-start>120:
                if end>start:yield base+start,base+end
                for a in range(part.start(),part.end(),120):yield base+a,base+min(a+120,part.end())
                start=part.end();end=start
            else:end=part.end()
        if end>start:yield base+start,base+end


def summary_candidates(chunks):
    found=[];legal=False
    for block in _blocks(chunks):
        text=block['text'];markers={m.start() for m in HEADING.finditer(text)}
        closures={m.end() for m in re.finditer(r'(?:意旨參照|分別定有明文|定有明文)[。；]',text)}
        page_marks=list(re.finditer(r'[-－—]第\s*\d+\s*頁[，,、]共\s*\d+\s*頁[-－—]',text))
        bounds=sorted({0,len(text)}|markers|closures|{x for m in page_marks for x in (m.start(),m.end())})
        for begin,end in zip(bounds,bounds[1:]):
            paragraph=text[begin:end];flat=re.sub(r'\s','',paragraph)
            if begin in closures and re.match(r'^(?:申請人|相對人|本件|本案|經查|查[，,])',flat):legal=False
            if begin in markers or LEGAL_START.search(flat):legal=bool(LEGAL_START.search(flat))
            elif re.match(r'^(?:經查|本件申請人|本案申請人|申請人就)',flat):legal=False
            if legal or any(begin==m.start() and end==m.end() for m in page_marks):continue
            for a,b in _phrases(paragraph):
                raw=paragraph[a:b];flat=re.sub(r'\s','',raw)
                if not 8<=len(flat)<=120:continue
                scope_text=re.sub(r'(?:系爭|前述|上述|前開|上開|本件|本案|該|前揭)(?:之)?(?:事故|爭議|契約|交易|保險金|理賠|款項|貸款)','',flat)
                background=bool(re.search(r'投保|開戶|簽訂契約',scope_text)) and not re.search(r'爭議|不同意見|治療|受傷|事故|損失|債務|返還|請求|申請(?:理賠|給付)',scope_text)
                scope=bool(SCOPE_TERMS.search(scope_text)) and not background;condition=bool(CONDITION.search(flat));request=bool(REQUEST.search(flat))
                if re.search(r'(?:前案|前次|先前).{0,15}(?:請求|主張)',flat) and not re.search(r'本次|本案|本件',flat):request=False
                resolution=bool(RESOLUTION.search(flat))
                # 只標記原文明示的本次具體事件；不以先前給付日或申請收文日替代。
                current_event=bool(re.search(r'(?:申請人係就其於|本次.{0,12}(?:於|就))\d{2,4}年\d{1,2}月\d{1,2}日.{0,45}(?:接受|治療|住院|手術|交易|匯款)',flat))
                if current_event and re.search(r'申請(?:保險)?理賠|請求',flat):request=True
                if not(scope or condition or request or resolution):continue
                start=block['start']+begin+a;finish=block['start']+begin+b
                supports=[c['snippet_id'] for c in block['chunks'] if c['start']<finish and c['end']>start]
                found.append({'snippet_id':supports[0],'snippet_ids':supports,'page':block['page'],'start':start,'end':finish,'text':raw,'source_role':'case_fact','scope_hint':scope,'scope_condition_hint':condition,'current_request_hint':request,'resolution_hint':resolution,'current_event_hint':current_event})
    # 保留後段重要範圍，不能讓大量泛稱和解句占滿32個名額。
    if len(found)>32:
        chosen=sorted(range(len(found)),key=lambda i:(-int(found[i]['current_event_hint']),-int(found[i]['scope_condition_hint']),-int(found[i]['scope_hint']),-int(found[i]['current_request_hint']),i))[:32]
        found=[found[i] for i in sorted(chosen)]
    return [{'candidate_id':'s'+str(i+1),**c} for i,c in enumerate(found)]


def resolve_summary(selection,chunks):
    """只投影模型選到的原文，缺範圍時拒絕通過，不自行補選答案。"""
    candidates={c['candidate_id']:c for c in summary_candidates(chunks)}
    if not isinstance(selection,list) or not 1<=len(selection)<=4 or any(not isinstance(x,str) or x not in candidates for x in selection) or len(set(selection))!=len(selection):
        return None,[],['SUMMARY_SELECTION_INVALID:既有程序處理內容']
    selected=[candidates[x] for x in selection]
    text=';'.join(c['text'].strip() for c in selected)
    if len(text)>2000:return None,[],['SUMMARY_SELECTION_LIMIT:既有程序處理內容']
    chunkmap={c['snippet_id']:c for c in chunks};anchors=[]
    for candidate in selected:
        for sid in candidate['snippet_ids']:
            c=chunkmap[sid];e={'snippet_id':sid,'page':c['page'],'start':c['start'],'end':c['end'],'quote':c['text'],'fields':['既有程序處理內容']}
            if e not in anchors:anchors.append(e)
    errors=[]
    # 工程QC上限，不是新增Codebook定義；超長回饋模型重新選句，不截斷答案。
    if len(re.sub(r'\s','',text))>300:errors.append('SUMMARY_CONCISENESS_REVIEW:既有程序處理內容')
    if not any(c['scope_hint'] for c in selected):errors.append('SUMMARY_SCOPE_MISSING:既有程序處理內容')
    for hint,flag in [('current_event_hint','SUMMARY_CURRENT_EVENT_MISSING'),('scope_condition_hint','SUMMARY_SCOPE_CONDITION_MISSING'),('current_request_hint','SUMMARY_REQUEST_SCOPE_MISSING')]:
        if any(c[hint] for c in candidates.values()) and not any(c[hint] for c in selected):errors.append(flag+':既有程序處理內容')
    return text,anchors,errors


def summary_requirements(chunks):
    """公開候選涵蓋群組給模型；只列可選來源ID，不代選組合。"""
    candidates=summary_candidates(chunks)
    return {hint:[c['candidate_id'] for c in candidates if c[hint]] for hint in
            ('scope_hint','current_event_hint','scope_condition_hint','current_request_hint','resolution_hint')}


def summary_options(chunks):
    """列出最小原文涵蓋組合供模型選擇；不選答案、不讀人工標註。"""
    from itertools import combinations
    candidates=summary_candidates(chunks)
    hints=('scope_hint','current_event_hint','scope_condition_hint','current_request_hint','resolution_hint')
    required={h for h in hints if any(c[h] for c in candidates)}
    if 'scope_hint' not in required:return []
    options=[];valid_sets=[]
    for size in range(1,5):
        for chosen in combinations(candidates,size):
            ids=[c['candidate_id'] for c in chosen];identity=set(ids)
            if any(previous<=identity for previous in valid_sets):continue
            if not all(any(c[h] for c in chosen) for h in required):continue
            if len(re.sub(r'\s','',';'.join(c['text'].strip() for c in chosen)))>300:continue
            options.append(ids);valid_sets.append(identity)
    return options
