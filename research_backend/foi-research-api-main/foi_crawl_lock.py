"""同一資料根目錄的跨程序互斥；不以鎖檔存在與否判斷占用。"""
from pathlib import Path
import portalocker


class LockBusy(RuntimeError):
    pass


class CrawlerLock:
    def __init__(self, data_root: Path, name: str = "crawl.lock"):
        self.path = data_root.resolve() / "locks" / name
        self.lock = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = portalocker.Lock(str(self.path), mode="a+b", timeout=0,
                                    flags=portalocker.LOCK_EX | portalocker.LOCK_NB)
        try:
            self.lock.acquire()
        except portalocker.exceptions.LockException:
            raise LockBusy("資料目錄已被其他程序占用") from None
        return self

    def __exit__(self, *args):
        if self.lock:
            self.lock.release()
