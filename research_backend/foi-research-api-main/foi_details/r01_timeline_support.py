"""R01 補正通知、實際回應及明確回指的狹義證據；不分類、不寫來源。

timeline_evidence 的座標指向原始輸入字串。輸入須為按原文排序的本案
程序事實，不使用法條或已裁切的階段視圖。空結果只表示此工具未證明，
不表示該缺失已補正。
"""
import re


_DOCUMENTS = {
    '欠缺評議申請書': r'評議申請書(?:正本)?',
    '欠缺身分證明文件': r'身分證(?:正反面)?(?:影本)?|身分證明文件',
    '欠缺代理或授權文件': r'委任書|授權書|代理權證明文件',
    '欠缺必要同意文件': r'個人資料(?:蒐集|處理|利用)同意書',
    '欠缺其他必要佐證資料': r'相關佐證(?:資料)?|必要佐證資料',
}
_TITLE = r'(?:評議申請書|委任書|授權書|身分證(?:正反面)?影本)'


def _view(text):
    chars = [(c, i) for i, c in enumerate(text) if not c.isspace()]
    joined = ''.join(c for c, _ in chars)
    hidden = set()
    for m in re.finditer(r'[-－—]?第\d+頁[，,、]共\d+頁[-－—]?', joined):
        hidden.update(range(m.start(), m.end()))
    chars = [c for i, c in enumerate(chars) if i not in hidden]
    view = ''.join(c for c, _ in chars)
    # 商業爭議、自述已交件及引述通知不當作中心認定；保留正式文件標題。
    view = re.sub(r'「[^」]*」|『[^』]*』|｢[^｣]*｣',
                  lambda m: m[0] if re.fullmatch(_TITLE, m[0][1:-1]) else '·' * len(m[0]), view)
    return view, [i for _, i in chars]


def _documents(body):
    labels = {label for label, pattern in _DOCUMENTS.items() if re.search(pattern, body)}
    if '評議申請書' in body and re.search(r'簽名|蓋章|親簽|簽署', body):
        labels.add('欠缺簽名或蓋章')
        labels.discard('欠缺評議申請書')
    if re.search(r'具體請求標的|具體[、，,]明確[^。；]{0,15}請求標的', body):
        labels.add('請求標的不明確')
    if re.search(r'爭議之保單[^。；]{0,25}事實經過[^。；]{0,25}請求依據等相關資料', body):
        labels.add('欠缺其他必要佐證資料')
    return labels


def _events(view):
    notices, replies = [], []
    for sentence in re.finditer(r'[^。；]+', view):
        text = sentence[0]
        if re.search(r'前案|另案|他案|先前案件', text):
            continue
        notice = re.search(r'本中心[^。；]{0,40}(?:通知|函請)申請人[^。；]{0,40}?(?:補正|再行提供)', text)
        if notice and (re.search(r'(?:倘|若|如|假設|主張|表示|稱)[^。；，,]*$', text[:notice.start()])
                       or re.search(r'未(?:曾|經)?(?:通知|函請)|(?:擬|將)(?:通知|函請)', notice[0])):
            notice = None
        if notice:
            end = len(text)
            next_actor = re.search(r'(?:復經|經)?申請人(?:雖|再行|嗣|復|已|於|提出|提供|補正)', text[notice.end():])
            if next_actor:
                end = notice.end() + next_actor.start()
            body = text[notice.end():end]
            # 條件式代理說明不證明本件實際有代理文件欠缺。
            body = re.split(r'(?:如|若)(?:有|需|欲)', body, maxsplit=1)[0]
            notices.append((sentence.start() + notice.start(), sentence.start() + end, _documents(body)))
        pattern = (r'申請人(?:之代理人)?(?:雖|再行|再次|嗣|復|已|業已){0,3}'
                   r'(?:於[^。；，,]{0,30})?(?:(?:提出|提供)(?:補充資料|補正資料|補件資料|'
                   r'有[^。；，,]{0,20}簽名之評議申請書|評議申請書|委任書|身分證(?:正反面)?影本)|補正說明)')
        pattern += r'|本中心(?:於[^。；，,]{0,30})?(?:收受|收到)申請人(?:之)?(?:補正|補充|補件)資料'
        pattern += r'|(?:經)?申請人(?:於[^。；，,]{0,30})?本中心致電通話過程表示'
        for reply in re.finditer(pattern, text):
            before = text[:reply.start()]
            if re.search(r'(?:通知|要求|函請|應|須|擬|將|承諾|未|相對人|表示)[^。；，,]*$', before):
                continue
            tail = text[reply.start():]
            if re.search(r'向(?:保險公司|相對人)', tail):
                continue
            # 實際提交清單止於後續反向認定或補充資料內的主張。
            submitted = re.split(r'惟|然而|然|但|[，,](?=另|本中心)|且已補正完備|(?:中)?(?:說明|表示|主張|認為)', tail, maxsplit=1)[0]
            phone = '本中心致電通話過程表示' in reply[0]
            if phone:
                submitted = tail
            start = sentence.start() + reply.start()
            if not re.search(r'補充|補正|補件', reply[0]) and not any(n[0] < start for n in notices):
                continue
            replies.append((start, start + len(submitted), set() if phone else _documents(submitted)))
    return notices, replies


