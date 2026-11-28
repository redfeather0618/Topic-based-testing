"""不呼叫模型的Case回放與PDF座標核對。"""
import json
from foi_cases.core import source_chunks, validate, human_reference
from foi_cases.requests import assemble, request_options
from .scope import check_anchors


def recorded_proposal(attempt, chunks):
    """Q編號只在單次模型輸入內有效；以封存選項回放並再次檢查原文。"""
    raw = json.loads(attempt['raw_content'])
    if not any('request_selection' in c for c in raw.get('cases', [])):
        return raw
    payloads = []
    for message in attempt.get('request', {}).get('messages', []):
        if message.get('role') != 'user':
            continue
        try:
            payload = json.loads(message['content'])
        except (ValueError, TypeError):
            continue
        if isinstance(payload, dict) and 'request_options' in payload:
            payloads.append(payload)
    if len(payloads) != 1:
        raise ValueError('RECORDED_REQUEST_OPTIONS_UNAVAILABLE')
    options = payloads[0]['request_options']; mapping = {c['snippet_id']: c for c in chunks}
    if len({o['option_id'] for o in options}) != len(options):
        raise ValueError('RECORDED_OPTION_ID_DUPLICATE')
    from foi_cases.core import compact
    for option in options:
        chunk = mapping.get(option['snippet_id'])
        if not chunk or not option['text'] or compact(option['text']) not in compact(chunk['text']):
            raise ValueError('RECORDED_OPTION_NOT_IN_SOURCE')
    return assemble(raw, options)


def audit(outcome, classification, sections, pages, source):
    errors = []
    if not outcome:
        return ['CASE_OUTPUT_UNAVAILABLE']
    from foi_cases.policy import POLICY_VERSION,validate_document_case
    if outcome.get('case_policy')==POLICY_VERSION:
        errors=validate_document_case(outcome,classification,sections)
        # 政策證據仍須與PDF一致；單元測試可單獨測政策，不提供PDF頁面。
        if pages:
            for case in outcome.get('cases',[]):errors.extend(check_anchors(case.get('evidence',[]),pages))
        return list(dict.fromkeys(errors))
    if outcome['status'] not in ('validated_draft', 'human_reference'):
        return ['CASE_REVIEW_PENDING', *outcome.get('validation_errors', [])]
    numbers = classification.get('analysis_case_numbers') or classification['case_numbers']
    if outcome['status'] == 'human_reference':
        reference = human_reference(source.cases, numbers)
        if reference is None or reference['cases'] != outcome['cases']:
            errors.append('HUMAN_CASE_REFERENCE_CHANGED')
        # 原樣承接不等於人工主表已綁定這個PDF版本。
        return errors
    if outcome.get('semantic_judge', {}).get('supported') is not True:
        errors.append('CASE_JUDGE_NOT_SUPPORTED')
    chunks = source_chunks(sections)
    attempts = [a for a in outcome.get('attempts', []) if a.get('raw_content')]
    if not attempts:
        return [*errors, 'CASE_RAW_RESPONSE_UNAVAILABLE']
    try:
        proposal = recorded_proposal(attempts[-1], chunks)
        current = validate(proposal, chunks, numbers, classification['r_codes'], classification.get('uncertain_codes', []))
        if current['validation_errors'] or current['cases'] != outcome['cases']:
            errors.append('CASE_REPLAY_MISMATCH')
    except (ValueError, KeyError, TypeError):
        errors.append('CASE_REPLAY_INVALID')
    for case in outcome.get('cases', []):
        errors.extend(check_anchors(case.get('evidence', []), pages))
        yes = sorted(c for c, v in case['r_code_results'].items() if v == 'YES')
        if yes != sorted(case.get('final_r_codes', [])):
            errors.append('CASE_CODE_AGGREGATE_MISMATCH')
        if not case.get('case_id') or case.get('case_count') != len(outcome['cases']):
            errors.append('CASE_ID_OR_COUNT_UNCONFIRMED')
    return list(dict.fromkeys(errors))
