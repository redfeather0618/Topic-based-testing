"""原文請求候選；模型只能選來源，不能改寫為整份PDF或判斷理由。"""
import copy,re
from .core import compact


def _outer_quotes(text):
    """保留完整巢狀引號；未閉合的外層不作請求選項。"""
    stack=[];start=None
    for n,ch in enumerate(text):
        if ch=='「':
            if not stack:start=n
            stack.append(ch)
        elif ch=='」' and stack:
            stack.pop()
            if not stack:yield start,n+1,text[start+1:n]

def request_options(chunks):
    result=[];seen=set()
    def add(text,chunk,kind='request',number=None,origin=None):
        text=compact(text).strip('「」『』：:，,。；; ')
        # 和解條款中的權利放棄與中心對「請求不明」的轉述不是本次請求。
        if re.search(r'請求任何權利.{0,60}拋棄|立書人同意.{0,35}(?:不再|不得再)|嗣後不得再.{0,35}(?:申請|請求)',text):return
        if re.match(r'請求(?:無法|無從|不能|難以)(?:確切)?(?:得知|確認|判斷).{0,35}(?:請求標的|具體內容)',text):return
        if re.match(r'請求[，,](?:及|且)?(?:已為|有申請)',text) or text=='非屬金融消費爭議':return
        if not 4<=len(text)<=240 or text not in compact(chunk['text']):return
        if len(re.findall(r'(?<!\d)[1-9][.．、](?!\d)',text))>1:return
        if re.match(r'請求(?:仍|迄)?(?:已|未|尚|非|不|是否|均|皆|實).{0,20}(?:具體|明確|適於|合法)',text):return
        if re.search(r'金融消費者保護法第|(?:本中心|依法|[，,；;。]故|^故|應).{0,6}不(?:予)?受理|核屬|核其性質',text):return
        key=(text,chunk['snippet_id'])
        if key in seen:return
        seen.add(key);result.append({'option_id':f'Q{len(result)+1:03}','text':text,'snippet_id':chunk['snippet_id'],'kind':kind,'numbered_item':chunk['snippet_id']+'/'+number if number else None,'origin':origin})
    for c in chunks:
        if c.get('context_role')!='case_fact':continue
        text=compact(c['text'])
        for start,end,body in _outer_quotes(text):
            prefix=text[max(0,start-70):start]
            if re.search(r'(?:補正)?請求標的[^。；]{0,15}[：:]?$',prefix):add(body,c,origin='explicit_request_column')
        # 轉述已提出的保險金申請亦是實際請求；只摘動作，不連帶補入拒賠理由。
        for m in re.finditer(r'(?:嗣後)?向相對人(?:申請|請領)[^。；，,]{0,45}(?:保險金理賠|保險金|理賠)',text):
            prefix=text[:m.start()]
            if re.search(r'(?:未|尚未|沒有|不曾|不得再|不得|不再)(?:向[^。；]{0,15})?$',prefix):continue
            if not re.search(r'申請人|提起本件評議|提出評議',text):continue
            if re.search(r'立書人[^。；]{0,35}$',prefix):continue
            following=re.split(r'[。；]',text[m.end():],maxsplit=1)[0]
            if re.search(r'(?:已|業已)(?:獲|經)?(?:全額|全部)(?:理賠|給付)',following) and not re.search(r'仍請求|另請求|追加',following):continue
            add(m[0],c)
        for m in re.finditer(r'理應還本[^。；，,]{1,35}才對|希望能以[^。；]{1,60}抵還債務[^。；]{0,70}|訴求欲重新認定[^。；]{1,80}',text):
            if not re.search(r'申請人',text):continue
            add(re.split(r'等語|，惟|，然|，經查',m[0],maxsplit=1)[0],c)
        # 無「請求」二字的明確本次救濟，仍只能取完整原句，不截斷長背景。
        for m in re.finditer(r'本件求償標的[^。；]{4,238}|(?:此|該|系爭)[^，。；]{1,35}(?:行為應無效|不應收取)[^。；]{0,180}',text):
            if m.end()==len(text) or text[m.end()] not in '。；':continue
            prefix=text[:m.start()]
            if not re.search(r'申請人[^。]{0,120}(?:主張|補正)|補正函文|本件求償標的',prefix+m[0]):continue
            phrase=re.split(r'，為此|，爰|等語',m[0],maxsplit=1)[0]
            add(phrase,c)
        for m in re.finditer(r'相對人應(?:予)?(?:給付|賠償|補還|返還)[^。；]{2,180}|應補還給申請人[^。；]{2,180}|確認相對人[^。；]{4,180}?行為無效',text):
            boundary=re.search(r'等語|，為此|，惟|，然|，經查',m[0])
            if not boundary and (m.end()==len(text) or text[m.end()] not in '。；，'):continue
            if not re.search(r'申請人|本件|本次',text):continue
            # 只截至明示的主張結尾／後續程序，不把法律評斷併入候選。
            phrase=re.split(r'等語|，為此|，惟|，然|，經查',m[0],maxsplit=1)[0]
            add(phrase,c)
        for m in re.finditer(r'「([^」]{4,240})」',text):
            prefix=text[max(0,m.start()-60):m.start()]
            title=bool(re.search(r'(?:保險|壽險|基金|附約|保單)(?:[（(][^）)]{0,30}[）)])?$',m[1]))
            intent=bool(re.search(r'^(?:請求|要求|還我|給付|返還|退還|補發|確認|撤銷|解除|終止|協議|協助|保障|保住|豁免)|(?:應|須)(?:再)?(?:給付|返還|退還|補發|賠償|支付)',m[1]))
            explicit=bool(re.search(r'(?:請求標的|本次請求|訴求)[^。；]{0,20}$',prefix))
            if title and not intent and not explicit and re.search(r'投保|保單號碼',prefix[-40:]):continue
            if re.search(r'請求|主張|記載|訴求',prefix) and not re.search(r'回覆|置辯|相對人.{0,20}補充說明',prefix):add(m[1],c)
        number=None
        for part in re.split(r'[。；;]|((?<!\d)[1-9][.．、](?!\d))',text):
            if not part:continue
            if re.fullmatch(r'[1-9][.．、]',part):number=part[0];continue
            item_number=number;number=None
            matches=list(re.finditer(r'請求(?!事項|標的)|要求|聲請',part))
            if matches:
                for m in matches:
                    prefix=re.split(r'申請人主張|(?:嗣|後|惟)申請人',part[:m.start()])[-1][-60:]
                    if re.search(r'本中心.{0,30}(?:通知|要求|補正)',prefix):continue
                    phrase=part if re.match(r'就.{1,70}部分',part) else part[m.start():]
                    phrase=re.split(r'然申請人|惟本中心|惟申請人|經查|[，,](?:實屬|核與)|(?:乙節|部分)[，,](?:經|惟|查|本中心)',phrase,maxsplit=1)[0];add(phrase,c,number=item_number)
            elif item_number and re.search(r'應(?:給付|返還|退還|賠償|提供)',part):add(part,c,number=item_number)
            target=re.search(r'請求標的(?:為|[:：])(.+)',part)
            if target and not re.search(r'本中心.{0,30}(?:通知|要求|補正)',part[:target.start()]):add(target[1],c)
        for m in re.finditer(r'(?:提出|提起|申請)評議(?:申請)?',text):
            if not re.search(r'未|不曾|沒有',text[max(0,m.start()-3):m.start()]):add(m[0],c,'procedure')
    # 原文有具體請求時，程序動作不能取代其實際範圍。
    return [o for o in result if o['kind']=='request'] or result

def assemble(proposal,options):
    p=copy.deepcopy(proposal);mapping={o['option_id']:o for o in options}
    for case in p.get('cases',[]):
        ids=case.pop('request_selection',[])
        if not isinstance(ids,list) or not ids or len(ids)!=len(set(ids)) or any(i not in mapping for i in ids):raise ValueError('REQUEST_SELECTION_INVALID')
        chosen=[mapping[i] for i in ids];parts=[o['text'] for o in chosen]
        case.update(request_quote='；'.join(parts),request_parts=parts,request_refs=list(dict.fromkeys(o['snippet_id'] for o in chosen)))
    return p
