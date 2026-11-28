"""Case批次完成與來源保護檢查是必要閘門，不靠時間推定完成。"""
import json
from pathlib import Path


def ready(directory):
    directory = Path(directory)
    try:
        report = json.loads((directory / 'completed.json').read_text(encoding='utf8'))
        progress = json.loads((directory / 'full-progress.json').read_text(encoding='utf8'))
        return (report.get('state') in ('completed', 'completed_with_review_required')
                and progress.get('remaining') == 0
                and report.get('progress') == progress
                and report.get('original_classification_unchanged') is True
                and report.get('human_source_unchanged') is True
                and report.get('formal_detail_database_unchanged') is True
                and report.get('formal_case_mapping_changes') == 0)
    except (OSError, ValueError, TypeError):
        return False
