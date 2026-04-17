from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException

from ..services.briefing_engine import build_briefing_payload
from ..services.market_data import fetch_quotes
from ..services.user_watchlist import add_symbol, list_symbols, remove_symbol
from ..services.watchlist_config import WATCHLIST_BY_SYMBOL
from ..services.watchlist_service import (
    build_dashboard_payload,
    build_detail_payload,
    invalidate_dashboard_cache,
)


router = APIRouter(prefix="/api", tags=["watchlist"])


@router.get("/dashboard")
def dashboard() -> dict[str, object]:
    payload = build_dashboard_payload()
    payload["briefing"] = build_briefing_payload(payload)
    return payload


@router.get("/watchlist/{symbol}")
def watchlist_detail(symbol: str) -> dict[str, object]:
    try:
        return build_detail_payload(symbol.upper())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown symbol: {symbol}") from exc


@router.get("/briefing")
def briefing() -> dict[str, object]:
    return build_briefing_payload()


@router.get("/user-watchlist")
def get_user_watchlist() -> dict[str, object]:
    user_symbols = list_symbols()
    builtin = [
        {"symbol": symbol, "name": profile.name}
        for symbol, profile in WATCHLIST_BY_SYMBOL.items()
    ]
    return {"builtin": builtin, "user": user_symbols}


@router.post("/user-watchlist")
def add_user_symbol(body: dict = Body(...)) -> dict[str, object]:
    raw_symbol = str(body.get("symbol", "")).strip().upper()
    if not raw_symbol:
        raise HTTPException(status_code=400, detail="symbol 不能为空")

    # 先做一次行情可达性校验：拿不到价格就不让加，避免把废 symbol 加进股票池污染缓存。
    quotes = fetch_quotes([raw_symbol])
    quote = quotes.get(raw_symbol)
    if quote is None or quote.status != "ok" or quote.price is None:
        raise HTTPException(
            status_code=400,
            detail=f"无法从行情源拿到 {raw_symbol} 的价格，请确认美股 symbol 是否正确。",
        )

    ok, message = add_symbol(raw_symbol)
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    invalidate_dashboard_cache()
    return {"ok": True, "symbol": raw_symbol, "message": message}


@router.delete("/user-watchlist/{symbol}")
def delete_user_symbol(symbol: str) -> dict[str, object]:
    if not remove_symbol(symbol):
        raise HTTPException(status_code=404, detail=f"{symbol} 不在你的自选股里")
    invalidate_dashboard_cache()
    return {"ok": True, "symbol": symbol.upper()}
