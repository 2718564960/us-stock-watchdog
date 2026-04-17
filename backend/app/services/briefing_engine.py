from __future__ import annotations

from .watchlist_service import build_dashboard_payload


def _safe_pct_text(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:+.2f}%"


def build_briefing_payload(dashboard: dict[str, object] | None = None) -> dict[str, object]:
    if dashboard is None:
        dashboard = build_dashboard_payload()
    items = dashboard["items"]

    strong_list = [item for item in items if item["signal"]["label"] == "强烈试买"]
    candidates = [item for item in items if item["signal"]["label"] == "候选试买"]
    hold_list = [item for item in items if item["signal"]["label"] == "持有跟踪"]
    watch_list = [item for item in items if item["signal"]["label"] == "观望"]
    risk_list = [item for item in items if item["signal"]["label"] == "风险减仓观察"]
    # 强烈试买合并进"可优先观察"
    priority_list = strong_list + candidates

    ai_score = dashboard["group_scores"].get("AI 算力链")
    platform_score = dashboard["group_scores"].get("平台与应用层")

    if ai_score is not None and platform_score is not None and ai_score >= platform_score + 5:
        headline = "AI 算力链相对更强"
    elif ai_score is not None and platform_score is not None and platform_score >= ai_score + 5:
        headline = "平台股相对更稳"
    else:
        headline = "整体分化，先看确认"

    summary_parts = []
    if priority_list:
        prefix = "池内排名最前的进攻候选：" if strong_list else "可优先观察试买信号的有 "
        summary_parts.append(
            prefix
            + "、".join(item["symbol"] for item in priority_list[:3])
            + "。"
        )
    if watch_list:
        summary_parts.append(
            "更适合先观望的有 "
            + "、".join(item["symbol"] for item in watch_list[:3])
            + "。"
        )
    if risk_list:
        summary_parts.append(
            "风险侧更高的有 "
            + "、".join(item["symbol"] for item in risk_list[:2])
            + "。"
        )
    if not summary_parts:
        summary_parts.append("当前没有特别极端的信号，适合继续跟踪分化。")

    benchmarks = {item["symbol"]: item for item in dashboard["benchmarks"]}
    qqq = benchmarks.get("QQQ", {})
    soxx = benchmarks.get("SOXX", {})

    return {
        "generated_at": dashboard["generated_at"],
        "headline": headline,
        "summary": " ".join(summary_parts),
        "market_context": {
            "QQQ": _safe_pct_text(qqq.get("change_pct")),
            "SOXX": _safe_pct_text(soxx.get("change_pct")),
        },
        "lists": {
            "strong": [item["symbol"] for item in strong_list],
            "candidates": [item["symbol"] for item in candidates],
            "hold": [item["symbol"] for item in hold_list],
            "watch": [item["symbol"] for item in watch_list],
            "risk": [item["symbol"] for item in risk_list],
        },
    }
