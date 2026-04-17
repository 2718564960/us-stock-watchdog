"""用户自定义股票池（阶段 0：单用户 + JSON 文件存储）。

阶段 0 目标：让单个用户可以在页面上自由添加/删除美股 symbol，
所有改动落地到本地 JSON 文件，下次启动还在。

阶段 1 升级路径：把 `_load` / `_save` 换成 SQLite 的 user_watchlists 表，
并让 `list_symbols` / `add_symbol` / `remove_symbol` 带 user_id 参数即可。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from threading import Lock

from .watchlist_config import WATCHLIST_BY_SYMBOL


_STORAGE_PATH = Path(os.getenv("USER_WATCHLIST_PATH", "data/user_watchlist.json"))
_LOCK = Lock()


def _ensure_storage() -> None:
    _STORAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not _STORAGE_PATH.exists():
        _STORAGE_PATH.write_text(json.dumps({"symbols": []}, ensure_ascii=False), encoding="utf-8")


def _load() -> list[str]:
    _ensure_storage()
    try:
        data = json.loads(_STORAGE_PATH.read_text(encoding="utf-8"))
        symbols = data.get("symbols", [])
        return [str(s).upper() for s in symbols if isinstance(s, str)]
    except (json.JSONDecodeError, OSError):
        return []


def _save(symbols: list[str]) -> None:
    _ensure_storage()
    payload = json.dumps({"symbols": symbols}, ensure_ascii=False, indent=2)
    _STORAGE_PATH.write_text(payload, encoding="utf-8")


def list_symbols() -> list[str]:
    with _LOCK:
        return list(_load())


def add_symbol(symbol: str) -> tuple[bool, str]:
    """返回 (是否新增成功, 原因描述)。"""
    symbol = symbol.upper().strip()
    if not symbol or not symbol.replace(".", "").replace("-", "").isalnum():
        return False, "symbol 格式不合法"
    if symbol in WATCHLIST_BY_SYMBOL:
        return False, f"{symbol} 已经在内置核心股票池里，无需重复添加"
    with _LOCK:
        current = _load()
        if symbol in current:
            return False, f"{symbol} 已经在你的自选股里"
        current.append(symbol)
        _save(current)
    return True, f"{symbol} 已加入自选股"


def remove_symbol(symbol: str) -> bool:
    symbol = symbol.upper().strip()
    with _LOCK:
        current = _load()
        if symbol not in current:
            return False
        current.remove(symbol)
        _save(current)
    return True
