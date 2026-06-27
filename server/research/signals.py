from __future__ import annotations

from typing import Any

from .indicators import compute_indicators


def clamp(value: float, minimum: float = 0, maximum: float = 100) -> float:
    return max(minimum, min(maximum, value))


def score_label(score: float, risk_score: float) -> str:
    if risk_score < 35:
        return "风险偏高"
    if score >= 78:
        return "强势观察"
    if score >= 62:
        return "震荡偏强"
    if score >= 45:
        return "中性观察"
    return "弱势回避"


def add_signal(items: list[dict[str, str]], tone: str, title: str, detail: str) -> None:
    items.append({"tone": tone, "title": title, "detail": detail})


def analyze_symbol(
    symbol: str,
    quote: dict[str, Any],
    history: list[dict[str, Any]],
    config: dict[str, Any],
) -> dict[str, Any]:
    indicator_result = compute_indicators(history, config)
    latest = indicator_result["latest"]
    indicator_engine = indicator_result.get("engine", "pandas")
    price = latest.get("close") or quote.get("price")
    signals: list[dict[str, str]] = []
    watch_conditions: list[dict[str, Any]] = []

    if not price:
        return {
            "symbol": symbol,
            "name": quote.get("name") or f"{symbol} 股票",
            "price": None,
            "change_percent": quote.get("change_percent"),
            "score": 0,
            "stance": "数据不足",
            "score_parts": {"trend": 0, "momentum": 0, "volume": 0, "risk": 0},
            "signals": [{"tone": "neutral", "title": "数据不足", "detail": "暂时无法计算技术信号。"}],
            "watch_conditions": [],
            "indicators": latest,
            "indicator_engine": indicator_engine,
            "levels": {},
            "data_points": indicator_result["data_points"],
            "source": quote.get("source", "unknown"),
            "updated_at": quote.get("updated_at"),
        }

    ma5 = latest.get("ma_5")
    ma20 = latest.get("ma_20")
    ma60 = latest.get("ma_60")
    rsi = latest.get("rsi")
    macd_hist = latest.get("macd_hist")
    volume_ratio = latest.get("volume_ratio")
    atr_pct = latest.get("atr_pct")
    support = latest.get("support_20")
    resistance = latest.get("resistance_20")
    boll_position = latest.get("boll_position")
    drawdown_20 = latest.get("drawdown_20")
    return_5 = latest.get("return_5")

    trend_score = 50
    if ma5 and ma20:
        if price >= ma5 >= ma20:
            trend_score += 28
            add_signal(signals, "positive", "均线偏多", "价格位于 MA5 与 MA20 上方，短线趋势占优。")
        elif price >= ma20:
            trend_score += 12
            add_signal(signals, "positive", "站上 MA20", "价格仍在中期均线之上，但短线节奏需要成交量确认。")
        else:
            trend_score -= 22
            add_signal(signals, "negative", "跌破 MA20", "价格低于 MA20，趋势修复前不宜提高仓位假设。")
    if ma20 and ma60 and ma20 >= ma60:
        trend_score += 8
    elif ma20 and ma60:
        trend_score -= 8

    momentum_score = 50
    if rsi is not None:
        if 45 <= rsi <= 68:
            momentum_score += 18
            add_signal(signals, "positive", "RSI 健康", f"RSI={rsi:.2f}，动量处于可跟踪区间。")
        elif rsi > 75:
            momentum_score -= 16
            add_signal(signals, "warning", "RSI 过热", f"RSI={rsi:.2f}，追高风险上升。")
        elif rsi < 35:
            momentum_score -= 12
            add_signal(signals, "warning", "RSI 偏弱", f"RSI={rsi:.2f}，反弹需要先确认止跌。")
    if macd_hist is not None:
        if macd_hist > 0:
            momentum_score += 12
            add_signal(signals, "positive", "MACD 红柱", "MACD 柱体为正，动量仍在修复。")
        else:
            momentum_score -= 10
            add_signal(signals, "negative", "MACD 弱化", "MACD 柱体为负，短线动量不足。")
    if return_5 is not None:
        momentum_score += clamp(return_5 * 2, -18, 18)

    volume_score = 50
    if volume_ratio is not None:
        if volume_ratio >= 1.6:
            volume_score += 24
            add_signal(signals, "positive", "成交放大", f"成交量约为均量 {volume_ratio:.2f} 倍。")
        elif volume_ratio <= 0.65:
            volume_score -= 10
            add_signal(signals, "neutral", "量能收缩", f"成交量约为均量 {volume_ratio:.2f} 倍，等待方向选择。")
        else:
            volume_score += 6

    risk_score = 72
    if atr_pct is not None:
        if atr_pct > 5:
            risk_score -= 24
            add_signal(signals, "warning", "波动偏大", f"ATR 占价格约 {atr_pct:.2f}%，止损空间需要放宽。")
        elif atr_pct < 2.5:
            risk_score += 8
    if drawdown_20 is not None and drawdown_20 < -10:
        risk_score -= 14
    if boll_position is not None:
        if boll_position > 0.95:
            risk_score -= 12
            add_signal(signals, "warning", "接近布林上轨", "价格靠近布林上轨，容易出现冲高分歧。")
        elif boll_position < 0.08:
            risk_score -= 8
            add_signal(signals, "warning", "接近布林下轨", "价格靠近布林下轨，先观察企稳信号。")

    trend_score = clamp(trend_score)
    momentum_score = clamp(momentum_score)
    volume_score = clamp(volume_score)
    risk_score = clamp(risk_score)
    score = round(trend_score * 0.34 + momentum_score * 0.28 + volume_score * 0.18 + risk_score * 0.20, 1)

    if resistance:
        watch_conditions.append(
            {
                "label": "突破近20周期压力",
                "metric": "price",
                "condition": "above",
                "threshold": round(float(resistance), 2),
            }
        )
    if support:
        watch_conditions.append(
            {
                "label": "跌破近20周期支撑",
                "metric": "price",
                "condition": "below",
                "threshold": round(float(support), 2),
            }
        )
    if ma20:
        watch_conditions.append(
            {
                "label": "回踩 MA20",
                "metric": "price",
                "condition": "below",
                "threshold": round(float(ma20), 2),
            }
        )

    if not signals:
        add_signal(signals, "neutral", "信号中性", "当前指标没有明显共振，适合继续观察。")

    return {
        "symbol": symbol,
        "name": quote.get("name") or f"{symbol} 股票",
        "price": round(float(price), 3),
        "change_percent": quote.get("change_percent"),
        "score": score,
        "stance": score_label(score, risk_score),
        "score_parts": {
            "trend": round(trend_score, 1),
            "momentum": round(momentum_score, 1),
            "volume": round(volume_score, 1),
            "risk": round(risk_score, 1),
        },
        "signals": signals[:6],
        "watch_conditions": watch_conditions[:4],
        "indicators": latest,
        "indicator_engine": indicator_engine,
        "levels": {
            "support_20": support,
            "resistance_20": resistance,
            "ma20": ma20,
            "atr_pct": atr_pct,
        },
        "data_points": indicator_result["data_points"],
        "source": quote.get("source", "unknown"),
        "updated_at": quote.get("updated_at"),
    }
