from __future__ import annotations

import math
import warnings
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd


_QLIB_INITIALIZED: dict[str, str] = {}


def _clean(value: Any, digits: int = 4) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return round(number, digits)


def qlib_symbol(symbol: str) -> str:
    safe_symbol = "".join(ch for ch in str(symbol or "") if ch.isdigit())[:6]
    if len(safe_symbol) != 6:
        return safe_symbol
    prefix = "SH" if safe_symbol.startswith(("5", "6", "9")) else "SZ"
    return f"{prefix}{safe_symbol}"


def _provider_uri(config: dict[str, Any]) -> Path:
    qlib_config = config.get("qlib", {}) if isinstance(config.get("qlib"), dict) else {}
    return Path(str(qlib_config.get("provider_uri") or "~/.qlib/qlib_data/cn_data")).expanduser()


def _init_qlib(provider_uri: Path, region: str) -> None:
    key = f"{provider_uri}:{region}"
    if _QLIB_INITIALIZED.get("key") == key:
        return

    import qlib

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        qlib.init(provider_uri=str(provider_uri), region=region)
    _QLIB_INITIALIZED["key"] = key


def qlib_snapshot(symbol: str, config: dict[str, Any], rows: int = 60) -> dict[str, Any]:
    provider_uri = _provider_uri(config)
    qlib_config = config.get("qlib", {}) if isinstance(config.get("qlib"), dict) else {}
    region = str(qlib_config.get("region") or "cn")
    safe_symbol = "".join(ch for ch in str(symbol or "") if ch.isdigit())[:6]
    instrument = qlib_symbol(safe_symbol)

    if not provider_uri.exists():
        return {
            "ok": False,
            "engine": "qlib",
            "symbol": safe_symbol,
            "qlib_symbol": instrument,
            "provider_uri": str(provider_uri),
            "message": "Qlib 数据目录不存在。",
            "rows": [],
            "metrics": {},
        }

    try:
        _init_qlib(provider_uri, region)
        from qlib.data import D

        end_day = date.today()
        start_day = end_day - timedelta(days=3650)
        frame = D.features(
            [instrument],
            ["$open", "$high", "$low", "$close", "$volume"],
            start_time=start_day.isoformat(),
            end_time=end_day.isoformat(),
        )
    except Exception as exc:
        return {
            "ok": False,
            "engine": "qlib",
            "symbol": safe_symbol,
            "qlib_symbol": instrument,
            "provider_uri": str(provider_uri),
            "message": f"Qlib 读取失败：{exc}",
            "rows": [],
            "metrics": {},
        }

    if frame is None or frame.empty:
        return {
            "ok": False,
            "engine": "qlib",
            "symbol": safe_symbol,
            "qlib_symbol": instrument,
            "provider_uri": str(provider_uri),
            "message": "Qlib 数据可访问，但当前标的没有返回日线记录。",
            "rows": [],
            "metrics": {},
        }

    frame = frame.reset_index()
    rename_map = {
        "$open": "open",
        "$high": "high",
        "$low": "low",
        "$close": "close",
        "$volume": "volume",
    }
    frame = frame.rename(columns=rename_map)
    frame = frame.dropna(subset=["close"]).copy()
    frame["datetime"] = pd.to_datetime(frame["datetime"], errors="coerce")
    frame = frame.dropna(subset=["datetime"]).sort_values("datetime").tail(max(rows, 60))

    close = pd.to_numeric(frame["close"], errors="coerce")
    volume = pd.to_numeric(frame.get("volume"), errors="coerce")
    latest = frame.iloc[-1]
    volume_ma20 = volume.rolling(20).mean()
    volatility20 = close.pct_change().rolling(20).std() * math.sqrt(252) * 100
    row_items = []
    for _, row in frame.tail(min(rows, len(frame))).iterrows():
        row_items.append(
            {
                "date": row["datetime"].strftime("%Y-%m-%d"),
                "open": _clean(row.get("open"), 4),
                "high": _clean(row.get("high"), 4),
                "low": _clean(row.get("low"), 4),
                "close": _clean(row.get("close"), 4),
                "volume": _clean(row.get("volume"), 0),
            }
        )

    return {
        "ok": True,
        "engine": "qlib",
        "symbol": safe_symbol,
        "qlib_symbol": instrument,
        "provider_uri": str(provider_uri),
        "region": region,
        "latest": {
            "date": latest["datetime"].strftime("%Y-%m-%d"),
            "open": _clean(latest.get("open"), 4),
            "high": _clean(latest.get("high"), 4),
            "low": _clean(latest.get("low"), 4),
            "close": _clean(latest.get("close"), 4),
            "volume": _clean(latest.get("volume"), 0),
        },
        "metrics": {
            "return_5": _clean(close.pct_change(5).iloc[-1] * 100, 2),
            "return_20": _clean(close.pct_change(20).iloc[-1] * 100, 2),
            "volatility_20": _clean(volatility20.iloc[-1], 2),
            "volume_ratio_20": _clean(volume.iloc[-1] / volume_ma20.iloc[-1], 2) if _clean(volume_ma20.iloc[-1]) else None,
            "data_points": int(len(frame)),
        },
        "rows": row_items,
        "message": "Qlib 本地 cn_data 已读取。",
    }