def timeline_evidence(text, value, phase):
    """回傳必要原文字元區間 (start, end)；無明確支持則回傳空清單。

    initial 限首次實際回應前的具體補正通知；remaining 須實際回應後
    明確回指；cured 須確實提出先前要求的文件。最終未再提及不表示
    已補，單純提出申請書也不表示已補簽名。
    """
    if phase not in ('initial', 'remaining', 'cured') or not isinstance(text, str):
        return []
    view, origins = _view(text)
    notices, replies = _events(view)
    proofs = []
    if phase == 'initial':
        first = min((r[0] for r in replies), default=len(view))
        proofs = [(a, b) for a, b, labels in notices if a < first and value in labels]
        proofs = proofs[:1]
    else:
        from .procedures import has_correction_response
        if phase == 'remaining' and not replies and not has_correction_response(text):
            # 具體通知後明示完全未補正；通知與未接電話均不是實際回應。
            for notice in reversed(notices):
                if value not in notice[2]:
                    continue
                tail = view[notice[1]:]
                none = re.search(r'申請人(?:迄今|逾期|仍|尚)?未(?:向本中心)?補正(?:資料)?', tail)
                if none and not re.search(r'(?:本中心[^。；]{0,35}(?:通知|函請)|已補正完備|均已補齊)', tail[:none.start()]):
                    a = notice[1] + none.start()
                    proofs = [notice[:2], (a, notice[1] + none.end())]
                    break
        # 最終認定只能接最後實際回應；較早未補句不壓過其後補件。
        candidates = replies[-1:] if phase == 'remaining' else list(reversed(replies))
        for reply in candidates:
            prior = [n for n in notices if n[1] <= reply[0]]
            if not prior:
                continue
            notice = prior[-1]
            if value not in notice[2]:
                continue
            after = view[reply[1]:]
            if phase == 'cured':
                if value in reply[2]:
                    # 同一文件後續仍明示欠缺時，不宣告已補正。
                    unresolved = re.search(r'(?:仍|尚)(?:未|無)[^。；]{0,45}', after)
                    if unresolved and value in _documents(unresolved[0]):
                        continue
                    proofs = [notice[:2], reply[:2]]
                    break
                continue
            if value in reply[2] or re.search(r'已補正完備|均已補齊|全部補正完成', view[reply[0]:]):
                continue
            # 只承接同一通知的明確缺件，不由後來出現的缺件倒填初始。
            for missing in re.finditer(r'(?:申請人)?(?:仍未(?:提出|提供|補正)|均未見申請人)[^。；]+', after):
                if value in _documents(missing[0]) and not re.search(r'相對人[^。；，,]*$', after[:missing.start()]):
                    proofs = [notice[:2], reply[:2], (reply[1] + missing.start(), reply[1] + missing.end())]
                    break
            if proofs:
                break
            if value == '欠缺其他必要佐證資料' and '本中心致電通話過程表示' in view[reply[0]:reply[1]]:
                refusal = re.search(r'無(?:相關)?資料(?:要|可)再提出', view[reply[0]:])
                if refusal:
                    proofs = [notice[:2], reply[:2], (reply[0] + refusal.start(), reply[0] + refusal.end())]
                    break
            reference = re.search(r'(?:惟|然|但)?(?:申請人)?仍未(?:提出|提供|補正)前開(?:文件|事項)', after)
            if not reference:
                continue
            prefix = after[:reference.start()]
            # 不跨越另一通知或競爭文件名稱建立回指。
            interval = view[reply[0]:reply[1] + reference.start()]
            if re.search(r'本中心[^。；]{0,35}(?:通知|函請|另請)|相對人[^。；]{0,10}$', interval):
                continue
            if any(_documents(prefix)):
                continue
            end = reply[1] + reference.end()
            proofs = [notice[:2], reply[:2], (reply[1] + reference.start(), end)]
            break
    if not proofs and value == '欠缺必要同意文件' and phase == 'remaining':
        # 只有原文明示尾頁簽署承載個資同意，且該同一簽署仍缺時才承接。
        consent = re.search(r'評議申請書(?:之)?尾頁[^。；]{0,35}個資[^。；]{0,35}(?:無法|尚無法)確切得知[^。；]{0,35}是否同意本中心[^。；]{0,20}個資', view)
        if consent and not re.search(r'已同意本中心|已提出[^。；]{0,20}個人資料[^。；]{0,15}同意書', view[consent.end():]):
            chain = timeline_evidence(text, '欠缺簽名或蓋章', 'remaining')
            if chain and origins[consent.start()] < chain[-1][0]:
                return [(origins[consent.start()], origins[consent.end() - 1] + 1)] + chain
    return [(origins[a], origins[b - 1] + 1) for a, b in proofs if a < b]


