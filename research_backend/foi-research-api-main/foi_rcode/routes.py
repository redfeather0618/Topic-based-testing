"""同步 PDF 分類與結果查詢；不啟動模型或爬蟲。"""
from fastapi import APIRouter,Depends,Request,Query,Response
from foi_api.models import ApiError
from .core import VERSION

def router(root,authorize,write_authorize=None):
    r=APIRouter(prefix='/api/v1/rcode',dependencies=[Depends(authorize)],tags=['不受理代號'])
    @r.post('/classify',dependencies=[Depends(write_authorize or authorize)],summary='上傳 PDF，直接回傳文件層 R Code 與待確認原因',
            openapi_extra={'requestBody':{'required':True,'content':{'application/pdf':{'schema':{'type':'string','format':'binary'}}}}})
    async def classify(request:Request):
        raw=bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw)>20_000_000:raise ApiError(413,'too_large','PDF 超過 20MB')
        from .integration import classify_and_store
        from .csv_export import CsvExportError
        from foi_details.worker import DetailQueueError
        try:value,_=classify_and_store(root,bytes(raw))
        except DetailQueueError:raise ApiError(503,'DETAIL_QUEUE_FAILED','分類結果已保存，但細表排程失敗，請重試') from None
        except CsvExportError:raise ApiError(503,'CSV_EXPORT_FAILED','分類結果已保存，但CSV匯出未完成，請稍後重試') from None
        except Exception:raise ApiError(422,'PDF_PARSE_FAILED','PDF 無法解析或超過限制') from None
        return value
    @r.get('/results/{document_id}',summary='查詢目前分類版本的結果')
    def result(document_id:str,response:Response,version:str=Query(default=VERSION,pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$')):
        from .integration import load_result
        try:
            from pathlib import Path
            import hashlib
            load_result(root,document_id,version)  # 先驗證ID，再組來源路徑。
            raw=(Path(root)/'api/rcode'/version/(document_id+'.json')).read_bytes()
            value=load_result(root,document_id,version,raw=raw)
            response.headers['X-Result-SHA256']=hashlib.sha256(raw).hexdigest()
            return value
        except FileNotFoundError:raise ApiError(404,'not_found','尚無此文件版本的分類結果') from None
        except ValueError:raise ApiError(422,'invalid_result','識別碼或已保存結果不符') from None
    @r.get('/records/{record_id}/versions',summary='官方來源記錄的分類版本與失敗歷史；不是正式 Case 映射')
    def versions(record_id:str):
        from .integration import record_versions
        events=record_versions(root,record_id)
        return {'record_id':record_id,'latest':events[-1] if events else None,'events':events}
    @r.get('/sections/{document_id}',summary='查詢PDF主文、判斷理由及原文段落位置')
    def sections(document_id:str,response:Response):
        import re,json
        from pathlib import Path
        from .sections import VERSION as SECTION_VERSION
        if not re.fullmatch(r'doc-[a-f0-9]{64}',document_id):raise ApiError(422,'invalid_document_id','文件ID格式錯誤')
        path=Path(root)/'api'/'sections'/SECTION_VERSION/(document_id+'.json')
        if not path.exists():raise ApiError(404,'not_found','尚無章節解析結果，請重新處理此PDF')
        import hashlib
        raw=path.read_bytes();response.headers['X-Section-SHA256']=hashlib.sha256(raw).hexdigest()
        return json.loads(raw.decode('utf8'))
    @r.get('/documents/{document_id}',summary='查詢原始PDF可用性與分類版本；受理及不受理均可查詢')
    def document(document_id:str):
        from foi_storage.documents import describe
        try:return describe(root,document_id)
        except ValueError:raise ApiError(422,'invalid_document','文件識別碼或結果不符') from None
    @r.get('/documents/{document_id}/pdf',summary='預覽或下載SHA-256完全相符的原始PDF',
           responses={200:{'content':{'application/pdf':{'schema':{'type':'string','format':'binary'}}}},
                      404:{'description':'原檔不可用'},409:{'description':'原檔雜湊或路徑驗證失敗'}})
    def original(document_id:str,download:bool=False):
        from foi_storage.documents import read_pdf
        from fastapi.responses import Response
        try:raw=read_pdf(root,document_id)
        except FileNotFoundError:raise ApiError(404,'original_unavailable','此資料根找不到對應原始PDF，請搬入原檔後重建索引') from None
        except ValueError as exc:
            if str(exc)=='INVALID_DOCUMENT_ID':raise ApiError(422,'invalid_document_id','文件ID格式錯誤') from None
            raise ApiError(409,'pdf_integrity_error','原檔位置或雜湊驗證失敗') from None
        mode='attachment' if download else 'inline'
        return Response(raw,media_type='application/pdf',headers={
            'Content-Disposition':mode+'; filename="'+document_id+'.pdf"',
            'ETag':'"'+document_id[4:]+'"','X-Content-Type-Options':'nosniff'})
    return r
