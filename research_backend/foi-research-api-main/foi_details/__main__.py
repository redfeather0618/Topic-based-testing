"""離線爬蟲可用CLI執行已排程細表工作，不需重分類。"""
import argparse,json
from pathlib import Path
from .worker import run_one
from .store import DetailStore
from foi_rcode.integration import load_result
from .worker import enqueue

def main():
    p=argparse.ArgumentParser(description='執行九碼細表欄位任務，不寫Sheet或正式映射')
    p.add_argument('--data-root',required=True,type=Path)
    p.add_argument('--retry-of');p.add_argument('--document-id');p.add_argument('--once',action='store_true');args=p.parse_args()
    if args.document_id:
        job=enqueue(args.data_root,load_result(args.data_root,args.document_id),retry_of=args.retry_of);print(json.dumps({'job_id':job['job_id'] if job else None}));return
    while True:
        out=run_one(args.data_root)
        if out:print(json.dumps({'job_id':out['job_id'],'status':out['status']},ensure_ascii=False))
        if args.once or out is None:break

if __name__=='__main__':main()
