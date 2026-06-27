from __future__ import annotations

import math
from typing import Any

import pandas as pd


def clean_number(value: Any, digits: int = 4) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return round(number, digits)


def history_to_frame(history: list[dict[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame(history or [])
    if frame.empty:
        return pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume"])

    for column in ["open", "high", "low", "close", "volume"]:
        frame[column] = pd.to_numeric(frame.get(column), errors="coerce")
    frame = frame.dropna(subset=["close"]).copy()
    if "time" in frame.columns:
        frame = frame.sort_values("time")
    return frame.reset_index(drop=True)


def apply_pandas_indicators(
    frame: pd.DataFrame,
    close: pd.Series,
    high: pd.Series,
    low: pd.Series,
    indicators_config: dict[str, Any],
) -> None:
    rsi_window = int(indicators_config.get("rsi_window", 14))
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(rsi_window).mean()
    loss = (-delta.clip(upper=0)).rolling(rsi_window).mean()
    rs = gain / loss.replace(0, pd.NA)
    frame["rsi"] = 100 - (100 / (1 + rs))
    frame.loc[(loss == 0) & (gain > 0), "rsi"] = 100

    fast = int(indicators_config.get("macd_fast", 12))
    slow = int(indicators_config.get("macd_slow", 26))
    signal = int(indicators_config.get("macd_signal", 9))
    frame["macd"] = close.ewm(span=fast, adjust=False).mean() - close.ewm(span=slow, adjust=False).mean()
    frame["macd_signal"] = frame["macd"].ewm(span=signal, adjust=False).mean()
    frame["macd_hist"] = frame["macd"] - frame["macd_signal"]

    boll_window = int(indicators_config.get("boll_window", 20))
    boll_std = float(indicators_config.get("boll_std", 2.0))
    frame["boll_mid"] = close.rolling(boll_window).mean()
    rolling_std = close.rolling(boll_window).std()
    frame["boll_upper"] = frame["boll_mid"] + rolling_std * boll_std
    frame["boll_lower"] = frame["boll_mid"] - rolling_std * boll_std

    atr_window = int(indicators_config.get("atr_window", 14))
    previous_close = close.shift(1)
    true_range = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    frame["atr"] = true_range.rolling(atr_window).mean()


def apply_talib_indicators(
    frame: pd.DataFrame,
    close: pd.Series,
    high: pd.Series,
    low: pd.Series,
    indicators_config: dict[str, Any],
) -> str:
    import talib

    rsi_window = int(indicators_config.get("rsi_window", 14))
    fast = int(indicators_config.get("macd_fast", 12))
    slow = int(indicators_config.get("macd_slow", 26))
    signal = int(indicators_config.get("macd_signal", 9))
    boll_window = int(indicators_config.get("boll_window", 20))
    boll_std = float(indicators_config.get("boll_std", 2.0))
    atr_window = int(indicators_config.get("atr_window", 14))

    close_values = close.astype(float).to_numpy()
    high_values = high.astype(float).to_numpy()
    low_values = low.astype(float).to_numpy()
    frame["rsi"] = talib.RSI(close_values, timeperiod=rsi_window)
    macd, macd_signal, macd_hist = talib.MACD(
        close_values,
        fastperiod=fast,
        slowperiod=slow,
        signalperiod=signal,
    )
    frame["macd"] = macd
    frame["macd_signal"] = macd_signal
    frame["macd_hist"] = macd_hist
    boll_upper, boll_mid, boll_lower = talib.BBANDS(
        close_values,
        timeperiod=boll_window,
        nbdevup=boll_std,
        nbdevdn=boll_std,
        matype=0,
    )
    frame["boll_mid"] = boll_mid
    frame["boll_upper"] = boll_upper
    frame["boll_lower"] = boll_lower
    frame["atr"] = talib.ATR(high_values, low_values, close_values, timeperiod=atr_window)
    return "talib"


def apply_ta_indicators(
    frame: pd.DataFrame,
    close: pd.Series,
    high: pd.Series,
    low: pd.Series,
    indicators_config: dict[str, Any],
) -> str:
    from ta.momentum import RSIIndicator
    from ta.trend import MACD
    from ta.volatility import AverageTrueRange, BollingerBands

    rsi_window = int(indicators_config.get("rsi_window", 14))
    fast = int(indicators_config.get("macd_fast", 12))
    slow = int(indicators_config.get("macd_slow", 26))
    signal = int(indicators_config.get("macd_signal", 9))
    boll_window = int(indicators_config.get("boll_window", 20))
    boll_std = float(indicators_config.get("boll_std", 2.0))
    atr_window = int(indicators_config.get("atr_window", 14))

    frame["rsi"] = RSIIndicator(close=close, window=rsi_window).rsi()
    macd = MACD(close=close, window_fast=fast, window_slow=slow, window_sign=signal)
    frame["macd"] = macd.macd()
    frame["macd_signal"] = macd.macd_signal()
    frame["macd_hist"] = macd.macd_diff()
    boll = BollingerBands(close=close, window=boll_window, window_dev=boll_std)
    frame["boll_mid"] = boll.bollinger_mavg()
    frame["boll_upper"] = boll.bollinger_hband()
    frame["boll_lower"] = boll.bollinger_lband()
    frame["atr"] = AverageTrueRange(high=high, low=low, close=close, window=atr_window).average_true_range()
    return "ta"


def compute_indicators(history: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    indicators_config = config.get("indicators", {})
    frame = history_to_frame(history)
    if frame.empty:
        return {"latest": {}, "frame": frame, "data_points": 0, "engine": "none"}

    close = frame["close"]
    high = frame["high"].fillna(close)
    low = frame["low"].fillna(close)
    volume = frame["volume"].fillna(0)

    for window in indicators_config.get("ma_windows", [5, 10, 20, 60]):
        frame[f"ma_{window}"] = close.rolling(window).mean()
        frame[f"ema_{window}"] = close.ewm(span=window, adjust=False).mean()

    engine = "pandas"
    try:
        engine = apply_talib_indicators(frame, close, high, low, indicators_config)
    except Exception:
        try:
            engine = apply_ta_indicators(frame, close, high, low, indicators_config)
        except Exception:
            apply_pandas_indicators(frame, close, high, low, indicators_config)
    band_width = frame["boll_upper"] - frame["boll_lower"]
    frame["boll_position"] = (close - frame["boll_lower"]) / band_width.replace(0, pd.NA)

    frame["atr_pct"] = frame["atr"] / close * 100

    volume_window = int(indicators_config.get("volume_window", 20))
    frame["volume_ma"] = volume.rolling(volume_window).mean()
    frame["volume_ratio"] = volume / frame["volume_ma"].replace(0, pd.NA)
    frame["return_1"] = close.pct_change() * 100
    frame["return_5"] = close.pct_change(5) * 100
    frame["return_20"] = close.pct_change(20) * 100
    frame["drawdown_20"] = (close / close.rolling(20).max() - 1) * 100
    frame["support_20"] = low.rolling(20).min()
    frame["resistance_20"] = high.rolling(20).max()

    last = frame.iloc[-1]
    latest = {
        "close": clean_number(last.get("close"), 3),
        "rsi": clean_number(last.get("rsi"), 2),
        "macd": clean_number(last.get("macd"), 4),
        "macd_signal": clean_number(last.get("macd_signal"), 4),
        "macd_hist": clean_number(last.get("macd_hist"), 4),
        "boll_mid": clean_number(last.get("boll_mid"), 3),
        "boll_upper": clean_number(last.get("boll_upper"), 3),
        "boll_lower": clean_number(last.get("boll_lower"), 3),
        "boll_position": clean_number(last.get("boll_position"), 3),
        "atr": clean_number(last.get("atr"), 3),
        "atr_pct": clean_number(last.get("atr_pct"), 2),
        "volume_ma": clean_number(last.get("volume_ma"), 0),
        "volume_ratio": clean_number(last.get("volume_ratio"), 2),
        "return_1": clean_number(last.get("return_1"), 2),
        "return_5": clean_number(last.get("return_5"), 2),
        "return_20": clean_number(last.get("return_20"), 2),
        "drawdown_20": clean_number(last.get("drawdown_20"), 2),
        "support_20": clean_number(last.get("support_20"), 3),
        "resistance_20": clean_number(last.get("resistance_20"), 3),
    }
    for window in indicators_config.get("ma_windows", [5, 10, 20, 60]):
        latest[f"ma_{window}"] = clean_number(last.get(f"ma_{window}"), 3)
        latest[f"ema_{window}"] = clean_number(last.get(f"ema_{window}"), 3)

    return {"latest": latest, "frame": frame, "data_points": len(frame), "engine": engine}
