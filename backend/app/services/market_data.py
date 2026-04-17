from __future__ import annotations

import os
from dataclasses import asdict, dataclass

import requests

from .watchlist_config import ALL_SYMBOLS_BY_SYMBOL


CNBC_QUOTE_URL = "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol"
CNBC_TIMEOUT_SECONDS = max(3, int(os.getenv("CNBC_TIMEOUT_SECONDS", "8")))
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/123.0 Safari/537.36"
    )
}
SESSION_LABELS = {
    "REG_MKT": "常规",
    "PRE_MKT": "盘前",
    "POST_MKT": "盘后",
}
_SESSION = requests.Session()
_SESSION.headers.update(DEFAULT_HEADERS)


@dataclass
class QuoteSnapshot:
    symbol: str
    name: str
    source_symbol: str
    session_label: str
    price: float | None
    change: float | None
    change_pct: float | None
    previous_close: float | None
    currency: str
    last_update: str | None
    status: str
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _to_float(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text in {"N/A", "N/D", "--", "-"}:
        return None
    cleaned = text.replace(",", "").replace("%", "")
    if cleaned.startswith("+"):
        cleaned = cleaned[1:]
    try:
        return float(cleaned)
    except ValueError:
        return None


def _normalize_session_label(raw_status: object) -> str:
    status = str(raw_status or "").strip().upper()
    return SESSION_LABELS.get(status, "常规" if status else "未知")


def _build_snapshot(symbol: str, item: dict[str, object], name_hint: str | None = None) -> QuoteSnapshot:
    profile = ALL_SYMBOLS_BY_SYMBOL.get(symbol)
    display_name = (profile.name if profile else None) or name_hint or symbol
    price = _to_float(item.get("last"))
    change = _to_float(item.get("change"))
    change_pct = _to_float(item.get("change_pct"))
    previous_close = _to_float(item.get("previous_day_closing"))
    session_label = _normalize_session_label(item.get("curmktstatus"))
    last_update = str(item.get("last_timedate") or item.get("last_time") or "").strip() or None
    currency = str(item.get("currencyCode") or "USD").strip() or "USD"

    if previous_close is None and price is not None and change is not None:
        previous_close = price - change
    if change is None and price is not None and previous_close is not None:
        change = price - previous_close
    if change_pct is None and price is not None and previous_close not in (None, 0):
        change_pct = ((price - previous_close) / previous_close) * 100

    return QuoteSnapshot(
        symbol=symbol,
        name=display_name,
        source_symbol=symbol,
        session_label=session_label,
        price=price,
        change=change,
        change_pct=change_pct,
        previous_close=previous_close,
        currency=currency,
        last_update=last_update,
        status="ok" if price is not None else "missing",
    )


def _error_snapshot(symbol: str, error: Exception) -> QuoteSnapshot:
    profile = ALL_SYMBOLS_BY_SYMBOL.get(symbol)
    return QuoteSnapshot(
        symbol=symbol,
        name=profile.name if profile else symbol,
        source_symbol=profile.source_symbol if profile else symbol,
        session_label="不可用",
        price=None,
        change=None,
        change_pct=None,
        previous_close=None,
        currency="USD",
        last_update=None,
        status="error",
        error=str(error),
    )


def fetch_quotes(symbols: list[str]) -> dict[str, QuoteSnapshot]:
    result: dict[str, QuoteSnapshot] = {}
    if not symbols:
        return result

    response = _SESSION.get(
        CNBC_QUOTE_URL,
        params={
            "symbols": "|".join(symbols),
            "requestMethod": "quick",
        },
        timeout=CNBC_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    payload = response.json()
    data = payload.get("FormattedQuoteResult", {}).get("FormattedQuote", [])

    requested_set = {s.upper() for s in symbols}
    for item in data:
        symbol = str(item.get("symbol") or "").strip().upper()
        if not symbol or symbol not in requested_set:
            continue
        name_hint = str(item.get("name") or item.get("companyName") or "").strip() or None
        result[symbol] = _build_snapshot(symbol, item, name_hint=name_hint)

    for symbol in symbols:
        if symbol not in result:
            result[symbol] = _error_snapshot(symbol, ValueError(f"CNBC quote missing for {symbol}"))
    return result
