import json
from foi_storage.usage import import_usage, append_events, exclusions

def test_scan_is_not_inference_and_classifier_is_not_missed(tmp_path):
 a=tmp_path/'old';a.mkdir();(a/'audit.json').write_text(json.dumps([{'document_id':'115-1','pdf_sha256':'a'*64}]))
 b=tmp_path/'classifier';b.mkdir();(b/'sealed-predictions.json').write_text(json.dumps([{'document_id':'115-2','pdf_sha256':'b'*64,'prediction':{'codes':['R01']}}]))
 events=import_usage(tmp_path)
 assert exclusions(events,'never_inferred')[0]=={'115-2'}
 assert exclusions(events,'never_read')[0]=={'115-1','115-2'}
 assert not any(e['event_type']=='trained' for e in events)

def test_append_is_idempotent_and_preserves_prior_bytes(tmp_path):
 src=tmp_path/'old';src.mkdir();(src/'audit.json').write_text('[{"document_id":"115-1"}]')
 events=import_usage(src);target=tmp_path/'events.jsonl'
 append_events(target,events);before=target.read_bytes();append_events(target,events)
 assert before==target.read_bytes()

def test_metadata_pool_is_not_observed(tmp_path):
 (tmp_path/'freeze.json').write_text('{"pool":[{"document_id":"115-1"}]}')
 assert import_usage(tmp_path)==[]

def test_not_run_never_counts_as_inferred(tmp_path):
 (tmp_path/'sealed-predictions.json').write_text('[{"document_id":"115-1","error":"not_run","prediction":null}]')
 assert exclusions(import_usage(tmp_path),'never_inferred')[0]==set()

def test_interrupted_run_individual_response_is_observed(tmp_path):
 (tmp_path/'freeze.json').write_text('{"method":"historical_prompted_baseline_not_training"}')
 (tmp_path/'000.json').write_text('{"document_id":"115-1","model":{"digest":"x"},"prediction":{"codes":["R01"]}}')
 assert exclusions(import_usage(tmp_path),'never_inferred')[0]=={'115-1'}

def test_corrected_import_does_not_reactivate_superseded_inference(tmp_path):
 source=tmp_path/'sealed-predictions.json';source.write_text('[{"document_id":"115-1","error":"not_run","prediction":null}]')
 current=import_usage(tmp_path)[0]
 old={**current,'event_id':'old-import','event_type':'model_inferred'}
 target=tmp_path/'usage-events.jsonl';append_events(target,[old]);append_events(target,[current])
 assert exclusions(import_usage(tmp_path),'never_inferred')[0]==set()
