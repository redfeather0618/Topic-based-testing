"""預設dry-run；指定--execute才複製並啟用已驗證的路徑索引。"""
import argparse,json
from pathlib import Path
from foi_storage.migration import apply_migration


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    print(json.dumps(apply_migration(json.loads(args.plan.read_bytes()),execute=args.execute),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
