"""共用來源根、缺失來源及明確路徑基準。"""
import json
from pathlib import Path
import pytest
from foi_storage import default_data_root, register_sources, source_files, resolve_source_path

def test_default_root_matches_cli_and_api(monkeypatch,tmp_path):
 from foi_api.config import Settings
 from foi_ods_crawler import parse_args
 monkeypatch.setenv('FOI_DATA_ROOT',str(tmp_path/'archive'))
 assert default_data_root()==(tmp_path/'archive').resolve()
 assert Settings.from_env.__func__  # 權杖仍由獨立設定提供。
 monkeypatch.setenv('FOI_API_TOKEN','test-token')
 assert Settings.from_env().data_root==default_data_root()
 assert parse_args([]).output_root.resolve()==default_data_root()

def test_registry_includes_multiple_roots_without_moving(tmp_path):
 root=tmp_path/'primary';other=tmp_path/'old';(root/'metadata').mkdir(parents=True);(other/'metadata').mkdir(parents=True)
 for path in (root,other):
  (path/'metadata'/'cases.json').write_text('{"query":{},"records":[]}',encoding='utf8')
 register_sources(root,[root,other],tmp_path)
 assert len(source_files(root))==2
 assert resolve_source_path('old/file.pdf',tmp_path)==tmp_path/'old/file.pdf'

def test_missing_registered_root_is_not_silently_empty(tmp_path):
 root=tmp_path/'primary';(root/'metadata').mkdir(parents=True)
 register_sources(root,[root],tmp_path)
 (root/'metadata').rmdir()
 with pytest.raises(ValueError):source_files(root)

def test_invalid_registry_fails_closed(tmp_path):
 (tmp_path/'registry').mkdir();(tmp_path/'registry/sources.json').write_text('{}')
 with pytest.raises(ValueError):source_files(tmp_path)

def test_each_collection_has_explicit_path_base(tmp_path):
 from foi_storage import path_base_for
 root=tmp_path/'primary';other=tmp_path/'old'
 for p in (root,other):(p/'metadata').mkdir(parents=True)
 register_sources(root,[{'root':root,'path_base':tmp_path},{'root':other,'path_base':tmp_path/'repo'}],tmp_path)
 assert path_base_for(other/'metadata/cases.json',root)==tmp_path/'repo'

def test_index_preserves_old_file_versions(tmp_path):
 import hashlib
 from scripts.catalog_sources import build_index
 root=tmp_path/'primary';(root/'metadata').mkdir(parents=True)
 old=root/'old.pdf';new=root/'new.pdf';old.write_bytes(b'old');new.write_bytes(b'new')
 h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
 record={'record_id':'1','local_files':{'pdf_path':str(new)},'pdf_download':{'sha256':h(new)},'file_versions':[{'path':str(old),'sha256':h(old)}]}
 (root/'metadata/cases.json').write_text(json.dumps({'records':[record],'query':{}}))
 register_sources(root,[root],tmp_path)
 result=build_index(root)
 assert result['unique_file_versions']==2
 assert h(old) in json.dumps(result)

def test_replacing_collection_keeps_previous_manifest_indexed(tmp_path):
 from foi_storage import snapshot_collection
 root=tmp_path/'root';(root/'metadata').mkdir(parents=True)
 source=root/'metadata/cases.json';source.write_text('{"query":{},"records":[]}')
 register_sources(root,[root],tmp_path)
 old=source.read_bytes();saved=snapshot_collection(source,root)
 source.write_text('{"query":{"new":true},"records":[]}')
 assert saved.read_bytes()==old
 assert saved in source_files(root)
