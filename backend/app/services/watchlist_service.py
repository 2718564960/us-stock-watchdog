from __future__ import annotations

import copy
import os
from datetime import datetime, timedelta

from .earnings import get_earnings_batch
from .fundamentals import (
    get_growth_batch,
    get_quality_batch,
    get_revisions_batch,
    get_value_batch,
)
from .industry_rs import get_industry_rs_batch
from .market_data import fetch_quotes
from .momentum import get_market_regime, get_momentum_batch
from .signal_engine import assign_label, build_methodology, build_signal
from .user_watchlist import list_symbols as list_user_symbols
from .watchlist_config import BENCHMARKS, WATCHLIST, WATCHLIST_BY_SYMBOL, build_auto_profile


DEFAULT_REFRESH_HINT_SECONDS = max(20, int(os.getenv("DASHBOARD_REFRESH_SECONDS", "60")))
DASHBOARD_CACHE_SECONDS = max(15, int(os.getenv("DASHBOARD_CACHE_SECONDS", "55")))
MIN_SUCCESSFUL_BENCHMARK_QUOTES = max(1, min(len(BENCHMARKS), int(os.getenv("DASHBOARD_MIN_SUCCESSFUL_BENCHMARKS", "1"))))


def _build_effective_watchlist() -> list:
    """合并内置 WATCHLIST 和用户自定义 symbol，返回完整 profile 列表。

    顺序：内置在前（保留 Mag7+TSM 的研究笔记），用户新增在后（自动 profile）。
    """
    profiles = list(WATCHLIST)
    seen = {profile.symbol for profile in profiles}
    for symbol in list_user_symbols():
        if symbol in seen:
            continue
        profiles.append(build_auto_profile(symbol))
        seen.add(symbol)
    return profiles


def _min_successful_watchlist_quotes(total: int) -> int:
    configured = int(os.getenv("DASHBOARD_MIN_SUCCESSFUL_QUOTES", "6"))
    # 允许不超过当前总数，且至少 1 只；用户全删了也不卡住。
    return max(1, min(total, configured)) if total else 1


def _safe_average(values: list[float | None]) -> float | None:
    cleaned = [value for value in values if value is not None]
    if not cleaned:
        return None
    return sum(cleaned) / len(cleaned)


def _pct_text(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:+.2f}%"


_DASHBOARD_CACHE: dict[str, object] = {
    "expires_at": datetime.min,
    "payload": None,
    "last_good_payload": None,
    "cache_key": None,
}


def _current_cache_key() -> tuple:
    """按当前有效股票池构造缓存 key；股票池变化会自动让旧缓存失效。"""
    return tuple(profile.symbol for profile in _build_effective_watchlist())


def invalidate_dashboard_cache() -> None:
    _DASHBOARD_CACHE["expires_at"] = datetime.min
    _DASHBOARD_CACHE["cache_key"] = None


