"""桌面启动器：双击即用。

行为：
1. 找一个可用端口（默认 8000，被占用则自动 +1）
2. 在后台线程启动 FastAPI
3. 用默认浏览器打开看板页面
4. 控制台窗口保持打开，关闭窗口即退出服务
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path


def _resource_root() -> Path:
    """PyInstaller 打包后资源解压目录；源码模式下就是项目根。"""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def _writable_data_dir() -> Path:
    """用户自选股等可写数据放到 exe 同级 data/，源码模式下也一样。"""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    data_dir = base / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def _find_free_port(preferred: int = 8000, max_try: int = 20) -> int:
    for offset in range(max_try):
        port = preferred + offset
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("没找到可用端口")


def main() -> None:
    data_dir = _writable_data_dir()
    os.environ.setdefault("USER_WATCHLIST_PATH", str(data_dir / "user_watchlist.json"))

    root = _resource_root()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    port = _find_free_port(8000)
    url = f"http://127.0.0.1:{port}"

    print("=" * 60)
    print(" 美股观察看板 · US Stock Watchdog")
    print("=" * 60)
    print(f" 本地地址: {url}")
    print(f" 自选股文件: {data_dir / 'user_watchlist.json'}")
    print(" 关闭本窗口即可停止服务")
    print("=" * 60)

    def _open_browser_later() -> None:
        time.sleep(2.0)
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=_open_browser_later, daemon=True).start()

    import uvicorn
    from backend.app.main import app

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as exc:  # noqa: BLE001
        print(f"\n启动失败: {exc}")
        input("\n按回车键退出...")
