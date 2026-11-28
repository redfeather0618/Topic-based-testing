"""Case完成後選擇性接細表；結果另存，不寫原細表庫。"""
import copy
import hashlib
import io
import json
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path
from pypdf import PdfReader
from foi_cases.worker import load_current, save, encoded
from foi_details.contract import FIELDS, NEW_CODES, RULE_VERSION
from foi_details.harness import replay_candidate
from foi_details.pipeline import build, snippets, validate_proposal
from foi_details.procedures import chunks_for
from foi_details.registry import pdf_bytes
from foi_details.source import load_source
from . import VERSION
from .gate import ready
from .planner import action
from .review import audit
from .scope import scoped_sections, check_anchors


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def sealed(path):
    raw = path.read_bytes()
    if path.with_suffix('.sha256').read_text(encoding='ascii').strip() != digest(raw):
        raise ValueError('PRIOR_DETAIL_HASH_MISMATCH')
    return json.loads(raw), digest(raw)


def prior_check(code, item, sections, pages):
    """重建原回答，不以保存fields冒充模型輸出；舊待確認可原樣保留。"""
    try:
        proposal = replay_candidate(code, item.get('attempts', []))
        chunks = chunks_for(sections) if code in NEW_CODES else snippets(sections, include_header=code == 'R03')
        fields, evidence, flags = validate_proposal(code, proposal, chunks)
        errors = check_anchors(item.get('evidence', []), pages)
        if fields != item['fields'] or evidence != item['evidence']:
            errors.append('DETAIL_REPLAY_MISMATCH')
        old = set(item.get('qc_flags', [])) - {'CASE_SCOPE_UNCONFIRMED', 'MAIN_CLASSIFICATION_REVIEW_REQUIRED'}
        if set(flags) - old:
            errors.append('DETAIL_NEW_VALIDATION_FAILURE')
        return not errors, errors
    except (ValueError, KeyError, TypeError):
        return False, ['DETAIL_RAW_REPLAY_UNAVAILABLE']


def shared_code_scope(case, siblings, code):
    own = [e for e in case.get('evidence', []) if e.get('field') == code]
    other = [e for c in siblings if c is not case for e in c.get('evidence', []) if e.get('field') in FIELDS]
    return any(a['page'] == b['page'] and max(a['start'], b['start']) < min(a['end'], b['end']) for a in own for b in other)


def transient_failure(record):
    flags=(record.get('item') or {}).get('qc_flags',[])
    return record.get('unobserved_model_calls')=='unknown' or any(f=='MODEL_UNAVAILABLE_OR_INVALID' or f.startswith(('TASK_RESPONSE_INVALID:','TASK_BUDGET_EXHAUSTED:','TASK_SCHEMA_')) for f in flags)


def process_pair(classification, sections, case, code, prior, *, prior_valid,
                 case_ready, human_case_source, source, provider, repair_item=None):
    """模型只取得本Case來源與規則，沒有人工答案。"""
    numbers = classification.get('analysis_case_numbers') or classification['case_numbers']
    decision = action(case, code, prior, prior_valid=prior_valid, case_ready=case_ready,
                      document_number=numbers[0] if len(numbers) == 1 else '',
                      human_case_source=human_case_source)
    if repair_item and repair_item.get('result_source')=='automatic_draft' and decision=='reuse_automatic':decision='rerun_task_retry'
    result = {'action': decision, 'case_id': case.get('case_id'), 'r_code': code,
              'scope': copy.deepcopy(case), 'new_model_calls': 0,
              'formal_case_mapping': False, 'human_review_status': 'not_performed'}
    if decision.startswith('hold') or decision in ('preserve_human', 'reuse_automatic'):
        result['item'] = copy.deepcopy(prior)
        return result
    selected = scoped_sections(sections, case, code)
    if not any(s.get('spans') for s in selected.get('sections', [])):
        return {**result, 'action': 'hold_scope_context', 'item': copy.deepcopy(prior)}
    request = {**classification, 'r_codes': [code], 'uncertain_codes': [], 'status': 'classified'}
    calls = []
    invocations = []
    if hasattr(provider,'begin_pair'):provider.begin_pair()

    def scoped_provider(r_code, chunks, rules):
        # metadata與原始text分開，所有引用仍只能指向原PDF座標。
        context = {'case_id': case['case_id'], 'case_content': case['case_content'],
                   'case_result': case['case_result'], 'condition': case.get('condition')}
        payload = copy.deepcopy(chunks)
        if payload:
            payload[0]['case_scope_context'] = context
        invocation = {'started_at': time.time(), 'completed': False}
        invocations.append(invocation)
        try:
            if repair_item and hasattr(provider,'begin_pair'):
                raw_candidate=replay_candidate(r_code,repair_item.get('attempts',[]))
                candidate=provider(r_code,payload,rules,repair_candidate=raw_candidate)
            else:candidate = provider(r_code, payload, rules)
            calls.extend(getattr(candidate, 'attempts', []))
            invocation['completed'] = True
            return candidate
        except Exception as exc:
            invocation['error_type'] = type(exc).__name__
            raise

    outcome = build(request, selected, replace(source, cases=[]), scoped_provider)
    item = outcome['items'][0]
    # 原細表item仍是未正式映射的草稿；Case ID在外層另記，不能冒充人工參考。
    result.update(item=item, new_model_calls=sum(a.get('request_sent',True) for a in calls if a.get('status') not in ('task_baseline','task_final')), scoped_sections=selected,
                  provider_invocations=invocations,
                  unobserved_model_calls='unknown' if any(not v['completed'] for v in invocations) else 0)
    return result


