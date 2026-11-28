"""產生唯讀小批次計畫及逐檔表格，不複製PDF。"""
import argparse
from pathlib import Path
from foi_storage import default_data_root
from foi_storage.migration import plan_migration,preflight,encoded


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root',type=Path,default=default_data_root())
    parser.add_argument('--source-manifest',required=True,type=Path)
    parser.add_argument('--plan',required=True,type=Path)
    args=parser.parse_args();plan=plan_migration(args.data_root,args.source_manifest);checks=preflight(plan)
    args.plan.parent.mkdir(parents=True,exist_ok=True)
    with args.plan.open('xb') as stream:stream.write(encoded(plan))
    lines=['# 小批次複製清單','','只複製、不刪除、不覆寫。回復時停用本批次衍生索引，原件仍在原路徑。','',
           '|record_id|案號|SHA-256|bytes|來源／回復位置|目的|引用metadata|動作|碰撞|',
           '|---|---|---|---|---|---|---|---|---|']
    for item,check in zip(plan['files'],checks):
        values=[item[k] for k in ('record_id','case_number','sha256','size','source','destination','reference','action')]
        lines.append('|'+ '|'.join(str(v).replace('|','\\|') for v in [*values,check['collision']])+'|')
    with args.plan.with_suffix('.md').open('x',encoding='utf8') as stream:stream.write('\n'.join(lines)+'\n')
    print(f'已產生{len(checks)}檔唯讀計畫：{args.plan}')


if __name__=='__main__':main()
