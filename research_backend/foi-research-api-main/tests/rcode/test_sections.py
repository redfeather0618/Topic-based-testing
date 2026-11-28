from foi_rcode.sections import split_sections

def test_structure_and_quoted_numbering():
 pages=["金融消費評議中心不受理決定書\n【115年評字第1號】\n主 文\n申請不受理。\n判斷理由\n一、按「一、缺失。\n二、非爭議。」定有明文。\n二、本件內容跨頁", "-第2頁，共2頁-\n接續文字。\n三、據上論結，決定如主文。\n中華民國115年5月8日\n財團法人金融消費評議中心\n以上正本與原本無異。\n申請人得另循民事法律救濟途徑解決。"]
 result=split_sections(pages)
 assert [s['kind'] for s in result['sections']]==['header','disposition','reasons','closing']
 reasons=next(s for s in result['sections'] if s['kind']=='reasons')
 assert [p['label'] for p in reasons['paragraphs']]==['一','二','三']
 assert reasons['paragraphs'][-1]['role']=='conclusion'
 assert len(reasons['paragraphs'][1]['spans'])==2
 for section in result['sections']:
  for span in section['spans']:assert pages[span['page']-1][span['start']:span['end']]==span['text']
 for i,page in enumerate(pages,1):
  spans=[sp for s in result['sections'] for sp in s['spans'] if sp['page']==i]
  assert ''.join(sp['text'] for sp in spans)==page

def test_missing_headings_not_invented():
 result=split_sections(['只有文字'])
 assert result['status']=='needs_review'
 assert result['sections'][0]['kind']=='unclassified'

def test_general_inline_numbering_does_not_split():
 pages=['標題\n主文\n不受理。\n判斷理由\n一、正文提及二、非屬金融爭議。\n二、本件結論。']
 reasons=split_sections(pages)['sections'][-1]
 assert len(reasons['paragraphs'])==2
