"""請求簡述可取原文明示的救濟；不得用判例或既有和解義務代替。"""
import pytest
from foi_cases.policy import current_summary_options


def options(text):
    return current_summary_options([{'snippet_id':'p1-0','page':1,'start':0,'end':len(text),'text':text,'context_role':'case_fact'}])


@pytest.mark.parametrize('text,expected',[
 ('申請人嗣檢附相關單據向相對人申請理賠，惟相對人拒絕，遂提出評議申請。','向相對人申請理賠'),
 ('申請人受傷，嗣後向相對人申請失能相關保險金理賠，卻遭拒絕，爰提起本件評議。','嗣後向相對人申請失能相關保險金理賠'),
 ('本件申請人持民事判決請求系爭股份返還，實屬強制執行之範疇，核與金融消費爭議有間。','請求系爭股份返還'),
 ('申請人主張車輛受損，認相對人應予賠償等語，惟未載明賠償項目。','相對人應予賠償'),
 ('申請人表示美金投資理應還本美金才對，此種轉換與其預期有間。','理應還本美金才對'),
 ('申請人希望能以第三方鑑定之價格抵還債務而非以賤售價格認定；嗣後提出本件評議。','希望能以第三方鑑定之價格抵還債務而非以賤售價格認定'),
 ('申請人訴求欲重新認定抵債價格，及應免除違約金、利息、拖吊費等語。','訴求欲重新認定抵債價格，及應免除違約金、利息、拖吊費'),
])
def test_stated_relief_is_retained_verbatim(text,expected):
    assert expected in [r['text'] for r in options(text)]


def test_nested_product_quotes_keep_both_requests():
    text='申請人補正請求標的：「(一)追討商品甲之損失美元二萬元。（二）「商品乙」及「商品丙」之損失新臺幣一萬元。」，經查本件有程序缺失。'
    expected='(一)追討商品甲之損失美元二萬元。（二）「商品乙」及「商品丙」之損失新臺幣一萬元'
    assert expected in [r['text'] for r in options(text)]


@pytest.mark.parametrize('text',[
 '申請人尚未向相對人申請理賠，本中心請其先提出申請。',
 '本件和解書記載：「立書人不得再向相對人申請理賠」。',
 '申請人持契約，本中心認定相對人無賠償義務。',
])
def test_denial_or_waiver_is_not_current_relief(text):
    assert not options(text)
