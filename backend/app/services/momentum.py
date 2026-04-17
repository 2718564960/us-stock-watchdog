"""中期动量因子。

学术上 Fama-French Momentum 定义为"过去 12 个月收益（剔除最近 1 个月）"，
实战里大家常用 1M / 3M / 6M 的组合。我们做中短期（1~3 月持仓视角），
所以 3M 权重最高，1M/6M 辅助，且每个窗口都用"相对 QQQ 的超额收益"——
这是 Momentum 真正有 alpha 的地方，而不是绝对涨跌。
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from threading import Lock

import yfinance as yf


MOMENTUM_CACHE_SECONDS = max(300, int(os.getenv("MOMENTUM_CACHE_SECONDS", "14400")))  # 默认 4 小时
MOMENTUM_BENCHMARK = os.getenv("MOMENTUM_BENCHMARK", "QQQ")

# 每个窗口（交易日数）对应的权重，合计 = 1
_WINDOW_WEIGHTS: tuple[tuple[str, int, float], ...] = (
    ("1M", 21, 0.2),
    ("3M", 63, 0.5),
    ("6M", 126, 0.3),
)


@dataclass
class MomentumSnapshot:
    symbol: str
    return_5d: float | None   # 过去 5 个交易日累计涨幅，用于短期反转判断
    return_1m: float | None   # 百分比，例如 +3.5 表示 +3.5%
    return_3m: float | None
    return_6m: float | None
    excess_1m: float | None   # 相对基准超额
    excess_3m: float | None
    excess_6m: float | None
    composite: float | None   # 加权超额（百分比）
    drawdown_from_52w_high: float | None  # 距 52 周高点的百分比，负值（例如 -8.5 表示 -8.5%）
    annualized_vol_60d: float | None       # 过去 60 交易日年化波动率（百分比，例如 35 表示 35%）
    status: str  # ok / missing / error
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


_CACHE: dict[str, tuple[datetime, MomentumSnapshot]] = {}
_BENCH_CACHE: dict[str, tuple[datetime, list[float]]] = {}
_LOCK = Lock()


def _fetch_closes(symbol: str, lookback_days: int = 260) -> list[float]:
    """拉回最近 lookback_days 个交易日的收盘价数组，最新的在最后。

    默认 260 天能覆盖完整的 52 周窗口（~252 交易日）用于回撤计算。
    """
    ticker = yf.Ticker(symbol)
    hist = ticker.history(period="14mo", interval="1d", auto_adjust=True)
    if hist is None or hist.empty or "Close" not in hist.columns:
        return []
    closes = [float(v) for v in hist["Close"].tolist() if v is not None and v == v]  # 去 NaN
    return closes[-lookback_days:]


def _annualized_vol_pct(closes: list[float], window: int = 60) -> float | None:
    """根据最近 window 日的日收益率计算年化波动率（百分比）。"""
    if len(closes) <= window:
        return None
    series = closes[-(window + 1):]
    rets: list[float] = []
    for i in range(1, len(series)):
        prev = series[i - 1]
        cur = series[i]
        if prev is None or prev <= 0 or cur is None:
            continue
        rets.append((cur - prev) / prev)
    if len(rets) < 5:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    std = var ** 0.5
    return std * (252 ** 0.5) * 100.0


def _window_return_pct(closes: list[float], window: int) -> float | None:
    if len(closes) <= window:
        return None
    start = closes[-(window + 1)]
    end = closes[-1]
    if start is None or start <= 0:
        return None
    return (end - start) / start * 100.0


def _get_benchmark_closes() -> list[float]:
    now = datetime.now()
    with _LOCK:
        cached = _BENCH_CACHE.get(MOMENTUM_BENCHMARK)
        if cached and now - cached[0] < timedelta(seconds=MOMENTUM_CACHE_SECONDS):
            return cached[1]
    closes = _fetch_closes(MOMENTUM_BENCHMARK)
    if closes:
        with _LOCK:
            _BENCH_CACHE[MOMENTUM_BENCHMARK] = (now, closes)
    return closes


def _compute_snapshot(symbol: str, closes: list[float], bench_closes: list[float]) -> MomentumSnapshot:
    if not closes or not bench_closes:
        return MomentumSnapshot(
            symbol=symbol,
            return_5d=None,
            return_1m=None, return_3m=None, return_6m=None,
            excess_1m=None, excess_3m=None, excess_6m=None,
            composite=None,
            drawdown_from_52w_high=None,
            annualized_vol_60d=None,
            status="missing",
        )

    return_5d = _window_return_pct(closes, 5)

    # 距 52 周高点回撤（百分比，负值）。窗口按可用长度取，最多 252 日。
    window = closes[-252:] if len(closes) >= 252 else closes
    high = max(window)
    last = closes[-1]
    drawdown = (last - high) / high * 100.0 if high > 0 else None

    vol_60d = _annualized_vol_pct(closes, window=60)

    returns: dict[str, float | None] = {}
    excesses: dict[str, float | None] = {}
    weighted_sum = 0.0
    weight_hit = 0.0

    for name, window, weight in _WINDOW_WEIGHTS:
        r = _window_return_pct(closes, window)
        b = _window_return_pct(bench_closes, window)
        returns[name] = r
        if r is not None and b is not None:
            excess = r - b
            excesses[name] = excess
            weighted_sum += excess * weight
            weight_hit += weight
        else:
            excesses[name] = None

    composite: float | None
    if weight_hit > 0:
        composite = weighted_sum / weight_hit  # 归一化，缺窗口也能给结果
    else:
        composite = None

    return MomentumSnapshot(
        symbol=symbol,
        return_5d=return_5d,
        return_1m=returns.get("1M"),
        return_3m=returns.get("3M"),
        return_6m=returns.get("6M"),
        excess_1m=excesses.get("1M"),
        excess_3m=excesses.get("3M"),
        excess_6m=excesses.get("6M"),
        composite=composite,
        drawdown_from_52w_high=drawdown,
        annualized_vol_60d=vol_60d,
        status="ok" if composite is not None else "missing",
    )


def _fetch_once(symbol: str, bench_closes: list[float]) -> MomentumSnapshot:
    try:
        closes = _fetch_closes(symbol)
        return _compute_snapshot(symbol, closes, bench_closes)
    except Exception as exc:  # noqa: BLE001
        return MomentumSnapshot(
            symbol=symbol,
            return_5d=None,
            return_1m=None, return_3m=None, return_6m=None,
            excess_1m=None, excess_3m=None, excess_6m=None,
            composite=None,
            drawdown_from_52w_high=None,
            annualized_vol_60d=None,
            status="error",
            error=str(exc),
        )


def get_momentum(symbol: str) -> MomentumSnapshot:
    now = datetime.now()
    with _LOCK:
        cached = _CACHE.get(symbol)
        if cached is not None and now - cached[0] < timedelta(seconds=MOMENTUM_CACHE_SECONDS):
            return cached[1]

    bench_closes = _get_benchmark_closes()
    snapshot = _fetch_once(symbol, bench_closes)

    with _LOCK:
        if snapshot.status == "ok":
            _CACHE[symbol] = (now, snapshot)
        else:
            cached = _CACHE.get(symbol)
            if cached is not None:
                return cached[1]
    return snapshot


def get_momentum_batch(symbols: list[str]) -> dict[str, MomentumSnapshot]:
    # 先预热基准，避免每只股票都触发基准检查时抢锁
    _get_benchmark_closes()
    return {symbol: get_momentum(symbol) for symbol in symbols}


def get_market_regime() -> dict[str, object]:
    """通过 QQQ 收盘价与 200 日均线的相对位置，判断大盘状态。

    - bullish: QQQ > 200D MA，且 QQQ 20D MA 也 > 200D MA（趋势向上）
    - neutral: QQQ 在 200D MA 附近 ±2% 内震荡
    - bearish: QQQ < 200D MA 且 20D MA 也 < 200D MA

    用在 signal_engine 的标签阶段：熊市时把"强烈试买"门槛抬高。
    """
    closes = _get_benchmark_closes()
    if not closes or len(closes) < 200:
        return {
            "regime": "unknown",
            "benchmark": MOMENTUM_BENCHMARK,
            "price": None, "ma_200": None, "ma_20": None,
            "price_vs_ma200_pct": None,
        }
    last = closes[-1]
    ma_200 = sum(closes[-200:]) / 200.0
    ma_20 = sum(closes[-20:]) / 20.0
    diff_pct = (last - ma_200) / ma_200 * 100.0

    if diff_pct > 2 and ma_20 > ma_200:
        regime = "bullish"
    elif diff_pct < -2 and ma_20 < ma_200:
        regime = "bearish"
    else:
        regime = "neutral"

    return {
        "regime": regime,
        "benchmark": MOMENTUM_BENCHMARK,
        "price": round(last, 2),
        "ma_200": round(ma_200, 2),
        "ma_20": round(ma_20, 2),
        "price_vs_ma200_pct": round(diff_pct, 2),
    }
