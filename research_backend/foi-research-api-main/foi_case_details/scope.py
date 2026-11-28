"""只取Case本身的來源座標；不重寫PDF或挪用其他Case文字。"""
import copy


def check_anchors(anchors, pages):
    errors = []
    for index, anchor in enumerate(anchors):
        p, start, end = (anchor.get(k) for k in ('page', 'start', 'end'))
        quote = anchor.get('quote')
        if (type(p) is not int or type(start) is not int or type(end) is not int
                or not isinstance(quote, str) or not quote or start < 0 or end <= start
                or p not in pages or end > len(pages[p])
                or pages[p][start:end] != quote):
            errors.append('PDF_ANCHOR_MISMATCH:' + str(index))
    return errors


def scoped_sections(sections, case, code):
    if case.get('case_count') == 1:
        return copy.deepcopy(sections)
    anchors = [a for a in case.get('evidence', []) if a.get('field') == code]
    result = copy.deepcopy(sections)
    selected = []
    # 只收本碼已核對的局部理由，不加入整份header或其他Case請求。
    for section in sections.get('sections', []):
        spans = []
        if section.get('kind') != 'reasons':
            continue
        for span in section.get('spans', []):
            for anchor in anchors:
                if anchor.get('page') != span.get('page'):
                    continue
                left = max(span['start'], anchor['start'])
                right = min(span['end'], anchor['end'])
                if right > left:
                    spans.append({'page': span['page'], 'start': left, 'end': right,
                                  'text': span['text'][left-span['start']:right-span['start']]})
        # 去重與合併連續範圍，避免snippet_id碰撞。
        merged = []
        for span in sorted(spans, key=lambda s: (s['page'], s['start'], s['end'])):
            if merged and span['page'] == merged[-1]['page'] and span['start'] <= merged[-1]['end']:
                old = merged[-1]
                if span['end'] > old['end']:
                    old['text'] += span['text'][old['end']-span['start']:]
                    old['end'] = span['end']
            else:
                merged.append(span)
        if merged:
            # 下游會優先讀paragraphs；它也必須裁切，不能留整份文件段落。
            paragraphs=[]
            for paragraph in section.get('paragraphs',[]) or [{'spans':section.get('spans',[])}]:
                clipped=[]
                for span in paragraph.get('spans',[]):
                    for allowed in merged:
                        if span['page']!=allowed['page']:continue
                        left=max(span['start'],allowed['start']);right=min(span['end'],allowed['end'])
                        if right>left:
                            clipped.append({**span,'start':left,'end':right,
                                            'text':span['text'][left-span['start']:right-span['start']]})
                if clipped:paragraphs.append({**paragraph,'spans':clipped})
            selected.append({**section, 'spans': merged, 'paragraphs':paragraphs})
    result['sections'] = selected
    return result
