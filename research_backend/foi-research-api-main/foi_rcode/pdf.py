"""唯讀解析原始 PDF；完整 bytes 雜湊為文件識別。"""
import hashlib
import io
from pypdf import PdfReader
from .core import classify

def classify_pdf(raw):
    if len(raw)>20_000_000:raise ValueError('PDF 超過 20MB')
    reader=PdfReader(io.BytesIO(raw),strict=True)
    if not 0<len(reader.pages)<=100:raise ValueError('PDF 頁數超過限制或為空')
    pages=[p.extract_text() or '' for p in reader.pages]
    if sum(map(len,pages))>100_000:raise ValueError('PDF 文字超過限制')
    digest=hashlib.sha256(raw).hexdigest()
    return {**classify(pages),'document_id':'doc-'+digest,'pdf_sha256':digest,'page_count':len(pages)}