def run(root, case_run, prior_dir, out, *, provider=None, retry_failed=False):
    root, case_run, prior_dir, out = map(Path, (root, case_run, prior_dir, out))
    if not ready(case_run):
        raise ValueError('CASE_BATCH_NOT_COMPLETE')
    source = load_source()
    if source is None:
        raise ValueError('RULE_SOURCE_UNAVAILABLE')
    if provider is None:
        from foi_details.task_provider import TaskOllamaProvider
        provider = TaskOllamaProvider()
    paths = sorted((root / 'api/rcode/rcode-full-reasons-10').glob('doc-*.json'))
    outcomes = {}; collisions = Counter()
    for path in paths:
        classification = json.loads(path.read_text(encoding='utf8'))
        value = load_current(root, classification)
        outcomes[classification['document_id']] = value
        collisions.update(set(c['case_id'] for c in (value or {}).get('cases', []) if c.get('case_id')))
    counts = Counter(); records = []; audits = []
    out.mkdir(parents=True, exist_ok=True)
    for path in paths:
        raw = path.read_bytes(); classification = json.loads(raw); doc = classification['document_id']
        sections_path = root / 'api/sections/sections-v2' / (doc + '.json')
        section_raw = sections_path.read_bytes(); sections = json.loads(section_raw)
        case_out = outcomes[doc]
        try:
            pdf = pdf_bytes(root, doc)
            pages = {n+1: p.extract_text() or '' for n, p in enumerate(PdfReader(io.BytesIO(pdf)).pages)}
            section_anchors = [{'page': s['page'], 'start': s['start'], 'end': s['end'], 'quote': s['text']}
                               for sec in sections['sections'] for s in sec['spans']]
            errors = check_anchors(section_anchors, pages) + audit(case_out, classification, sections, pages, source)
        except (ValueError, OSError, KeyError) as exc:
            pages = {}; errors = ['CASE_SOURCE_AUDIT_FAILED:' + type(exc).__name__]
        audits.append({'document_id': doc, 'errors': errors, 'status': (case_out or {}).get('status')})
        scopes = (case_out or {}).get('cases', [])
        # 沒有可確認Case的文件只保留原細表參考，不為了串接補出C1。
        if not scopes:
            scopes = [{'case_id': None, 'case_count': None, 'draft_scope_id': 'unresolved', 'case_content': None,
                       'r_code_results': {c: 'YES' for c in classification.get('r_codes', [])}}]
        for case in scopes:
            codes = [c for c, v in case['r_code_results'].items() if v == 'YES' and c in FIELDS]
            for code in codes:
                prior_path = prior_dir / (doc + '-' + code + '.json')
                prior_record, prior_sha = sealed(prior_path) if prior_path.exists() else (None, None)
                if prior_record and (prior_record['document_id'] != doc or prior_record['r_code'] != code
                        or prior_record['classification_sha256'] != digest(raw)
                        or prior_record['sections_sha256'] != digest(section_raw)
                        or prior_record['rule_source_fingerprint'] != source.fingerprint):
                    raise ValueError('PRIOR_DETAIL_SOURCE_MISMATCH')
                items = (prior_record or {}).get('items', [])
                human = [i for i in items if i.get('result_source') == 'human_existing']
                prior = next((i for i in human if i.get('case_id') == case.get('case_id')), None)
                if prior is None:
                    prior = (human or items or [None])[0]
                valid, prior_errors = prior_check(code, prior, sections, pages) if prior and not human else (False, [])
                from foi_cases.policy import POLICY_VERSION
                # 文件政策已固定範圍；同案不同PDF仍以文件SHA分開，不用案號碰撞阻擋各碼草稿。
                policy_scope=(case_out or {}).get('case_policy')==POLICY_VERSION
                case_ok = not errors and (policy_scope or collisions.get(case.get('case_id'), 0) == 1)
                shared = len(scopes) > 1 and shared_code_scope(case, scopes, code)
                baseline = {'version': VERSION, 'document_id': doc, 'classification_sha256': digest(raw),
                            'section_sha256': digest(section_raw), 'case_output_sha256': digest(encoded(case_out)),
                            'scope': case, 'r_code': code, 'prior_sha256': prior_sha,
                            'rule_source': source.fingerprint, 'procedure_rule_version': RULE_VERSION,
                            'model': getattr(provider, 'model', 'injected-test-provider'),
                            'task_workflow':getattr(provider,'workflow_version',None)}
                key = 'cd-' + digest(encoded(baseline)); target = out / 'results' / (key + '.json')
                previous = []
                for number in range(3):
                    candidate_path = out / 'results' / (key + (f'-r{number}' if number else '') + '.json')
                    if not candidate_path.exists():
                        if any((out / 'results' / (key + f'-r{n}.json')).exists() for n in range(number+1, 3)):
                            raise ValueError('CASE_DETAIL_VERSION_GAP')
                        break
                    if not candidate_path.with_suffix('.sha256').exists():
                        # 封存中斷不能補簽雜湊冒充成功；原檔留在原處，僅阻擋本配對。
                        previous.append({'path': str(candidate_path), 'sha256': digest(candidate_path.read_bytes()),
                                         'new_model_calls': 0, 'unobserved_model_calls': 'unknown', 'orphan': True})
                        record = {'action': 'hold_unsealed_output', 'baseline': baseline, 'detail_id': candidate_path.stem,
                                  'scope': copy.deepcopy(case), 'case_id': case.get('case_id'), 'r_code': code,
                                  'item': None, 'new_model_calls': 0, 'unobserved_model_calls': 'unknown',
                                  'case_audit_errors': errors, 'previous_versions': copy.deepcopy(previous),
                                  'formal_case_mapping': False, 'human_review_status': 'not_performed'}
                        continue
                    cached, cached_sha = sealed(candidate_path)
                    if cached['baseline'] != baseline:
                        raise ValueError('CASE_DETAIL_BASELINE_MISMATCH')
                    previous.append({'path': str(candidate_path), 'sha256': cached_sha,
                                     'new_model_calls': cached['new_model_calls']})
                    record = cached; target = candidate_path
                transient = bool(previous) and transient_failure(record)
                execute = not previous or (retry_failed and transient and len(previous) < 3)
                if execute:
                    if previous:
                        target = out / 'results' / (key + f'-r{len(previous)}.json')
                    manifest = out / 'engine-manifest.json'
                    if manifest.exists():
                        for name, expected in json.loads(manifest.read_text(encoding='utf8')).items():
                            if digest(Path(name).read_bytes()) != expected:
                                raise ValueError('CASE_DETAIL_ENGINE_CHANGED')
                    record = process_pair(classification, sections, case, code, prior,
                        prior_valid=valid, case_ready=case_ok and not shared,
                        human_case_source=(case_out or {}).get('status') == 'human_reference',
                        source=source, provider=provider,
                        **({'repair_item':record.get('item')} if previous and hasattr(provider,'begin_pair') else {}))
                    if shared:
                        record['action'] = 'hold_shared_scope'
                    record.update(baseline=baseline, detail_id=target.stem, prior_errors=prior_errors,
                                  previous_versions=previous,
                                  case_audit_errors=errors, finished_at=time.time())
                    if path.read_bytes() != raw or sections_path.read_bytes() != section_raw or load_current(root, classification) != case_out:
                        raise ValueError('CASE_DETAIL_SOURCE_CHANGED_DURING_RUN')
                    if record['action'].startswith('rerun') and (digest(pdf_bytes(root, doc)) != doc[4:] or load_source().fingerprint != source.fingerprint):
                        raise ValueError('CASE_DETAIL_SOURCE_CHANGED_DURING_RUN')
                    if target.exists():
                        raise ValueError('CASE_DETAIL_VERSION_ALREADY_EXISTS')
                    save(target, record)
                    target.with_suffix('.sha256').write_text(digest(target.read_bytes()), encoding='ascii')
                records.append(record); counts[record['action']] += 1
                save(out / 'progress.json', {'state': 'running', 'pairs': len(records), 'actions': dict(counts), 'updated_at': time.time()})
    save(out / 'audit.json', {'documents': audits, 'pairs': len(records), 'actions': dict(counts),
         'new_model_calls_in_saved_results': sum(r['new_model_calls'] for r in records),
         'archived_failed_model_calls': sum(v['new_model_calls'] for r in records for v in r.get('previous_versions', [])),
         'unobserved_model_calls': 'unknown' if any(r.get('unobserved_model_calls') == 'unknown' or any(v.get('unobserved_model_calls') == 'unknown' for v in r.get('previous_versions', [])) for r in records) else 0,
         'formal_case_mapping_changes': 0, 'human_approvals': 0})
    return outcomes, records
