"""基本面因子集合：EPS 预期修正 + 盈利质量 + 估值 + 成长。

参考：
- Zacks："earnings estimate revisions are the most powerful force"
- MSCI Quality：ROE + 低杠杆 + 稳定盈利
- Seeking Alpha Quant：Value / Growth / Profitability / Momentum / EPS Revisions
- AQR：Value + Momentum + Quality 组合

所有因子都归一到 [-1, +1]，正值代表利好。
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from threading import Lock

import yfinance as yf


REVISIONS_CACHE_SECONDS = max(300, int(os.getenv("REVISIONS_CACHE_SECONDS", "43200")))  # 默认 12 小时
REVISIONS_TIMEOUT_SECONDS = max(3, int(os.getenv("REVISIONS_TIMEOUT_SECONDS", "10")))
INFO_CACHE_SECONDS = max(300, int(os.getenv("INFO_CACHE_SECONDS", "43200")))


@dataclass
class RevisionSnapshot:
    symbol: str
    up_last_30d: int | None
    down_last_30d: int | None
    up_last_7d: int | None
    down_last_7d: int | None
    net_score: float | None  # -1 ~ +1，正值代表分析师整体上修
    status: str  # ok / missing / error
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass
class QualitySnapshot:
    symbol: str
    roe: float | None                 # e.g. 0.34 = 34%
    gross_margin: float | None        # e.g. 0.68
    debt_to_equity: float | None      # yfinance 给的是百分比数，31.5 = 31.5%
    roe_score: float | None           # -1~+1
    margin_score: float | None
    leverage_score: float | None
    quality_score: float | None       # 三者加权
    status: str
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass
class ValueSnapshot:
    symbol: str
    forward_pe: float | None
    peg: float | None                 # 自己算：forward_pe / (earningsGrowth*100)
    value_score: float | None         # -1~+1，便宜为正
    value_note: str
    status: str
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass
class GrowthSnapshot:
    symbol: str
    earnings_growth: float | None     # yoy
    revenue_growth: float | None      # yoy
    growth_score: float | None        # -1~+1
    status: str
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


_CACHE: dict[str, tuple[datetime, RevisionSnapshot]] = {}
_INFO_CACHE: dict[str, tuple[datetime, dict]] = {}
_QUALITY_CACHE: dict[str, tuple[datetime, QualitySnapshot]] = {}
_VALUE_CACHE: dict[str, tuple[datetime, ValueSnapshot]] = {}
_GROWTH_CACHE: dict[str, tuple[datetime, GrowthSnapshot]] = {}
_LOCK = Lock()


def _get_info(symbol: str) -> dict:
    """对 yfinance 的 Ticker.info 做一层缓存，避免多因子重复抓。"""
    now = datetime.now()
    with _LOCK:
        cached = _INFO_CACHE.get(symbol)
        if cached and now - cached[0] < timedelta(seconds=INFO_CACHE_SECONDS):
            return cached[1]
    try:
        info = dict(yf.Ticker(symbol).info or {})
    except Exception:  # noqa: BLE001
        info = {}
    with _LOCK:
        if info:
            _INFO_CACHE[symbol] = (now, info)
    return info


def _to_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        f = float(value)
        if f != f:  # NaN
            return None
        return f
    except (TypeError, ValueError):
        return None


def _clip(value: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, value))


def _safe_int(value: object) -> int | None:
    try:
        if value is None:
            return None
        number = int(value)
        return number
    except (TypeError, ValueError):
        return None


def _compute_net_score(up: int | None, down: int | None) -> float | None:
    if up is None or down is None:
        return None
    total = up + down
    if total <= 0:
        return 0.0
    return (up - down) / total


def _fetch_once(symbol: str) -> RevisionSnapshot:
    try:
        ticker = yf.Ticker(symbol)
        revisions = ticker.eps_revisions
        if revisions is None or revisions.empty:
            return RevisionSnapshot(
                symbol=symbol,
                up_last_30d=None,
                down_last_30d=None,
                up_last_7d=None,
                down_last_7d=None,
                net_score=None,
                status="missing",
            )

        # yfinance 列名有 upLast7days / downLast7Days（大小写不完全一致），做一下兼容。
        columns = {col.lower(): col for col in revisions.columns}
        up30_col = columns.get("uplast30days")
        down30_col = columns.get("downlast30days")
        up7_col = columns.get("uplast7days")
        down7_col = columns.get("downlast7days")

        # 用年度预期行 `0y` 作为主信号，同时融合下一季度 `+1q` 行。
        # 两行加权平均能降低季节性噪声。
        def row_value(period: str, col: str | None) -> int | None:
            if col is None or period not in revisions.index:
                return None
            return _safe_int(revisions.loc[period, col])

        up30_y = row_value("0y", up30_col)
        down30_y = row_value("0y", down30_col)
        up30_q = row_value("+1q", up30_col)
        down30_q = row_value("+1q", down30_col)

        net_y = _compute_net_score(up30_y, down30_y)
        net_q = _compute_net_score(up30_q, down30_q)

        if net_y is None and net_q is None:
            net_score = None
        elif net_y is None:
            net_score = net_q
        elif net_q is None:
            net_score = net_y
        else:
            net_score = net_y * 0.6 + net_q * 0.4

        return RevisionSnapshot(
            symbol=symbol,
            up_last_30d=up30_y,
            down_last_30d=down30_y,
            up_last_7d=row_value("0y", up7_col),
            down_last_7d=row_value("0y", down7_col),
            net_score=net_score,
            status="ok" if net_score is not None else "missing",
        )
    except Exception as exc:  # noqa: BLE001 - 任意外部异常都兜底
        return RevisionSnapshot(
            symbol=symbol,
            up_last_30d=None,
            down_last_30d=None,
            up_last_7d=None,
            down_last_7d=None,
            net_score=None,
            status="error",
            error=str(exc),
        )


def get_revisions(symbol: str) -> RevisionSnapshot:
    """获取单只股票的 EPS 修正快照，带 12 小时内存缓存。"""
    now = datetime.now()
    with _LOCK:
        cached = _CACHE.get(symbol)
        if cached is not None:
            cached_at, snapshot = cached
            if now - cached_at < timedelta(seconds=REVISIONS_CACHE_SECONDS):
                return snapshot

    snapshot = _fetch_once(symbol)

    with _LOCK:
        # 只有成功抓到才更新缓存，失败时允许保留上次成功结果。
        if snapshot.status == "ok":
            _CACHE[symbol] = (now, snapshot)
        else:
            cached = _CACHE.get(symbol)
            if cached is not None:
                return cached[1]
    return snapshot


def get_revisions_batch(symbols: list[str]) -> dict[str, RevisionSnapshot]:
    return {symbol: get_revisions(symbol) for symbol in symbols}


# ===================== Quality 因子 =====================
#
# 参考 MSCI Quality：ROE（越高越好）、债务权益比（越低越好）、盈利稳定。
# 我们用"绝对阈值分段"把每个指标映射到 [-1, +1]，三者等权合成。
# 阈值以美股大盘股的经验分布为准，科技龙头大多 ROE ≥ 0.3。

def _score_roe(roe: float | None) -> float | None:
    if roe is None:
        return None
    if roe >= 0.30: return 1.0
    if roe >= 0.20: return 0.6
    if roe >= 0.12: return 0.2
    if roe >= 0.05: return -0.2
    if roe >= 0.0:  return -0.5
    return -1.0


def _score_margin(margin: float | None) -> float | None:
    if margin is None:
        return None
    if margin >= 0.60: return 1.0
    if margin >= 0.45: return 0.6
    if margin >= 0.30: return 0.2
    if margin >= 0.15: return -0.2
    if margin >= 0.05: return -0.5
    return -1.0


def _score_leverage(de: float | None) -> float | None:
    # yfinance 的 debtToEquity 是百分比：31.5 → 31.5%。低杠杆为正。
    if de is None:
        return None
    if de <= 20:  return 1.0
    if de <= 50:  return 0.4
    if de <= 100: return 0.0
    if de <= 200: return -0.5
    return -1.0


def _compute_quality(symbol: str) -> QualitySnapshot:
    info = _get_info(symbol)
    if not info:
        return QualitySnapshot(symbol, None, None, None, None, None, None, None, "missing")

    roe = _to_float(info.get("returnOnEquity"))
    margin = _to_float(info.get("grossMargins"))
    de = _to_float(info.get("debtToEquity"))

    roe_s = _score_roe(roe)
    margin_s = _score_margin(margin)
    lev_s = _score_leverage(de)

    parts = [s for s in (roe_s, margin_s, lev_s) if s is not None]
    if not parts:
        return QualitySnapshot(symbol, roe, margin, de, roe_s, margin_s, lev_s, None, "missing")

    quality_score = _clip(sum(parts) / len(parts))
    return QualitySnapshot(
        symbol=symbol, roe=roe, gross_margin=margin, debt_to_equity=de,
        roe_score=roe_s, margin_score=margin_s, leverage_score=lev_s,
        quality_score=quality_score, status="ok",
    )


def get_quality(symbol: str) -> QualitySnapshot:
    now = datetime.now()
    with _LOCK:
        cached = _QUALITY_CACHE.get(symbol)
        if cached and now - cached[0] < timedelta(seconds=INFO_CACHE_SECONDS):
            return cached[1]
    snap = _compute_quality(symbol)
    with _LOCK:
        if snap.status == "ok":
            _QUALITY_CACHE[symbol] = (now, snap)
        else:
            cached = _QUALITY_CACHE.get(symbol)
            if cached:
                return cached[1]
    return snap


def get_quality_batch(symbols: list[str]) -> dict[str, QualitySnapshot]:
    return {s: get_quality(s) for s in symbols}


# ===================== Value 因子 =====================
#
# 优先用 PEG（Forward PE ÷ 盈利增速 × 100）：越低越便宜。
# PEG 不可用时退化到 forward PE 的"池内百分位"（由 watchlist_service 注入）。
# 纯 PE 在科技股上容易永远扣分，所以首选 PEG。

def _score_peg(peg: float | None) -> float | None:
    if peg is None or peg <= 0:
        return None
    if peg <= 0.6:  return 1.0
    if peg <= 1.0:  return 0.6
    if peg <= 1.5:  return 0.2
    if peg <= 2.5:  return -0.2
    if peg <= 4.0:  return -0.5
    return -1.0


def _compute_value(symbol: str) -> ValueSnapshot:
    info = _get_info(symbol)
    if not info:
        return ValueSnapshot(symbol, None, None, None, "数据缺失", "missing")

    fpe = _to_float(info.get("forwardPE"))
    eg = _to_float(info.get("earningsGrowth"))

    peg: float | None = None
    if fpe is not None and eg is not None and eg > 0:
        peg = fpe / (eg * 100.0)

    value_score = _score_peg(peg)
    if value_score is not None:
        note = f"PEG={peg:.2f}（forwardPE {fpe:.1f} ÷ 盈利增速 {eg*100:.1f}%）"
        status = "ok"
    elif fpe is not None:
        note = f"盈利增速不适用，仅供参考 forwardPE={fpe:.1f}"
        status = "partial"
    else:
        note = "估值数据缺失"
        status = "missing"

    return ValueSnapshot(
        symbol=symbol, forward_pe=fpe, peg=peg,
        value_score=value_score, value_note=note, status=status,
    )


def get_value(symbol: str) -> ValueSnapshot:
    now = datetime.now()
    with _LOCK:
        cached = _VALUE_CACHE.get(symbol)
        if cached and now - cached[0] < timedelta(seconds=INFO_CACHE_SECONDS):
            return cached[1]
    snap = _compute_value(symbol)
    with _LOCK:
        if snap.status in ("ok", "partial"):
            _VALUE_CACHE[symbol] = (now, snap)
        else:
            cached = _VALUE_CACHE.get(symbol)
            if cached:
                return cached[1]
    return snap


def get_value_batch(symbols: list[str]) -> dict[str, ValueSnapshot]:
    return {s: get_value(s) for s in symbols}


# ===================== Growth 因子 =====================
#
# 用最近的 earningsGrowth（EPS YoY）和 revenueGrowth（营收 YoY），各占一半。
# 阈值按美股蓝筹经验分布：+30%/+15%/0/−10% 等。

def _score_growth_metric(g: float | None) -> float | None:
    if g is None:
        return None
    if g >= 0.50:  return 1.0
    if g >= 0.25:  return 0.6
    if g >= 0.10:  return 0.2
    if g >= 0.0:   return -0.2
    if g >= -0.10: return -0.5
    return -1.0


def _compute_growth(symbol: str) -> GrowthSnapshot:
    info = _get_info(symbol)
    if not info:
        return GrowthSnapshot(symbol, None, None, None, "missing")

    eg = _to_float(info.get("earningsGrowth"))
    rg = _to_float(info.get("revenueGrowth"))

    eg_s = _score_growth_metric(eg)
    rg_s = _score_growth_metric(rg)
    parts = [s for s in (eg_s, rg_s) if s is not None]
    if not parts:
        return GrowthSnapshot(symbol, eg, rg, None, "missing")

    # 盈利增速权重更高（0.6 / 0.4），因为 EPS 直接对应股价
    if eg_s is not None and rg_s is not None:
        growth_score = _clip(eg_s * 0.6 + rg_s * 0.4)
    else:
        growth_score = _clip(sum(parts) / len(parts))

    return GrowthSnapshot(symbol, eg, rg, growth_score, "ok")


def get_growth(symbol: str) -> GrowthSnapshot:
    now = datetime.now()
    with _LOCK:
        cached = _GROWTH_CACHE.get(symbol)
        if cached and now - cached[0] < timedelta(seconds=INFO_CACHE_SECONDS):
            return cached[1]
    snap = _compute_growth(symbol)
    with _LOCK:
        if snap.status == "ok":
            _GROWTH_CACHE[symbol] = (now, snap)
        else:
            cached = _GROWTH_CACHE.get(symbol)
            if cached:
                return cached[1]
    return snap


def get_growth_batch(symbols: list[str]) -> dict[str, GrowthSnapshot]:
    return {s: get_growth(s) for s in symbols}
