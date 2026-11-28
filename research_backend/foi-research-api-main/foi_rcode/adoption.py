"""本案理由承接：只採用文件已明列款次的逐字定義，不讀案件答案。"""
import re


def visible_text(text):
    depth=0;chars=[]
    for char in text:
        if char in '「『':depth+=1
        chars.append(' ' if depth else char)
        if char in '」』':depth=max(0,depth-1)
    return ''.join(chars)


def definition_references(sentence, formal_codes, introduction, literal_codes):
    text=visible_text(sentence)
    # 當事人主張、直接否定或保留語氣，不是中心已採用的定義。
    if re.search(r'等語[。！？]?$|不應(?:予)?不受理|並非非屬|或屬|或有|可能屬',text):return set()
    if re.search(r'(?:並非|並無|不是|不屬於|不能(?:認定為|認為)?|不應(?:認定為|認為)?|不得(?:認定為|認為)?)(?:申請(?:評議)?不合程式|非屬金融消費爭議)',text):return set()
    summary=bool(re.search(r'據上論結|綜上所述|綜上所陳',text))
    center=bool(re.search(r'本中心.*應(?:即|予|為)?不(?:予)?受理',text))
    if not (center or summary and '決定如主文' in text):return set()
    # 總結已明列款號時，維持字面款號以便原有矛盾檢核，不以定義改號。
    if summary and literal_codes:return set()
    codes=set()
    if 'R01' in formal_codes and re.search(r'申請(?:評議)?不合程式',text):codes.add('R01')
    if 'R02' in formal_codes and re.search(
        r'非屬金融消費爭議|難認係屬金融消費爭議|'
        r'核非屬(?:金保法|金融消費者保護法)第5條|'
        r'(?:金保法|金融消費者保護法)第5條[^。]{0,110}民事爭議(?:未合|無涉)',text):codes.add('R02')
    if 'R03' in formal_codes and '未先向金融服務業申訴' in text:codes.add('R03')
    # 補充複合／總結理由中的第6款；不以單一語義標籤取代既有首段多碼。
    if 'R06' in formal_codes and (summary or 'R01' in codes) and re.search(r'當事人(?:為)?不適格',text):codes.add('R06')
    # R09不擴充細規：本文件自己已援引第9款並解釋定價政策，總結重述同一定義。
    if summary and 'R09' in formal_codes and '定價政策' in text and re.search(r'第(?:9|九)款[^。]{0,180}定價政策',introduction):codes.add('R09')
    return codes


def supplemental_current_ground(sentence):
    text=visible_text(sentence)
    return bool(re.search(r'依卷內資料.*亦有.*第(?:24|二十四)條第(?:2|二)項第(?:6|六)款所稱當事人不適格之不受理事由之情.*併附敘明',text)) and not re.search(r'若|倘|縱|或有|或屬',text)