def _compute_dashboard_payload() -> dict[str, object]:
    effective_watchlist = _build_effective_watchlist()
    watchlist_symbols = [profile.symbol for profile in effective_watchlist]
    symbols = watchlist_symbols + [profile.symbol for profile in BENCHMARKS]
    quotes = fetch_quotes(symbols)
    revisions = get_revisions_batch(watchlist_symbols)
    momentums = get_momentum_batch(watchlist_symbols)
    qualities = get_quality_batch(watchlist_symbols)
    values = get_value_batch(watchlist_symbols)
    growths = get_growth_batch(watchlist_symbols)
    industries = get_industry_rs_batch(watchlist_symbols)
    earnings = get_earnings_batch(watchlist_symbols)
    market_regime = get_market_regime()

    benchmark_quotes = {profile.symbol: quotes[profile.symbol] for profile in BENCHMARKS}

    # Step 1: 先算所有股票的分数（还没 label）
    signals_by_symbol = {}
    profile_by_symbol = {}
    for profile in effective_watchlist:
        quote = quotes[profile.symbol]
        signal = build_signal(
            profile, quote, benchmark_quotes,
            revision=revisions.get(profile.symbol),
            momentum=momentums.get(profile.symbol),
            quality=qualities.get(profile.symbol),
            value=values.get(profile.symbol),
            growth=growths.get(profile.symbol),
            industry_rs=industries.get(profile.symbol),
        )
        signals_by_symbol[profile.symbol] = signal
        profile_by_symbol[profile.symbol] = profile

    # Step 2: 按分数排名，再由 assign_label 决定 label（方案 A 分位数）
    ranked = sorted(signals_by_symbol.values(), key=lambda s: s.score, reverse=True)
    total = len(ranked)
    regime_str = market_regime.get("regime", "neutral") if isinstance(market_regime, dict) else "neutral"
    for rank, signal in enumerate(ranked, start=1):
        mom = momentums.get(signal.symbol)
        return_5d = mom.return_5d if mom is not None else None
        assign_label(
            signal, rank=rank, total=total,
            return_5d_pct=return_5d,
            earnings=earnings.get(signal.symbol),
            regime=regime_str,
        )

    items: list[dict[str, object]] = []
    group_scores_accumulator: dict[str, list[int]] = {}
    for profile in effective_watchlist:
        signal = signals_by_symbol[profile.symbol]
        quote = quotes[profile.symbol]
        item = {
            "symbol": profile.symbol,
            "name": profile.name,
            "group": profile.group,
            "industry_role": profile.industry_role,
            "thesis": profile.thesis,
            "valuation_note": profile.valuation_note,
            "risk_note": profile.risk_note,
            "entry_note": profile.entry_note,
            "benchmarks": list(profile.benchmarks),
            "chain_links": list(profile.chain_links),
            "catalysts": list(profile.catalysts),
            "quote": quote.to_dict(),
            "signal": signal.to_dict(),
            "revisions": revisions.get(profile.symbol).to_dict() if revisions.get(profile.symbol) else None,
            "momentum": momentums.get(profile.symbol).to_dict() if momentums.get(profile.symbol) else None,
            "quality": qualities.get(profile.symbol).to_dict() if qualities.get(profile.symbol) else None,
            "value": values.get(profile.symbol).to_dict() if values.get(profile.symbol) else None,
            "growth": growths.get(profile.symbol).to_dict() if growths.get(profile.symbol) else None,
            "industry_rs": industries.get(profile.symbol).to_dict() if industries.get(profile.symbol) else None,
            "earnings": earnings.get(profile.symbol).to_dict() if earnings.get(profile.symbol) else None,
            "is_user_added": profile.is_user_added,
        }
        items.append(item)
        group_scores_accumulator.setdefault(profile.group, []).append(signal.score)

    items.sort(key=lambda item: item["signal"]["score"], reverse=True)

    counts = {
        label: sum(1 for item in items if item["signal"]["label"] == label)
        for label in ("强烈试买", "候选试买", "持有跟踪", "观望", "风险减仓观察")
    }

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "refresh_hint_seconds": DEFAULT_REFRESH_HINT_SECONDS,
        "market_regime": market_regime,
        "counts": counts,
        "benchmarks": [quote.to_dict() for quote in benchmark_quotes.values()],
        "items": items,
        "group_scores": {
            group: _safe_average(scores) for group, scores in group_scores_accumulator.items()
        },
        "methodology": build_methodology(),
        "data_health": {
            "watchlist_ok": sum(1 for item in items if item["quote"]["status"] == "ok"),
            "watchlist_total": len(items),
            "benchmark_ok": sum(1 for quote in benchmark_quotes.values() if quote.status == "ok"),
            "benchmark_total": len(benchmark_quotes),
            "revisions_ok": sum(
                1 for item in items if item["revisions"] and item["revisions"].get("status") == "ok"
            ),
            "revisions_total": len(items),
            "momentum_ok": sum(
                1 for item in items if item["momentum"] and item["momentum"].get("status") == "ok"
            ),
            "momentum_total": len(items),
            "quality_ok": sum(
                1 for item in items if item.get("quality") and item["quality"].get("status") == "ok"
            ),
            "value_ok": sum(
                1 for item in items if item.get("value") and item["value"].get("status") in ("ok", "partial")
            ),
            "growth_ok": sum(
                1 for item in items if item.get("growth") and item["growth"].get("status") == "ok"
            ),
            "fundamentals_total": len(items),
        },
        "is_stale": False,
        "status_message": f"实时抓取成功，默认每 {DEFAULT_REFRESH_HINT_SECONDS} 秒刷新一次。",
    }


