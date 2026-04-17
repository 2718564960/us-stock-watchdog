"""行业相对强弱因子（Industry Relative Strength）。

参考 IBD Composite Rating 的 Industry Group Strength 权重。
每只股票对应一个行业 ETF（比如 TSM/NVDA/AMD → SOXX，MSFT/GOOGL → XLK），
计算该行业 ETF 过去 3 个月相对 QQQ 的超额收益：
- 行业领先大盘 → 加分
- 行业跑输大盘 → 扣分

这层因子的意义是：个股强弱可能来自板块 beta，也可能来自公司 alpha。
我们已经用 momentum.composite 捕捉了个股相对 QQQ 的超额，行业 RS 再做一次"板块层"
评估，让同一板块内的股票在板块弱势时也能被适度降分。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from threading import Lock

from .momentum import _fetch_closes, _window_return_pct

INDUSTRY_CACHE_SECONDS = 4 * 3600  # 4 小时

# 股票 → 代表性行业 ETF 映射。
# 对于用户自选股没有显式映射时，fallback 到 QQQ（等价于"板块层无信号"，贡献 0）。
SYMBOL_TO_INDUSTRY_ETF: dict[str, str] = {
    # 半导体
    "NVDA": "SOXX", "AMD": "SOXX", "TSM": "SOXX", "AVGO": "SOXX",
    "INTC": "SOXX", "MU": "SOXX", "QCOM": "SOXX", "ASML": "SOXX",
    # 大型科技 / 软件
    "MSFT": "XLK", "AAPL": "XLK", "ORCL": "XLK", "CRM": "XLK",
    "ADBE": "XLK", "NOW": "XLK", "PLTR": "XLK", "CRWV": "XLK",
    # 通信服务（META、GOOGL 归这里更准）
    "GOOGL": "XLC", "GOOG": "XLC", "META": "XLC", "NFLX": "XLC",
    # 消费
    "AMZN": "XLY", "TSLA": "XLY",
    # 中概（用 KWEB 代表）
    "BABA": "KWEB", "JD": "KWEB", "PDD": "KWEB", "BIDU": "KWEB",
}

INDUSTRY_BENCHMARK = "QQQ"  # 行业 ETF 都相对这个算超额


@dataclass
class IndustryRSSnapshot:
    symbol: str
    industry_etf: str | None
    industry_return_3m: float | None     # 行业 ETF 过去 3M 绝对收益（百分比）
    benchmark_return_3m: float | None    # QQQ 过去 3M
    excess_3m: float | None              # 行业 ETF - QQQ
    status: str                          # ok / missing / fallback / error
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


_CACHE: dict[str, tuple[datetime, IndustryRSSnapshot]] = {}
_ETF_CLOSES_CACHE: dict[str, tuple[datetime, list[float]]] = {}
_LOCK = Lock()


def _get_etf_closes(symbol: str) -> list[float]:
    now = datetime.now()
    with _LOCK:
        cached = _ETF_CLOSES_CACHE.get(symbol)
        if cached and now - cached[0] < timedelta(seconds=INDUSTRY_CACHE_SECONDS):
            return cached[1]
    closes = _fetch_closes(symbol)
    if closes:
        with _LOCK:
            _ETF_CLOSES_CACHE[symbol] = (now, closes)
    return closes


def _compute(symbol: str) -> IndustryRSSnapshot:
    etf = SYMBOL_TO_INDUSTRY_ETF.get(symbol)
    if etf is None:
        return IndustryRSSnapshot(
            symbol=symbol, industry_etf=None,
            industry_return_3m=None, benchmark_return_3m=None, excess_3m=None,
            status="fallback",
        )
    try:
        etf_closes = _get_etf_closes(etf)
        bench_closes = _get_etf_closes(INDUSTRY_BENCHMARK)
        if not etf_closes or not bench_closes:
            return IndustryRSSnapshot(
                symbol=symbol, industry_etf=etf,
                industry_return_3m=None, benchmark_return_3m=None, excess_3m=None,
                status="missing",
            )
        etf_3m = _window_return_pct(etf_closes, 63)
        bench_3m = _window_return_pct(bench_closes, 63)
        if etf_3m is None or bench_3m is None:
            return IndustryRSSnapshot(
                symbol=symbol, industry_etf=etf,
                industry_return_3m=etf_3m, benchmark_return_3m=bench_3m, excess_3m=None,
                status="missing",
            )
        return IndustryRSSnapshot(
            symbol=symbol, industry_etf=etf,
            industry_return_3m=etf_3m, benchmark_return_3m=bench_3m,
            excess_3m=etf_3m - bench_3m, status="ok",
        )
    except Exception as exc:  # noqa: BLE001
        return IndustryRSSnapshot(
            symbol=symbol, industry_etf=etf,
            industry_return_3m=None, benchmark_return_3m=None, excess_3m=None,
            status="error", error=str(exc),
        )


def get_industry_rs(symbol: str) -> IndustryRSSnapshot:
    now = datetime.now()
    with _LOCK:
        cached = _CACHE.get(symbol)
        if cached and now - cached[0] < timedelta(seconds=INDUSTRY_CACHE_SECONDS):
            return cached[1]
    snap = _compute(symbol)
    with _LOCK:
        if snap.status in ("ok", "fallback"):
            _CACHE[symbol] = (now, snap)
        else:
            cached = _CACHE.get(symbol)
            if cached:
                return cached[1]
    return snap


def get_industry_rs_batch(symbols: list[str]) -> dict[str, IndustryRSSnapshot]:
    return {s: get_industry_rs(s) for s in symbols}
