"""R01 嚴格補充來源鏈；不推填或改寫草稿值。

文字輸入必須來自實際連續來源。片段輸入應使用 source_witness_chains，
且選取證據須保留返回鏈的全部 ID；扁平 ID 清單僅供檢索，不代表證據充分。
"""
import re

IDENTITY = '欠缺身分證明文件'
AGENCY = '欠缺代理或授權文件'
NECESSARY = '欠缺其他必要佐證資料'
OTHER = '其他程式缺失'


def _current(text, responses=False):
    from .procedures import r01_fact_view
    text = r01_fact_view(text, retain_responses=responses)
    # 他案認定不會因句號結束便自動轉成本件認定。
    text = re.sub(r'(?:前案|另案|他案|先前案件)(?:(?!本案|本件|本次)[\s\S])*', '', text)
    if not responses:
        text = re.sub(r'申請人(?:主張|陳稱|表示)[^。；]*(?:[。；]|$)', '', text)
    return text


def correction_support(text):
    """僅認實際經過；送達失敗與未接電話不證明有回應或完全無回應。"""
    from .procedures import has_correction_response, has_explicit_no_correction
    current = _current(text, responses=True)
    response = has_correction_response(current)
    notice = bool(re.search(r'(?:本中心|中心)[^。；]{0,100}(?:通知|函請|曉諭|書函|(?<!申)請)[^。；]{0,100}補正', current))
    refusal = bool(re.search(r'申請人[^。；]{0,35}(?:表明|表示)[^。；]{0,12}(?:不再|拒絕|不願)(?:補正|提供)[^。；]{0,25}(?:資料|文件)', current))
    return {'has_notice': notice, 'has_response': response,
            'explicit_no_correction': notice and not response and (has_explicit_no_correction(current) or refusal)}


def _stage(text, stage):
    if stage not in ('any', 'initial', 'remaining'):
        raise ValueError('invalid R01 source stage')
    from .procedures import r01_initial_view, r01_remaining_view
    current = _current(text, responses=True)
    if stage == 'initial':
        current = r01_initial_view(current)
        # 申請後死亡所生承受缺失，不回填為最初缺失；他人死亡不適用。
        death = re.search(r'申請人(?:已)?於[^。；，,]{0,25}(?:往生|身故)|申請人[^。；]{0,15}提起評議(?:申請)?後死亡|嗣於提起評議(?:申請)?後死亡', current)
        if death:
            current = current[:death.start()]
    elif stage == 'remaining' and correction_support(current)['has_response']:
        current = r01_remaining_view(current)
    return _current(current)


