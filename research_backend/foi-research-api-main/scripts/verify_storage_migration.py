"""唯讀核對原件、目的檔與metadata快照。"""
import argparse,json
from pathlib import Path
from foi_storage.migration import verify_migration


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(verify_migration(json.loads(args.plan.read_bytes())),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
