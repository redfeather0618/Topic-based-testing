"""從原文擷取款次；不讀案件答案、不推論法律事實。"""
import re

VERSION='rcode-full-reasons-10'
NUM={'一':'1','二':'2','三':'3','四':'4','五':'5','六':'6','七':'7','八':'8','九':'9'}
# 僅允許同一法律名稱後的連續條項列舉，不跨入其他法律或敘述。
LAW=re.compile(r'(?:金融消費者保護法|金保法)(?:[（(](?:下稱|以下簡稱|即)「?(?:金保法|本法)」?[）)])?(?:(?:第)?[0-9一二三四五六七八九十]+條(?:第[0-9一二三四五六七八九十]+項)?[、及])*(?:第)?(?:24|二十四)條(?:第?(?:1|一)項(?:及|、))?第?(?:2|二)項(?:及)?')
CLAUSES=re.compile(r'第?([1-9一二三四五六七八九](?:[、及與或]第?[1-9一二三四五六七八九])*)款')


# 僅識別原文逐字列出的款號及名稱，不補造缺失款號。
QUOTED_LABELS={'R01':'申請不合程式','R02':'非屬金融消費爭議','R03':'未先向金融服務業申訴','R06':'當事人不適格','R08':'申請評議事件已經法院判決確定'}
def quoted_clauses(text):
    if not re.search(r'(?:金融消費者保護法|金保法).*?(?:24|二十四)條',text):return set()
    return {code for code,label in QUOTED_LABELS.items() if re.search(next(k for k,v in NUM.items() if v==code[-1])+r'、'+label,text)}


def header_numbers(header):
    values=[]
    for block in re.findall(r'【([^】]+)】',header):
        year=None
        for part in re.split(r'[、,，]',block):
            match=re.fullmatch(r'(?:(\d{2,3})年評字)?第?(\d+)號?',part)
            if not match:continue
            if match[1]:year=int(match[1])
            if year is not None:values.append(f'{year}-{int(match[2])}')
    return list(dict.fromkeys(values))


def citations(text,context=''):
    # 「同法」僅承接最近具名法律；遇到民法等其他法律即不承接金保法。
    # 將前文明確定義的本法／同法依最近具名法律承接，不跨入其他法規。
    def resolve(match):
        preceding=context+text[:match.start()]
        laws=[m for m in re.finditer(r'[\u4e00-\u9fff]{1,45}(?:法|條例)(?=第|[（(])',preceding) if not m[0].endswith(('同法','本法'))]
        return '金保法' if laws and laws[-1][0].endswith(('金融消費者保護法','金保法')) else match[0]
    text=re.sub(r'(?:同法|本法)(?=第)',resolve,text)
    text=re.sub(r'(?<!法)(?=第(?:24|二十四)條第(?:2|二)項)',resolve,text)
    found=set()
    for law in LAW.finditer(text):
        cursor=law.end()
        while True:
            match=CLAUSES.match(text,cursor)
            if not match:break
            found.update('R0'+NUM.get(n,n) for n in re.findall(r'[1-9一二三四五六七八九]',match[1]))
            cursor=match.end()
            annotation=re.match(r'(?:「[^」]{0,45}」|（[^）]{0,45}）|申請不合程式|未先向金融服務業申訴|當事人不適格|非屬金融消費爭議)',text[cursor:])
            if annotation:cursor+=annotation.end()
            connector=re.match(r'(?:、|及|與|或)(?:同條項)?',text[cursor:])
            if not connector:
                if text[cursor:].startswith('第') and CLAUSES.match(text,cursor):continue
                break
            cursor+=connector.end()

    return found


