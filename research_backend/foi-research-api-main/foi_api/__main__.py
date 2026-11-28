"""以單一工作程序啟動服務，預設只供本機連線。"""
import argparse
import uvicorn
from .app import create_app
from .config import Settings


def main():
    parser = argparse.ArgumentParser(description="啟動金融消費評議爬蟲API")
    parser.add_argument("--host", default="127.0.0.1", help="監聽位址，預設僅本機")
    parser.add_argument("--port", type=int, default=8000, help="監聽連接埠")
    args = parser.parse_args()
    try:
        settings = Settings.from_env()
    except ValueError as exc:
        parser.error(str(exc))
    uvicorn.run(create_app(settings), host=args.host, port=args.port, workers=1, access_log=False)


if __name__ == "__main__":
    main()