def supports_defect(label, text, *, stage='any'):
    """D05/D07/D08/D09 的額外正向證據，不能用來略過來源檢核。

    未知回傳 False。通知只是待履行事項；沒有最終缺件記載時，只有明示
    完全未補正，才可將通知中的同一缺失保留為最終缺失。
"""
    view = _stage(text, stage)
    state = correction_support(text)
    if stage == 'remaining' and not state['has_response'] and not state['explicit_no_correction']:
        # 仍可採用最終明示缺件，但不能只採用最初通知。
        notice_allowed = False
    else:
        notice_allowed = True
    # 條件式說明不證明本件實際有代理人或缺件。
    view = re.sub(r'(?:如|若)(?:有|需|欲)[^。；]*', '', view)
    notice = r'(?:本中心|中心)[^。；]{0,100}(?:通知|函請|曉諭|書函|(?<!申)請)[^。；]{0,100}補正[^。；]{0,150}'
    missing = r'(?:尚缺|欠缺|尚無|仍無|未(?:提出|檢附|檢具|提供|補正))(?:(?!已提出|已提供|已檢附|已補正|嗣提出|嗣提供|僅提出|及提出|並提出)[^。；]){0,55}'
    if label == IDENTITY:
        document = r'(?:身分證(?:正反面)?(?:影本)?|身分證明文件|全戶戶籍謄本|現戶戶籍謄本|繼承系統表)'
        return bool(re.search(missing + document, view) or (notice_allowed and re.search(notice + document, view)))
    if label == AGENCY:
        document = r'(?:委任書|代理委任書|授權書|法定代理人關係證明文件|代理權證明文件)'
        return bool(re.search(missing + document, view) or (notice_allowed and re.search(notice + document, view)))
    if label == NECESSARY:
        # 具體資格文件、缺件認定、程序採用三者須並存；泛稱實體資料不適用。
        specific = re.search(r'(?:清算(?:程序)?(?:展期|完結)|法人格存續|當事人能力)', view)
        document_missing = re.search(r'(?:尚無|仍無|未(?:檢附|提出|檢具|提供))[^。；]{0,70}(?:清算|法院)[^。；]{0,35}(?:文件|資料|事證)', view)
        adoption = re.search(r'(?:難認|難以|無法|尚難)[^。；]{0,80}(?:法人格|清算|當事人能力)[^。；]{0,120}(?:不合程式)|(?:法人格存續|清算狀態)[\s\S]{0,180}(?:申請(?:評議)?不合程式)', view)
        # 初始通知要求特定資格資料，另有本案最終程序採用，才支援初始分類。
        if stage == 'initial':
            return bool(specific and re.search(notice + r'清算[^。；]{0,45}(?:資料|文件)', view) and re.search(r'申請(?:評議)?不合程式', _current(text)))
        return bool(specific and document_missing and adoption)
    if label == OTHER:
        # 不將單獨 R06 當事人不適格直接轉為 R01 文件缺失。
        adopted = bool(re.search(r'申請(?:評議)?不合程式|金融消費者保護法第24條第2項第1款', _current(text)))
        whole = _current(text)
        history = whole if stage == 'remaining' else view
        named_requirement = any(re.search(pattern, history) for pattern in (
            r'(?:本中心|中心)[^。；]{0,140}(?:通知|(?<!申)請)[^。；]{0,100}(?:補正|提出)[^。；]{0,100}以[^。；]{0,40}為(?:評議之)?申請人',
            r'(?:本中心|中心)[^。；]{0,160}通知[^。；]{0,65}補正[^。；]{0,45}全體繼承人為申請人',
            r'(?:本中心|中心)[^。；]{0,160}(?:通知|(?<!申)請)[^。；]{0,80}確認本件申請人為何人',
            r'(?:本中心|中心)[^。；]{0,160}通知[^。；]{0,35}全體繼承人[^。；]{0,70}承受之聲明',
            r'(?:本中心|中心)[^。；]{0,120}(?:電話聯繫|通知)[^。；]{0,100}補正[^。；]{0,60}申請人欄位需填寫全體繼承人',
        ))
        existing = re.search(r'評議申請書(?:之|中之|中)?申請人(?:之)?欄|評議申請書事實及理由欄|申請人(?:前|已|曾|於[^。；]{0,35})?(?:線上)?(?:提出|填具)評議申請(?:書)?|申請人已[^。；]{0,20}死亡', history)
        unresolved = re.search(r'(?:迄|逾期|仍|尚)[^。；]{0,20}未[^。；]{0,25}(?:補正|收到|收受|提出)|非以[^。；]{0,35}(?:名義|申請人)|未列名為申請人|承受之聲明', view)
        final_named = stage != 'remaining' or not state['has_response'] or bool(re.search(r'(?:仍未|尚未|未)[^。；]{0,50}(?:以[^。；]{0,40}為申請人|全體繼承人|申請人欄|承受)', view))
        return bool(adopted and named_requirement and existing and unresolved and final_named)
    if label == '欠缺必要同意文件':
        # 最後未有其他繼承人同意的認定，不回填申請最初或通知要求。
        if stage == 'initial':return False
        return bool(re.search(r'未有申請人已取得其他繼承人全體同意之相關證據',view) and re.search(r'申請(?:評議)?不合程式',_current(text)))
    return False


def supported_defects(text, *, stage='any'):
    return {label for label in (IDENTITY, AGENCY, NECESSARY, OTHER)
            if supports_defect(label, text, stage=stage)}


def source_witness_chains(chunks, label, *, stage='any'):
    """最短連續 ID 鏈；缺段或法條片段均斷鏈。

    換頁沿用既有階段片段約定：下一頁且下一段從零開始；同頁須 end/start
    完全相接。ID 與座標維持原樣，不在此修補或製造證據。
    """
    groups = []
    previous = None
    for c in chunks:
        if c.get('context_role') == 'statute_template':
            previous = None
            continue
        if not all(k in c for k in ('snippet_id', 'page', 'start', 'end')):
            previous = None
            continue
        adjacent = previous is not None and (
            (c['page'] == previous['page'] and c['start'] == previous['end']) or
            (c['page'] == previous['page'] + 1 and c['start'] == 0))
        if not adjacent:
            groups.append([])
        groups[-1].append(c)
        previous = c
    result = []
    for group in groups:
        whole = ''.join(c.get('text', c.get('quote', '')) for c in group)
        if not supports_defect(label, whole, stage=stage):
            continue
        for size in range(1, len(group) + 1):
            for start in range(len(group) - size + 1):
                part = group[start:start + size]
                ids = tuple(c['snippet_id'] for c in part)
                if any(set(chain) <= set(ids) for chain in result):
                    continue
                text = ''.join(c.get('text', c.get('quote', '')) for c in part)
                if supports_defect(label, text, stage=stage):
                    # 初始證據必須位於完整來源的初始視圖內，不能丟失死亡界線。
                    if stage == 'initial' and _stage(text, stage) not in _stage(whole, stage):
                        continue
                    # 完整來源已有實質補件時，最終證據鏈亦須包含回應經過，
                    # 避免只選最初缺件句、將它誤當補正後仍欠缺的認定。
                    if stage == 'remaining' and correction_support(whole)['has_response'] and not correction_support(text)['has_response']:
                        continue
                    result.append(ids)
    return result


def source_witness_ids(chunks, label, *, stage='any'):
    chains = source_witness_chains(chunks, label, stage=stage)
    return list(dict.fromkeys(sid for chain in chains for sid in chain))