def center_adopted_after_claim(sentence):
    """同句先敘述請求不代表後段中心結論也是當事人主張。引號內不採用。"""
    visible=[];depth=0
    for char in sentence:
        if char in '「『':depth+=1
        visible.append(' ' if depth else char)
        if char in '」』':depth=max(0,depth-1)
    visible=''.join(visible)
    # 必須有中心自己的轉折結論、具名法條及明確不受理，不能只有主張文字。
    for match in re.finditer(r'(?:準此|是以|從而|職故|綜上|故|惟|然|據此|職此|揆諸|核屬|核有|是|依)[，,]?',visible):
        conclusion=visible[match.end():]
        if re.search(r'主張|抗辯|認為|等語置辯',conclusion):continue
        if re.search(r'(?:應(?:予)?不(?:予)?受理|應為不受理)',conclusion):
            adopted=citations(conclusion)
            if adopted:return adopted
    return set()


def classify(pages):
    result={'version':VERSION,'scope':'document_only','status':'needs_review',
            'r_codes':[],'uncertain_codes':[],'review_reasons':[], 'evidence':[],
            'human_review_status':'not_performed','effective_case_mapping':False,
            'model_used':False,'case_numbers':[]}
    if not pages or any(not p.strip() for p in pages):
        result['review_reasons']=['PDF_TEXT_MISSING'];return result
    from .sections import split_sections
    segmented=split_sections(pages)
    section=next((s for s in segmented['sections'] if s['kind']=='reasons'),None)
    # 舊純文字介面允許無換行標題；PDF正常路徑使用章節切分。
    chars=[];positions=[]
    for page,text in enumerate(pages,1):
        for offset,char in enumerate(text):
            if section and not any(sp['page']==page and sp['start']<=offset<sp['end'] for sp in section['spans']):
                continue
            if not char.isspace():chars.append(char);positions.append((page,offset))
    text=''.join(chars)
    heading=re.search(r'(?:判斷){1,4}(?:理由){1,4}|事實及理由',text)
    original=''.join(''.join(p.split()) for p in pages)
    header=re.split(r'(?:判斷){1,4}(?:理由){1,4}|事實及理由',original,maxsplit=1)[0]
    if '金融消費評議中心不受理決定' not in header:
        result['status']='out_of_scope';return result
    result['case_numbers']=header_numbers(header)
    if not heading:
        result['review_reasons']=['REASON_SECTION_MISSING'];return result
    # 去除檢索用頁碼，位置仍映射原頁面，不改原文。
    removed=set()
    for match in re.finditer(r'-第\d+頁[，,]共\d+頁-',text):removed.update(range(match.start(),match.end()))
    positions=[point for i,point in enumerate(positions) if i not in removed]
    text=''.join(ch for i,ch in enumerate(text) if i not in removed)
    heading=re.search(r'(?:判斷){1,4}(?:理由){1,4}|事實及理由',text)
    start=heading.end();body=text[start:];depth=0;end=None
    if body.startswith('一、'):
        for i,ch in enumerate(body):
            if ch in '「『':depth+=1
            elif ch in '」』':depth=max(0,depth-1)
            if depth==0 and i>1 and body[i:i+2]=='二、':end=start+i;break
    if end is None:
        end=start  # 無首段編號也繼續檢查整個理由，不猜測首段內容。
    def evidence(a,b,role,codes):
        points=positions[a:b]
        for page in dict.fromkeys(p for p,_ in points):
            offsets=[o for p,o in points if p==page];lo=min(offsets);hi=max(offsets)+1
            result['evidence'].append({'page':page,'start':lo,'end':hi,'quote':pages[page-1][lo:hi],
                                       'role':role,'r_codes':sorted(codes)})
    first=text[start:end];intro=citations(first)|quoted_clauses(first);accepted=set(intro);unknown=set();explicit=set();final_codes=set();body_codes=set();scoped_body_codes=set();summary_definitions=set();global_summaries=[]
    if end>start:evidence(start,end,'first_paragraph',intro)
    result['classification_input']='entire_reasons_section' if section else 'reason_heading_text_fallback'
    result['section_version']=segmented['version']
    reasons=[];current_conclusions=[]
    # 通則列舉不代表每款皆已適用；仍須保留個案明載的真正款次矛盾。
    template_intro=bool('「' in first and re.search(r'金融消費者申請評議有下列',first)
                        and not re.search(r'本件|本案|依據申請人評議申請書',re.sub(r'「[^」]*」|『[^』]*』','',first)))
    # 僅在原文明示本件「經補正為」另一請求時，舊請求的理由才可退出本次範圍。
    replacement=None
    if re.search(r'本件評議申請[（(]經補正為',text[end:]):
        replacement=re.search(r'申請人[^。]{0,60}(?:提出|提供)補正資料[，,]記載請求',text[end:])
        if replacement:replacement=end+replacement.start()
    if not intro:reasons.append('FIRST_PARAGRAPH_CLAUSES_MISSING')
    scan_start=end
    # 有些舊版第一大段同時寫入本案事實與適用理由；不得整段當成通則跳過。
    anchor=re.search(r'依據申請人評議申請書',first)
    if anchor and first[:anchor.start()].count('「')==first[:anchor.start()].count('」'):
        scan_start=start+anchor.start()
    for m in re.finditer(r'[^。！？]+[。！？]?',text[scan_start:]):
        sentence=m[0];codes=citations(sentence,text[:scan_start+m.start()])
        # 本案明確結論可承接首段同款號；同句具名其他法律時禁止補法名。
        if not codes and re.search(r'本件依第(?:24|二十四)條第(?:2|二)項',sentence) and not re.search(r'(?:法|條例)(?:第|[（(])',sentence):
            linked=citations(re.sub(r'本件依(?=第(?:24|二十四)條)', '本件依金保法',sentence))
            if linked and linked<=citations(first):codes=linked
        literal_codes=set(codes)
        if not codes and not citations(first) and re.search(r'本件|本案',sentence) and re.search(r'不(?:予)?受理',sentence) and not re.search(r'主張|抗辯|認為',sentence):
            codes={code for code in quoted_clauses(first) if QUOTED_LABELS[code] in sentence}
        from .adoption import definition_references,supplemental_current_ground
        derived_codes=definition_references(sentence,citations(first),first,literal_codes)
        codes|=derived_codes
        supplemental=supplemental_current_ground(sentence)
        if not codes:continue
        a=scan_start+m.start();b=scan_start+m.end()
        if re.search(r'倘[^。]{0,70}(?:再|再次)[^。]{0,30}提起評議申請',sentence):
            evidence(a,b,'future_advice',codes)
            continue
        if replacement is not None and a<replacement and re.search(r'前案|評議不成立|該次事故',sentence):
            evidence(a,b,'party_argument',codes)
            continue
        if re.search(r'等語[。！？]?$',sentence) or (re.search(r'等語置辯',sentence) and not center_adopted_after_claim(sentence)):
            evidence(a,b,'party_argument',codes)
            continue
        if re.search(r'方免因',sentence):
            evidence(a,b,'future_advice',codes)
            continue
        if re.search(r'(?:或屬|可能屬|尚待確認|或有)(?:(?!第[0-9一二三四五六七八九十]+條).){0,120}(?:(?:金融消費者保護法|金保法)第(?:24|二十四)條|第[1-9一二三四五六七八九]款)',sentence) or re.search(r'(?:不符合|並無|未符合)(?:前揭|上開|該)?(?:(?:金融消費者保護法|金保法)第(?:24|二十四)條第(?:2|二)項)?第[1-9一二三四五六七八九]款',sentence):
            unknown.update(codes);reasons.append('UNCERTAIN_OR_CONFLICTING_REASON')
            evidence(a,b,'uncertain',codes)
        elif (re.search(r'本件|本案|本中心',sentence) or supplemental or re.search(r'依(?:前揭|首揭|據|金保法|金融消費者保護法)|亦應|綜上|職此|據上論結|核屬|核有|據此|該當',sentence)) and re.search(r'不(?:予)?受理|予不受理|(?:據上論結|綜上所述|綜上所陳).*決定如主文|(?:核屬|核有|該當).*(?:金融消費者保護法|金保法)第(?:24|二十四)條第(?:2|二)項第[1-9一二三四五六七八九]款.*(?:情形|情事)',sentence) and (not re.search(r'主張|抗辯|認為',sentence) or codes<=center_adopted_after_claim(sentence) or bool(re.search(r'(?:細繹|經查|核其性質).*核屬',sentence)) or bool(derived_codes)):
            explicit.update(codes);evidence(a,b,'case_conclusion',codes)
            current_conclusions.append((sentence,codes))
            if re.search(r'據上論結|綜上所述|綜上所陳',sentence) and not re.search(r'請求標的[「『]?[一二三四五六七八九]',sentence):
                final_codes.update(literal_codes)
                if literal_codes:global_summaries.append(literal_codes)
            else:body_codes.update(codes)
            if supplemental or (re.search(r'就此部分|此部分之評議申請',sentence) and re.search(r'[一二三四五六七八九]、另就[^。]{1,80}部分',text) and not re.search(r'僅有同一請求|只有同一請求',text)):scoped_body_codes.update(codes)
            if re.search(r'據上論結|綜上所述|綜上所陳',sentence):summary_definitions.update(derived_codes)
        elif codes-intro:
            unknown.update(codes-intro);reasons.append('UNRESOLVED_LATER_CITATION')
            evidence(a,b,'unresolved_later_citation',codes)
    if explicit:
        accepted=explicit
        # 不把兩個互相矛盾的總結款號聯集成『兩碼皆確定』。
        if any(a.isdisjoint(b) for a,b in zip(global_summaries,global_summaries[1:])):
            unknown.update(final_codes);reasons.append('FINAL_CLAUSE_CONFLICT')
        if final_codes and body_codes-final_codes-scoped_body_codes:
            unknown.update(body_codes|final_codes);reasons.append('BODY_FINAL_CLAUSE_CONFLICT')
        # 若個案文字仍明稱某款定義而所引款號不同，不能以通則排除掉衝突。
        contradictory_definition=any(
            QUOTED_LABELS.get(code) and QUOTED_LABELS[code] in sentence
            and re.search(r'本件|本案',sentence) and code not in codes
            for sentence,codes in current_conclusions for code in intro-explicit)
        scoped_template=template_intro and not contradictory_definition
        if explicit-intro and intro and not intro<=explicit and not scoped_template:
            unknown.update(intro|explicit);reasons.append('FIRST_LATER_CLAUSE_CONFLICT')
        elif intro-explicit and not scoped_template and not re.search(r'本件僅屬|本案僅屬',text[end:]):
            # 只有明確引用『有下列各款情形』的通則列舉才可排除未適用碼。
            if not ((final_codes or summary_definitions and explicit<=summary_definitions) and '「' in first and re.search(r'金融消費者申請評議有下列',first)):
                unknown.update(intro-explicit);reasons.append('FIRST_LATER_SCOPE_UNCLEAR')
    if explicit and not intro:
        reasons=[r for r in reasons if r!='FIRST_PARAGRAPH_CLAUSES_MISSING']
    unresolved_only=unknown-explicit
    if not unresolved_only and 'UNCERTAIN_OR_CONFLICTING_REASON' not in reasons and 'FIRST_LATER_CLAUSE_CONFLICT' not in reasons and 'BODY_FINAL_CLAUSE_CONFLICT' not in reasons and 'FINAL_CLAUSE_CONFLICT' not in reasons:
        unknown-=explicit
        reasons=[r for r in reasons if r!='UNRESOLVED_LATER_CITATION']
    accepted-=unknown
    if not accepted:reasons.append('NO_CONFIRMED_CODE')
    if not result['case_numbers']:reasons.append('HEADER_NUMBER_UNCONFIRMED')
    result.update(r_codes=sorted(accepted),uncertain_codes=sorted(unknown),
                  review_reasons=sorted(set(reasons)),status='needs_review' if reasons else 'classified')
    return result
