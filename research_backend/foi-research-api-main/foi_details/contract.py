"""細表本地契約；不擴寫人工主表統計API的五碼契約。"""
import hashlib,json
from pathlib import Path
from foi_api.annotations_import import FIELDS as LEGACY_FIELDS,ENUMS
RULE_PATH=Path(__file__).with_name('procedure_rules.json')
RULE_DIGEST=hashlib.sha256(RULE_PATH.read_bytes()).hexdigest()
PROJECT_RULES=json.loads(RULE_PATH.read_text(encoding='utf8'))
RULE_VERSION=PROJECT_RULES['version']+':'+RULE_DIGEST
NEW_CODES=('R01','R02','R06','R09')
DEFECTS=('請求標的不明確','欠缺評議申請書','欠缺簽名或蓋章','申請意思表示不明確','欠缺身分證明文件','欠缺必要同意文件','欠缺代理或授權文件','欠缺其他必要佐證資料','其他程式缺失')
CORRECTIONS=('未補正','部分補正','補正不足','未通知補正','無法判斷')
FIELDS={**LEGACY_FIELDS,'R01':['初始程式缺失','補正結果','最終剩餘缺失'],**{c:['程序情境類型','本次請求範圍','判斷理由','適用條件'] for c in ('R02','R06','R09')}}
FIELDS['R06']+=['不適格對象'];FIELDS['R09']+=['適用依據']
FIELDS=dict(sorted(FIELDS.items()))
SCENARIOS={c:tuple(r['name'] for r in PROJECT_RULES['rules'] if r['r_code']==c) for c in ('R02','R06','R09')}
EXTRACTIVE={c:tuple(f for f in FIELDS[c] if f not in ('程序情境類型','不適格對象')) for c in SCENARIOS}
def overlay_digest():return hashlib.sha256(RULE_PATH.read_bytes()).hexdigest()
def effective_rules(code):
 if overlay_digest()!=RULE_DIGEST:raise ValueError('PROCEDURE_RULES_CHANGED_RESTART_REQUIRED')
 rows=[{'source_row':i+1,'cells':[r['rule_id'],'程序情境',r['name'],r['definition'],r['boundary'],'專案核准：'+PROJECT_RULES['version']]} for i,r in enumerate(PROJECT_RULES['rules']) if r['r_code']==code]
 return {'title':'專案程序情境_'+code,'rows':rows,'rule_version':RULE_VERSION,'authority':PROJECT_RULES['authority'],'source_sheet_status':'尚未定版'}
