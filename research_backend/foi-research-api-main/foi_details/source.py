"""唯讀載入已封存規則及人工快照，原始來源不寫回。"""
import hashlib,json,os
from dataclasses import dataclass
from pathlib import Path
from foi_api.annotations_import import build_dataset
from .contract import FIELDS,effective_rules

@dataclass
class RuleSource:
    fingerprint: str
    snapshot: dict
    rules: dict
    cases: list
    conflicts: dict


def source_path():
    value=os.environ.get('FOI_DETAIL_SOURCE_SNAPSHOT')
    return Path(value).expanduser().resolve() if value else Path(__file__).resolve().parent.parent/'data/annotations/20261016-naming/snapshot.json'


def load_source(path=None):
    path=Path(path) if path is not None else source_path()
    if not path.exists():return None
    raw=path.read_bytes();digest=hashlib.sha256(raw).hexdigest()
    if digest!=path.with_suffix('.sha256').read_text(encoding='ascii').strip():raise ValueError('DETAIL_SOURCE_HASH_MISMATCH')
    snapshot=json.loads(raw.decode('utf-8-sig'));dataset=build_dataset(snapshot,digest)
    rules={};conflicts={}
    for code in FIELDS:
        matches=[s for s in snapshot['sheets'] if s['title'].startswith('規則_'+code+'_')]
        if len(matches)!=1:raise ValueError('DETAIL_RULE_SOURCE_INCOMPLETE')
        sheet=matches[0]
        rows=[{'source_row':i+1,'cells':v} for i,v in enumerate(sheet['values']) if v and str(v[0]).startswith(code+'-')]
        if not rows:raise ValueError('DETAIL_RULE_SOURCE_EMPTY')
        rules[code]={'title':sheet['title'],'rows':rows}
        # 已確認採專屬Codebook，保留過時總覽索引差異，不重寫Sheet。
        overview=next((s for s in snapshot['sheets'] if s['title']=='標註規則與欄位說明'),{})
        stale=[i+1 for i,v in enumerate(overview.get('values',[])) if v and v[0]==code and any('待設計' in str(c) for c in v)]
        if stale:conflicts[code]={'kind':'overview_status_differs','source_rows':stale,'policy':'dedicated_codebook','blocking':False}
    sheets={s['title']:s for s in snapshot['sheets']}
    for case in dataset['cases']:
        for d in case['details'].values():
            if d.get('source_sheet') and d.get('source_row'):
                table=sheets[d['source_sheet']]['values'];headers=table[0];rawrow=table[d['source_row']-1]
                d['annotator']=rawrow[headers.index('標註者')] if '標註者' in headers and len(rawrow)>headers.index('標註者') else None
                d['reviewer']=rawrow[headers.index('檢核者')] if '檢核者' in headers and len(rawrow)>headers.index('檢核者') else None
    # R01右側有允許值輔助欄，只讀前九欄，避免重複表頭混入個案。
    from foi_api.annotations_import import table,identity,text,status
    main=next(s for s in snapshot['sheets'] if s['title']=='01_Case_Screening')
    mainrows={identity(r['case_id']):r for _,r in table(main,{'case_id','R01','R02','R06','R09'})}
    r01=next(s for s in snapshot['sheets'] if s['title']=='R01_申請不合程式')
    narrow={**r01,'values':[r[:9] for r in r01['values']]}
    details={}
    for number,row in table(narrow,{'案件編號','初始程式缺失','補正結果','最終剩餘缺失','關鍵依據原文'}):
        key=identity(row['案件編號'])
        if key is None:continue
        if key in details:raise ValueError('DUPLICATE_R01_DETAIL')
        details[key]=(number,row)
    for case in dataset['cases']:
        row=mainrows.get(case['case_id'],{})
        case['supported_r_labels'].update({code:text(row.get(code)) or None for code in ('R01','R02','R06','R09')})
        found=details.get(case['case_id'])
        if found and case['supported_r_labels']['R01']=='YES':
            number,d=found
            case['details']['R01']={'status':'valid','source_sheet':r01['title'],'source_row':number,'fields':{f:d.get(f) or None for f in FIELDS['R01']},'evidence':d.get('關鍵依據原文'),'annotation_status':status(d.get('標註狀態')),'review_status':status(d.get('檢核狀態')),'annotator':d.get('標註者'),'reviewer':d.get('檢核者'),'quality_issues':[]}
    for code in ('R02','R06','R09'):
        rules[code]=effective_rules(code)
        conflicts[code]={'kind':'source_sheet_not_final_project_overlay_approved','policy':'maintainer_approved_project_overlay','blocking':False,'rule_version':rules[code]['rule_version']}
    policy=json.loads(Path(__file__).with_name('date_selection_rules.json').read_text('utf8'))
    for code in ('R04','R05'):
        rules[code]['date_selection_policy']={**policy,'decisions':[d for d in policy['decisions'] if d['r_code']==code]}
    return RuleSource(digest,snapshot,rules,dataset['cases'],conflicts)
