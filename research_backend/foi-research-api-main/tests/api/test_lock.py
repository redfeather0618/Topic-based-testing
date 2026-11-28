"""跨程序鎖須拒絕第二個寫入者，並在例外後釋放。"""
import subprocess
import sys
import pytest
from foi_crawl_lock import CrawlerLock, LockBusy


def test_cross_process_lock(tmp_path):
    script = "from pathlib import Path; from foi_crawl_lock import CrawlerLock; import sys\nwith CrawlerLock(Path(sys.argv[1])): pass"
    with CrawlerLock(tmp_path):
        result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], capture_output=True)
        assert result.returncode != 0
        with pytest.raises(LockBusy):
            with CrawlerLock(tmp_path):
                pass
    assert subprocess.run([sys.executable, "-c", script, str(tmp_path)], capture_output=True).returncode == 0


def test_lock_released_after_error(tmp_path):
    with pytest.raises(ValueError):
        with CrawlerLock(tmp_path):
            raise ValueError()
    with CrawlerLock(tmp_path):
        pass
