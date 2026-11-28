"""不可變版本儲存；讀取不建立檔案，匯入使用獨立的寫入鎖。"""
import hashlib
import json
import re
from pathlib import Path
from .models import ApiError

VERSION = re.compile(r"^[a-f0-9]{64}$")

class AnnotationStore:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    def load(self, version: str | None = None) -> dict:
        explicit = version is not None
        try:
            if version is None:
                version = json.loads((self.root/"current.json").read_text(encoding="utf-8"))["dataset_version"]
            if not isinstance(version, str) or not VERSION.fullmatch(version):
                raise ValueError("不合法版本")
            folder = self.root/"versions"/version
            if explicit and not folder.exists():
                raise ApiError(404, "annotation_version_not_found", "找不到指定標註資料版本")
            raw = (folder/"dataset.json").read_bytes()
            expected = (folder/"dataset.sha256").read_text(encoding="ascii").strip()
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError("衍生資料雜湊不符")
            data = json.loads(raw)
            if data["schema_version"] != 1 or data["manifest"]["dataset_version"] != version:
                raise ValueError("不支援的版本格式")
            if not isinstance(data["cases"], list):
                raise ValueError("案件資料格式不符")
            return data
        except ApiError:
            raise
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ApiError(503, "annotation_dataset_unavailable",
                           "標註資料尚未匯入或無法讀取，請聯絡維護者") from None
