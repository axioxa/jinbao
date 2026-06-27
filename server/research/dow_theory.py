from __future__ import annotations

import math
from typing import Any

import pandas as pd

from .indicators import compute_indicators, history_to_frame


def clean(value: Any, digits: int = 4) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number):
        return 0.0
    return round(number, digits)


def _pivot_points(frame: pd.DataFrame, window: int) -> list[dict[str, Any]]:
    high = frame["high"].fillna(frame["close"])
    low = frame["low"].fillna(frame["close"])
    pivots: list[dict[str, Any]] = []
    if len(frame) < window * 2 + 1:
        return pivots

    for index in range(window, len(frame) - window):
        high_slice = high.iloc[index - window : index + window + 1]
        low_slice = low.iloc[index - window : index + window + 1]
        current_high = high.iloc[index]
        current_low = low.iloc[index]
        if current_high == high_slice.max():
            pivots.append(
                {
                    "index": index,
                    "time": frame.iloc[index].get("time"),
                    "type": "high",
                    "price": clean(current_high, 3),
                }
            )
        if current_low == low_slice.min():
            pivots.append(
                {
                    "index": index,
                    "time": frame.iloc[index].get("time"),
                    "type": "low",
                    "price": clean(current_low, 3),
                }
            )
    return sorted(pivots, key=lambda item: (item["index"], 0 if item["type"] == "low" else 1))


def _slope(values: pd.Series) -> float:
    clean_values = pd.to_numeric(values, errors="coerce").dropna()
    if len(clean_values) < 2:
        return 0.0
    start = float(clean_values.iloc[0])
    end = float(clean_values.iloc[-1])
    return (end - start) / max(1, len(clean_values) - 1)


def _trend_from_pivots(pivots: list[dict[str, Any]], frame: pd.DataFrame) -> dict[str, Any]:
    highs = [item for item in pivots if item["type"] == "high"][-3:]
    lows = [item for item in pivots if item["type"] == "low"][-3:]
    close = frame["close"]
    last_close = float(close.iloc[-1])
    ma20 = float(close.rolling(20).mean().iloc[-1]) if len(close) >= 20 else last_close
    ma60 = float(close.rolling(60).mean().iloc[-1]) if len(close) >= 60 else ma20
    pivot_tolerance = max(last_close * 0.002, 0.01)

    higher_highs = len(highs) >= 2 and highs[-1]["price"] > highs[-2]["price"] + pivot_tolerance
    higher_lows = len(lows) >= 2 and lows[-1]["price"] > lows[-2]["price"] + pivot_tolerance
    lower_highs = len(highs) >= 2 and highs[-1]["price"] < highs[-2]["price"] - pivot_tolerance
    lower_lows = len(lows) >= 2 and lows[-1]["price"] < lows[-2]["price"] - pivot_tolerance
    broke_last_high = bool(highs) and last_close > highs[-1]["price"] + pivot_tolerance
    broke_last_low = bool(lows) and last_close < lows[-1]["price"] - pivot_tolerance
    ma_slope = _slope(close.tail(20))

    if broke_last_high and (higher_lows or last_close >= ma20):
        state = "uptrend"
        label = "上升突破"
        bias = "价格突破最近有效摆动高点，道氏结构转向上方确认。"
    elif broke_last_low and (lower_highs or last_close <= ma20):
        state = "downtrend"
        label = "支撑破位"
        bias = "价格跌破最近有效摆动低点，道氏结构已经转弱，优先按下行延伸观察。"
    elif higher_highs and higher_lows and last_close >= ma20:
        state = "uptrend"
        label = "上升趋势"
        bias = "高点与低点同步抬高，价格仍在中期均线附近或上方。"
    elif lower_highs and lower_lows and last_close <= ma20:
        state = "downtrend"
        label = "下降趋势"
        bias = "高点与低点同步降低，价格仍在中期均线附近或下方。"
    elif higher_lows and not lower_highs:
        state = "recovering"
        label = "修复趋势"
        bias = "低点开始抬高，但高点确认不足，趋势仍需突破验证。"
    elif lower_highs and not higher_lows:
        state = "weakening"
        label = "转弱趋势"
        bias = "高点开始降低，但下方低点尚未完全破坏，走势进入防守区。"
    else:
        state = "range"
        label = "震荡未确认"
        bias = "最近高低点没有形成连续方向，暂按区间震荡处理。"

    structure_score = sum([higher_highs, higher_lows, lower_highs, lower_lows, broke_last_high, broke_last_low])
    ma_score = 1 if (state in {"uptrend", "recovering"} and ma20 >= ma60) or (state in {"downtrend", "weakening"} and ma20 <= ma60) else 0
    pivot_score = min(len(highs), 2) + min(len(lows), 2)
    confidence = min(88, 38 + structure_score * 10 + ma_score * 8 + pivot_score * 4)
    if state == "range":
        confidence = min(confidence, 52)

    return {
        "state": state,
        "label": label,
        "bias": bias,
        "confidence": confidence,
        "higher_highs": higher_highs,
        "higher_lows": higher_lows,
        "lower_highs": lower_highs,
        "lower_lows": lower_lows,
        "broke_last_high": broke_last_high,
        "broke_last_low": broke_last_low,
        "ma20": clean(ma20, 3),
        "ma60": clean(ma60, 3),
        "slope": clean(ma_slope, 5),
        "last_high": highs[-1] if highs else None,
        "last_low": lows[-1] if lows else None,
    }