def timeline_support(text, value, phase):
    return bool(timeline_evidence(text, value, phase))


def timeline_witness_ids(chunks, value, phase):
    """回傳完整證據鏈全部原文 ID，維持來源順序與中間段落。

    須傳入階段遮罩前的完整本案程序事實。回傳鏈包含中間文字；驗證時
    必須要求所選證據含全部 ID，單獨最終回指不能證明前提。來源同頁
    座標不連續、逆序、缺頁或座標不明時，不跨缺口建立鏈。
    """
    facts = [c for c in chunks if c.get('context_role') != 'statute_template']
    groups = []
    previous = None
    for chunk in facts:
        text = chunk.get('text', chunk.get('quote', ''))
        valid = (all(type(chunk.get(k)) is int for k in ('page', 'start', 'end'))
                 and chunk['start'] >= 0 and chunk['end'] == chunk['start'] + len(text))
        if not valid:
            previous = None
            continue
        adjacent = previous is not None and (
            (chunk['page'] == previous['page'] and chunk['start'] == previous['end'])
            or (chunk['page'] == previous['page'] + 1 and chunk['start'] == 0))
        if not adjacent:
            groups.append([])
        groups[-1].append(chunk)
        previous = chunk
    for group in groups:
        ranges, pieces, offset = [], [], 0
        for chunk in group:
            text = chunk.get('text', chunk.get('quote', ''))
            pieces.append(text)
            ranges.append((offset, offset + len(text), chunk['snippet_id']))
            offset += len(text) + 1
        spans = timeline_evidence('\n'.join(pieces), value, phase)
        if spans:
            start, end = min(a for a, _ in spans), max(b for _, b in spans)
            return list(dict.fromkeys(sid for a, b, sid in ranges if a < end and start < b))
    return []
