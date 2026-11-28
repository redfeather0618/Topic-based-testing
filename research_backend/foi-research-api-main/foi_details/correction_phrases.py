"""從正規化程序事實找已發生補正回應；保留輸入的 match 座標。

不推導補正是否成功，不改寫或正規化來源；呼叫端負責本案事實視圖。
"""
import re

def no_correction_source_chains(chunks):
    """提供明示拒補／未補的完整來源鏈，不由片段排序跨越缺頁。"""
    from itertools import combinations
    from .approved_boundaries import groups
    from .procedures import has_explicit_no_correction
    result=[]
    for group in groups(chunks):
        for size in range(1,min(3,len(group))+1):
            for combo in combinations(group,size):
                if len(groups(combo))!=1:continue
                ids=[c['snippet_id'] for c in combo]
                if any(set(proof)<=set(ids) for proof in result):continue
                if has_explicit_no_correction(''.join(c['text'] for c in combo)):result.append(ids)
    return result


_ACTOR = r'申請人(?:之代理人)?'
_TIME = r'(?:分別)?(?:於[^。；，,]{0,38})?'
_MOD = r'(?:(?:雖有|雖經|雖|固|復|嗣|再行|再次|僅|已|業已|後經)){0,3}'
_NOTICE = re.compile(r'電話聯繫[^。；]{0,65}補正|通知[^。；]{0,65}再行提供[^。；]{0,35}評議申請書|(?:通知|函請|書函[，,]?請|請申請人)[^。；]{0,100}補正|補正[^。；]{0,25}通知')
# 各組句型須指向已發生行為；一般申請書收件／提出必須有前置補正通知，
# 才不會將最初提出評議誤認為後續補件。
_PATTERNS = (
    (True, re.compile(_ACTOR + r'(?:嗣|復|再行)' + _TIME + r'提出(?:(?!相對人|尚未|不曾|將於)[^。；]){0,90}(?:資料|文件)[（(]本中心(?:於[^）)]{0,40})?(?:收文|收受)[）)]')),
    (True, re.compile(_ACTOR + _MOD + _TIME + r'提出身分證正反面影本等相關資料')),
    (True, re.compile(r'收受申請人補正委任書[^。；，,]{0,45}身分證正反面影本')),
    (True, re.compile(r'申請人(?:略稱|陳稱)[^。；]{0,110}(?:以電話錄音記載其請求標的|同意以現有資料送評議)')),
    (True, re.compile(_ACTOR + _MOD + _TIME + r'再出具[^。；，,]{0,65}影本[，,]認證')),
    (False, re.compile(r'(?:接獲|收受|收到)申請人(?:之)?(?:所補正|所補|補件|補正|補充)(?:之)?(?:資料|文件|說明|書狀)')),
    (True, re.compile(r'(?:接獲|收受|收到)(?:以申請人名義提出之|申請人(?:之)?)(?:評議申請書|委任書、?申請人及代理人之身分證正反面影本)')),
    (False, re.compile(_ACTOR + _MOD + _TIME + r'向本中心補充資料')),
    (True, re.compile(_ACTOR + _MOD + _TIME + r'(?:提出|提供)(?:經[^。；，,]{0,30}簽名之評議申請書|有[^。；，,]{0,30}簽名之評議申請書|評議申請書|病歷資料|回覆意見書|一紙說明|補件資料)')),
    (True, re.compile(_ACTOR + _MOD + _TIME + r'(?:提出|提供)[^。；，,]{0,55}等補正資料')),
    (True, re.compile(r'(?:經)?申請人補正[（(]本中心[^。；]{0,60}(?:收受|收文)[）)]')),
    (True, re.compile(_ACTOR + _MOD + _TIME + r'(?:[（(]本中心收文日[）)])?補正說明')),
    (True, re.compile(_ACTOR + _MOD + _TIME + r'再出具[^。；，,]{0,65}(?:認證|公證)[^。；，,]{0,20}(?:影本|文件)')),
    (True, re.compile(r'(?:雖)?於[^。；，,]{0,30}補正資料中(?:表明|記載|說明)')),
    (False, re.compile(r'(?:細繹|審酌)申請人(?:於)?(?:評議申請書及)?歷次補正資料')),
    (True, re.compile(_ACTOR + _MOD + _TIME + r'將補正(?:文件|資料)寄回本中心')),
    (True, re.compile(_ACTOR + _MOD + _TIME + r'(?:致電本中心|於電話中|本中心致電通話過程)[^。；]{0,90}(?:表示|表明|說明|陳稱)[^。；]{0,65}(?:請求標的(?:仍是|為何|為)|(?:欲)?請求事項(?:即)?為|不清楚具體請求標的|不確定[^。；]{0,12}請求)')),
    (True, re.compile(r'致電申請人通知補正[，,]經其表示略以[：:][^。；]{0,70}(?:應賠償|賠償金額|請求標的)')),
)


def _excluded(text: str, match: re.Match[str]) -> bool:
    before = text[:match.start()]
    prefix = re.split(r'[。；，,]', before)[-1]
    if re.search(r'(?:通知|要求|函請|應|須|如|若|倘|將|預計|擬|承諾|尚未|未曾|並未|沒有|不曾|拒絕|未|相對人|保險公司)[^。；，,]*$', prefix):
        return True
    body = match.group()
    if re.search(r'將於|預計|擬於|承諾|尚未|未曾|並未|並非|不曾|不再|拒絕|無補正意願|不願|向相對人|向保險公司', body):
        return True
    if re.search(r'致電|電話|申請人(?:略稱|陳稱)', body):
        following = text[match.end():match.end() + 20]
        if re.match(r'[「『：:]*(?:不再|不願|拒絕|無補正意願|撤回|終止)', following):
            return True
    # 前案範圍跨句保留，直到明確轉回本案；句號本身不會重設案件範圍。
    prior = list(re.finditer(r'前案|另案|他案|先前案件', before + body))
    if prior and not re.search(r'本案|本件|本次', (before + body)[prior[-1].end():]):
        return True
    return False


def additional_response_matches(text: str) -> list[re.Match[str]]:
    """只回傳已發生的回應事件，座標仍指向未改動的輸入。"""
    matches = {}
    for require_notice, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            if require_notice and not _NOTICE.search(text[:match.start()]):
                continue
            if not _excluded(text, match):
                matches[(match.start(), match.end())] = match
    return sorted(matches.values(), key=lambda match: (match.start(), match.end()))