def _projection(frame: pd.DataFrame, trend: dict[str, Any], steps: int) -> list[dict[str, Any]]:
    close = frame["close"]
    last_close = float(close.iloc[-1])
    recent_slope = _slope(close.tail(18))
    mid_slope = _slope(close.tail(40))
    slope = recent_slope * 0.6 + mid_slope * 0.4

    if trend["state"] in {"uptrend", "recovering"}:
        slope = max(abs(slope) * 0.65, last_close * 0.0008)
    elif trend["state"] in {"downtrend", "weakening"}:
        slope = -max(abs(slope) * 0.65, last_close * 0.0008)
    else:
        slope = slope * 0.25

    atr = pd.to_numeric(frame.get("atr"), errors="coerce").dropna()
    atr_value = float(atr.iloc[-1]) if len(atr) else max(last_close * 0.015, 1)
    projection = []
    for step in range(1, steps + 1):
        projected = max(0.01, last_close + slope * step)
        band = atr_value * math.sqrt(step) * 0.55
        projection.append(
            {
                "time": f"T+{step}",
                "step": step,
                "projected": clean(projected, 3),
                "upper": clean(projected + band, 3),
                "lower": clean(max(0.01, projected - band), 3),
            }
        )
    return projection


def analyze_dow_trend(
    symbol: str,
    history: list[dict[str, Any]],
    config: dict[str, Any],
    period: str = "day",
    lookback_bars: int = 120,
    projection_bars: int = 18,
    pivot_window: int = 4,
) -> dict[str, Any]:
    frame = history_to_frame(history)
    if len(frame) < 50:
        return {
            "symbol": symbol,
            "period": period,
            "ok": False,
            "message": "历史数据不足，至少需要 50 根 K 线才能识别道氏趋势。",
            "dow_trend": {},
        }

    frame = frame.tail(max(60, min(int(lookback_bars), 260))).reset_index(drop=True)
    indicators = compute_indicators(frame.to_dict("records"), config)["frame"]
    pivots = _pivot_points(indicators, max(2, min(int(pivot_window), 8)))
    trend = _trend_from_pivots(pivots, indicators)
    projection = _projection(indicators, trend, max(6, min(int(projection_bars), 36)))

    curve = []
    for index, row in indicators.tail(90).iterrows():
        curve.append(
            {
                "index": len(curve),
                "time": row.get("time"),
                "close": clean(row.get("close"), 3),
                "ma20": clean(row.get("ma_20"), 3),
            }
        )

    last_close = clean(indicators["close"].iloc[-1], 3)
    recent_high = clean(indicators["high"].tail(20).max(), 3)
    recent_low = clean(indicators["low"].tail(20).min(), 3)
    support = trend.get("last_low", {}).get("price") if trend.get("last_low") else recent_low
    resistance = trend.get("last_high", {}).get("price") if trend.get("last_high") else recent_high

    return {
        "symbol": symbol,
        "period": period,
        "ok": True,
        "dow_trend": {
            **trend,
            "last_close": last_close,
            "support": clean(support, 3),
            "resistance": clean(resistance, 3),
            "historical_curve": curve,
            "projection_curve": projection,
            "pivots": pivots[-10:],
            "message": "基于最近摆动高低点、均线方向与波动率生成趋势延伸线；预测曲线仅表示趋势推演，不构成投资建议。",
        },
    }
