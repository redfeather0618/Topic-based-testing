"""等待Case完成後接續細表；可續跑且只處理受影響配對。"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
import portalocker
from foi_cases.worker import save
from .gate import ready


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', required=True)
    parser.add_argument('--case-run', required=True)
    parser.add_argument('--prior-dir', required=True)
    parser.add_argument('--input', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--workbook', required=True)
    parser.add_argument('--runtime-json', required=True)
    parser.add_argument('--wait', action='store_true')
    parser.add_argument('--retry-failed', action='store_true', help='只重試暫時模型失敗，最多另存兩個重試版本')
    args = parser.parse_args()
    folder = Path(args.output_dir).resolve(); folder.mkdir(parents=True, exist_ok=True)
    with portalocker.Lock(str(folder / 'controller.lock'), timeout=0):
        case_run = Path(args.case_run)
        while not ready(case_run):
            save(folder / 'state.json', {'state': 'waiting_for_case_batch', 'case_run': str(case_run), 'model_calls': 0, 'updated_at': time.time()})
            if not args.wait:
                raise ValueError('CASE_BATCH_NOT_COMPLETE')
            time.sleep(30)
        if (folder / 'completed.json').exists() and not args.retry_failed:
            print('已完成，沒有重新執行模型。', flush=True)
            return
        # 原Case引擎及新銜接程式都必須仍是啟動時版本。
        manifest_path = folder / 'engine-manifest.json'
        current = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('foi_case_details').glob('*.py')}
        current.update(json.loads((case_run / 'engine-manifest.json').read_text(encoding='utf8')))
        if manifest_path.exists():
            if json.loads(manifest_path.read_text(encoding='utf8')) != current:
                raise ValueError('CASE_DETAIL_ENGINE_CHANGED')
        else:
            save(manifest_path, current)
        for path, digest in current.items():
            if hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest:
                raise ValueError('CASE_DETAIL_ENGINE_CHANGED')
        from .runner import run
        from .export import dataset
        from .integrity import check_protected
        check_protected(case_run)
        try:
            outcomes, records = run(args.data_root, case_run, args.prior_dir, folder, retry_failed=args.retry_failed)
            check_protected(case_run)
            original = json.loads(Path(args.input).read_text(encoding='utf8'))
            data = dataset(original, outcomes, records, json.loads((folder / 'audit.json').read_text(encoding='utf8'))['documents'])
            save(folder / 'full-data.json', data)
            with (folder / 'export.log').open('a', encoding='utf8') as log:
                subprocess.run([sys.executable, '-X', 'utf8', '-B', 'scripts/export_annotation_workbook.py',
                    '--input', str(folder / 'full-data.json'), '--data-root', args.data_root,
                    '--output', args.workbook, '--work-dir', str(folder / 'workbook'),
                    '--runtime-json', args.runtime_json], stdout=log, stderr=subprocess.STDOUT, check=True)
            check_protected(case_run)
            save(folder / 'completed.json', {'state': 'completed_with_review_required',
                'audit': json.loads((folder / 'audit.json').read_text(encoding='utf8')),
                'export': json.loads((folder / 'workbook/export-report.json').read_text(encoding='utf8')),
                'original_sources_unchanged': True, 'human_approvals': 0, 'formal_mapping_changes': 0,
                'completed_at': time.time()})
            save(folder / 'state.json', {'state': 'completed_with_review_required', 'updated_at': time.time()})
        except Exception as exc:
            save(folder / 'state.json', {'state': 'blocked', 'reason': str(exc), 'updated_at': time.time()})
            raise


if __name__ == '__main__':
    main()
