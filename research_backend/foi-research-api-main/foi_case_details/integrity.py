"""只讀確認分類、人工快照與正式細表資料庫仍與Case啟動前一致。"""
import hashlib
import json
import sqlite3
from pathlib import Path
from foi_details.source import source_path


def check_protected(case_run):
    protected = json.loads((Path(case_run) / 'protected-sources.json').read_text(encoding='utf8'))
    for path, digest in protected['classification'].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest:
            raise ValueError('ORIGINAL_CLASSIFICATION_CHANGED')
    if hashlib.sha256(source_path().read_bytes()).hexdigest() != protected['human_snapshot']:
        raise ValueError('HUMAN_SOURCE_CHANGED')
    # 從已核對的分類檔位置推回資料根，避免硬編碼另一台電腦的絕對路徑。
    path = Path(next(iter(protected['classification']))).parents[3] / 'api/details/jobs.sqlite3'
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        tables = {name: [list(r) for r in db.execute('SELECT * FROM "' + name.replace('"', '""') + '"')]
                  for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if tables != protected['detail_rows']:
        raise ValueError('FORMAL_DETAIL_DATABASE_CHANGED')
