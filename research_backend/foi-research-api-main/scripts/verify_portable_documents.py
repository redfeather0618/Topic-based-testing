"""真實原檔搬移／重建驗收；不執行爬蟲或分類，不更動來源。"""
import hashlib,json,shutil,tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from foi_api.app import create_app
from foi_api.config import Settings
from foi_storage.documents import rebuild,read_pdf


def run(source,output):
    source=Path(source).resolve();output=Path(output).resolve();output.mkdir(parents=True,exist_ok=True)
    samples=[]
    for kind in ('不受理決定書','評議決定書'):
        sample=next((p for p in (source/'pdfs').rglob('*.pdf') if kind in p.parts),None)
        if sample:samples.append(sample)
    # 部分歷史受理來源目錄使用「評議書」。
    if len(samples)<2:
        sample=next((p for p in (source/'pdfs').rglob('*.pdf') if '評議書' in p.parts),None)
        if sample:samples.append(sample)
    imported=next((source/'pdfs/imports').glob('*.pdf'),None)
    if imported:samples.append(imported)
    if not samples:raise RuntimeError('缺少真實PDF，不得宣稱驗收成功')
    with tempfile.TemporaryDirectory(prefix='foi-portable-') as folder:
        old=Path(folder)/'source';new=Path(folder)/'moved';expected={};protected={}
        for p in samples:
            raw=p.read_bytes();digest=hashlib.sha256(raw).hexdigest();doc='doc-'+digest
            relative=p.relative_to(source);target=old/relative;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
            expected[doc]=raw;protected[str(p)]=digest
            for result in (source/'api/rcode').glob('*/'+doc+'.json'):
                target=old/result.relative_to(source);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(result,target)
        before={str(p.relative_to(old)):hashlib.sha256(p.read_bytes()).hexdigest() for p in old.rglob('*.json')}
        initial=rebuild(old);shutil.move(str(old),str(new))
        headers={'Authorization':'Bearer isolated-portability-test'};checks=[]
        for phase in ('moved_database','rebuilt_database'):
            if phase=='rebuilt_database':
                (new/'api/documents.sqlite3').unlink();rebuild(new)
            with TestClient(create_app(Settings(token='isolated-portability-test',data_root=new,annotation_root=new/'gold'))) as client:
                for doc,raw in expected.items():
                    url='/api/v1/rcode/documents/'+doc
                    assert client.get(url+'/pdf').status_code==401
                    metadata=client.get(url,headers=headers);assert metadata.status_code==200 and metadata.json()['available']
                    response=client.get(url+'/pdf',headers=headers);assert response.status_code==200 and response.content==raw
                    assert client.get(url+'/pdf?download=true',headers=headers).content==raw
                    checks.append({'phase':phase,'document_id':doc,'sha256':hashlib.sha256(response.content).hexdigest(),'status':'PASS'})
        after={str(p.relative_to(new)):hashlib.sha256(p.read_bytes()).hexdigest() for p in new.rglob('*.json')}
        assert before==after
        assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==digest for p,digest in protected.items())
    report={'initial_index':initial,'real_samples':len(samples),'checks':checks,'classification_json_unchanged':True,'source_pdfs_unchanged':True,'classification_rerun':False}
    (output/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--data-root',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args();run(args.data_root,args.output)
