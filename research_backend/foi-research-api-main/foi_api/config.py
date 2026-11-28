"""由環境設定取得部署參數；不提供預設權杖。"""
from dataclasses import dataclass, field
import os
from pathlib import Path
from urllib.parse import urlparse
from foi_storage import default_data_root

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def annotation_root():
    """獨立標註資料目錄，管理CLI不需要API權杖。"""
    root = Path(os.environ.get("FOI_ANNOTATION_ROOT", str(PROJECT_ROOT / "data" / "annotation_api"))).expanduser()
    return (PROJECT_ROOT / root).resolve()


@dataclass(frozen=True)
class Settings:
    token: str
    data_root: Path = field(default_factory=default_data_root)
    annotation_root: Path = PROJECT_ROOT / "data" / "annotation_api"
    allowed_origins: list[str] = field(default_factory=lambda: ["http://localhost:3000", "http://localhost:5173"])

    def __post_init__(self):
        if not self.token or not self.token.strip() or any(c.isspace() for c in self.token):
            raise ValueError("請設定不含空白的FOI_API_TOKEN")
        root = Path(self.data_root).expanduser()
        object.__setattr__(self, "data_root", (PROJECT_ROOT / root).resolve())
        object.__setattr__(self, "annotation_root", (PROJECT_ROOT / Path(self.annotation_root).expanduser()).resolve())
        for origin in self.allowed_origins:
            parsed = urlparse(origin)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.path or parsed.query or parsed.fragment or parsed.username:
                raise ValueError("前端來源須為完整http/https來源，不可使用萬用字元或路徑")

    @classmethod
    def from_env(cls):
        origins = os.environ.get("FOI_ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:5173")
        return cls(annotation_root=annotation_root(), token=os.environ.get("FOI_API_TOKEN", ""),
                   data_root=default_data_root(),
                   allowed_origins=[x.strip() for x in origins.split(",") if x.strip()])
