"""維護者決策表核准的程序邊界。僅回傳來源ID，不替模型填寫情境。"""
import re

TOPICS={
 '納管前業務／契約時點排除':r'(?:契約|業務)[^。；]{0,130}(?:早於|生效前|非[^。；]{0,100}生效後)|(?:生效前|納管前)[^。；]{0,40}(?:契約|業務)',
 '確定判決債務計算／資訊提供爭議':r'(?=.*(?:確定判決|判決確定|債權憑證))(?=.*(?:債務|債權)[^。；]{0,70}(?:利息|違約金|費用))(?=.*(?:計算|明細|資訊|告知|數額)).*',
 '金融服務範圍外的訴訟協助承諾':r'(?=.*(?:協助|協處|協辦|承諾))(?=.*(?:訴訟|提告|求償|追償|起訴)).*',
 '第三人基礎交易糾紛':r'(?=.*(?:賣家|商家|商店|平台|交易相對|特約商店|購物))(?=.*(?:交易|退款|退貨|商品|買賣)).*',
 '個資蒐集／使用之一般民事爭議':r'(?:個人資料|個資).{0,100}(?:蒐集|使用|利用)|(?:蒐集|使用|利用).{0,60}(?:個人資料|個資)',
 '協議文件成立、內容或效力爭議':r'(?=.*(?:同意書|協議書|和解書|和解契約|和解協議|協議文件))(?=.*(?:成立|效力|無效|撤銷|內容|真偽)).*',
 '公開法規／函示資訊查詢':r'(?=.*(?:法規|函示|函文|法令|金管保品字))(?=.*(?:公開[^。；]{0,30}(?:查詢|查閱)|網站[^。；]{0,20}查詢|自行[^。；]{0,50}查詢)).*',
 '保險居間／經紀佣金契約爭議':r'(?=.*(?:居間契約|經紀契約|招攬契約|仲介契約))(?=.*(?:佣金|報酬|酬金)).*',
 '法院提存／受領遲延爭議':r'提存|受領遲延',
 '繼承／權利承受資格證明不足':r'(?=.*(?:未提出|未檢附|未提供|補正|並提出)[^。；]{0,85}(?:繼承系統表|除戶戶籍|繼承人[^。；]{0,12}(?:戶籍|證明)|繼承資格))(?=.*(?:未補正|未(?:完成|於[^。；]{0,15}完成)補正|無法確認[^。；]{0,15}繼承|無從確認[^。；]{0,15}繼承)).*',
}
PROFESSIONAL='專業投資人，不具本項金融消費者身分'

def comparison_text(c):
    text=c['text']
    if c.get('start')==0:
        text=re.sub(r'\A\s*[-－]第'+str(c['page'])+r'頁[，,]共\d+頁[-－]\s*','',text)
    return re.sub(r'\s','',text)

def groups(chunks):
    """證據不能跳過未提供頁面或同頁座標缺口。"""
    result=[]
    for c in sorted(chunks,key=lambda x:(x.get('page',0),x.get('start',0))):
        if c.get('context_role')=='statute_template':continue
        prev=result[-1][-1] if result else None
        adjacent=prev and ((c['page']==prev['page'] and c['start']==prev['end']) or (c['page']==prev['page']+1 and c['start']<=20))
        if adjacent:result[-1].append(c)
        else:result.append([c])
    return result

def boundary_witness_ids(chunks,label):
    from .procedures import current_context_view
    found=[]
    for group in groups(chunks):
        raw=''.join(comparison_text(c) for c in group)
        # 舊文件亦以「其主張略以」開頭；此處只取中心採用視圖，不改原文。
        raw=re.sub(r'(?:其主張(?:略以)?|申請人主張略以)[：:](?:(?!經查|惟查|然查|細繹).)*?(?:等語[。；]|(?=經查|惟查|然查|細繹)|$)',lambda m:' '*len(m[0]),raw)
        raw=re.sub(r'(?:然按|次按|又按|按)[「『].{0,6000}?定有明文[。；]?',lambda m:' '*len(m[0]),raw)
        text=current_context_view(re.sub(r'(縱認|縱使|即使)申請人(?:稱|主張)',r'\1當事人陳述',raw))
        if re.search(r'(?:本案|本件|本項)[^。；]{0,20}(?<!非)(?<!不)屬金融消費爭議|仍屬金融消費爭議',text):continue
        if not re.search(TOPICS[label],text):continue
        conclusion=r'(?:非屬|核非|非為|不屬|並非)[^。；]{0,65}金融消費爭議|(?:非屬|不屬)[^。；]{0,50}金融(?:商品或服務|商品、服務|商品及服務)|與金融(?:商品|服務)[^。；]{0,25}(?:無涉|無關)|非因[^。；]{0,30}(?:商品或服務|金融服務)[^。；]{0,35}民事爭議'
        conclusion+=r'|(?:金融消費爭議|金融消費者[^。；]{0,45}(?:商品或服務|商品、服務)[^。；]{0,15}民事爭議)[^。；]{0,12}(?:有間|定義不符)|尚難謂[^。；]{0,80}屬金融消費爭議|非屬金融消費者[^。；]{0,80}民事爭議'
        if label.startswith('繼承／'):conclusion=r'當事人不適格[^。；]{0,100}(?:不受理|不予受理)|(?:不受理|不予受理)[^。；]{0,100}當事人不適格'
        if not re.search(conclusion,text):continue
        found.extend(c['snippet_id'] for c in group)
    return list(dict.fromkeys(found))

def inherited_professional_ids(chunks):
    """三環證據：原投資人身分、同一權利繼承、中心適用；不證稱繼承人自己為專業投資人。"""
    facts=[c for c in chunks if c.get('context_role')!='statute_template']
    relations=[]
    for c in facts:
        text=comparison_text(c)
        # 明確的人物代稱必須可與身分證據連結，不能僅因同頁有繼承二字。
        for m in re.finditer(r'(?:其|申請人)(?:為|係)(.{1,24}?)(?:[（(]下稱.{1,24}?[）)])?之繼承人',text):
            person=m[1];alias=re.search(r'[（(]下稱(.+?)[）)]',person)
            person=alias[1] if alias else person
            relations.append((person,c['snippet_id']))
    for group in groups(facts):
        text=''.join(comparison_text(c) for c in group)
        if re.search(r'(?:無法|無從|未能|尚難)[^。；]{0,12}(?:確認|認定)[^。；]{0,15}繼承|(?:非|不是)[^。；]{0,20}繼承人|因繼承資格證明不足',text):continue
        for person,sid in relations:
            if sid not in {c['snippet_id'] for c in group}:continue
            if not re.search(re.escape(person)+r'[^。；]{0,140}(?:填寫|申請|勾選|簽署)[^。；]{0,80}專業投資人',text):continue
            if not re.search(re.escape(person)+r'[^。；]{0,60}(?:系爭商品|系爭投資)[^。；]{0,100}(?:非屬|非|不屬)[^。；]{0,50}金融消費者',text):continue
            if not re.search(r'本件|本案|本次',text) or not re.search(r'當事人不適格|依法應予不受理|應不受理',text):continue
            return list(dict.fromkeys([sid,*[c['snippet_id'] for c in group]]))
    return []