def _payload_is_usable(payload: dict[str, object]) -> bool:
    data_health = payload["data_health"]
    total = data_health["watchlist_total"]
    return (
        data_health["watchlist_ok"] >= _min_successful_watchlist_quotes(total)
        and data_health["benchmark_ok"] >= MIN_SUCCESSFUL_BENCHMARK_QUOTES
    )


def build_dashboard_payload(force_refresh: bool = False) -> dict[str, object]:
    now = datetime.now()
    current_key = _current_cache_key()
    cached_payload = _DASHBOARD_CACHE["payload"]
    expires_at = _DASHBOARD_CACHE["expires_at"]
    cache_key = _DASHBOARD_CACHE.get("cache_key")
    if (
        not force_refresh
        and cached_payload is not None
        and now < expires_at
        and cache_key == current_key
    ):
        return copy.deepcopy(cached_payload)

    payload = _compute_dashboard_payload()
    if _payload_is_usable(payload):
        _DASHBOARD_CACHE["payload"] = payload
        _DASHBOARD_CACHE["last_good_payload"] = payload
        _DASHBOARD_CACHE["expires_at"] = now + timedelta(seconds=DASHBOARD_CACHE_SECONDS)
        _DASHBOARD_CACHE["cache_key"] = current_key
        return copy.deepcopy(payload)

    last_good_payload = _DASHBOARD_CACHE["last_good_payload"]
    if last_good_payload is not None:
        stale_payload = copy.deepcopy(last_good_payload)
        stale_payload["is_stale"] = True
        stale_payload["refresh_hint_seconds"] = DEFAULT_REFRESH_HINT_SECONDS
        stale_payload["status_message"] = (
            "本轮抓取不完整，暂时沿用上一次成功数据，避免页面整体变成 n/a。"
        )
        stale_payload["last_attempted_at"] = now.isoformat(timespec="seconds")
        _DASHBOARD_CACHE["payload"] = stale_payload
        _DASHBOARD_CACHE["expires_at"] = now + timedelta(seconds=DEFAULT_REFRESH_HINT_SECONDS)
        return copy.deepcopy(stale_payload)

    payload["status_message"] = (
        "当前数据抓取不完整，可能是行情源波动或限流；稍后会按较低频率重试。"
    )
    _DASHBOARD_CACHE["payload"] = payload
    _DASHBOARD_CACHE["expires_at"] = now + timedelta(seconds=max(15, DEFAULT_REFRESH_HINT_SECONDS // 2))
    return copy.deepcopy(payload)


def build_detail_payload(symbol: str) -> dict[str, object]:
    dashboard = build_dashboard_payload()
    item = next((stock for stock in dashboard["items"] if stock["symbol"] == symbol), None)
    if item is None:
        raise KeyError(symbol)

    linked = [
        stock
        for stock in dashboard["items"]
        if stock["symbol"] in item["chain_links"]
    ]

    quote = item["quote"]
    signal = item["signal"]
    benchmark_text = _pct_text(signal["benchmark_change_pct"])
    relative_text = _pct_text(signal["relative_strength_pct"])

    detail_sections = [
        {
            "title": "当前结论",
            "content": f"{item['name']} 当前标签为 {signal['label']}，分数 {signal['score']} / 100。{signal['action_hint']}",
        },
        {
            "title": "盘面解读",
            "content": (
                f"{item['name']} 当前 {quote['session_label']} 涨跌幅 {_pct_text(quote['change_pct'])}，"
                f"对比 {signal['benchmark_symbol']} 的基准涨跌 {benchmark_text}，"
                f"相对强弱 {relative_text}。"
            ),
        },
    ]
    if item["thesis"] or item["risk_note"]:
        parts: list[str] = []
        if item["thesis"]:
            parts.append(item["thesis"])
        if item["risk_note"]:
            parts.append(f"风险侧重点：{item['risk_note']}")
        detail_sections.append({"title": "研究视角", "content": " ".join(parts)})

    return {
        "generated_at": dashboard["generated_at"],
        "item": item,
        "linked_items": linked,
        "detail_sections": detail_sections,
    }
