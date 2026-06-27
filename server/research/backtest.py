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


def max_drawdown(equity: pd.Series) -> float:
    if equity.empty:
        return 0.0
    peak = equity.cummax()
    drawdown = equity / peak - 1
    return clean(drawdown.min() * 100, 2)


def trade_count(position: pd.Series) -> int:
    return int(position.diff().abs().fillna(0).sum() / 2)


def apply_vectorbt_backtest(
    close: pd.Series,
    position: pd.Series,
    initial_cash: float,
    fee_rate: float,
    slippage_rate: float,
) -> tuple[pd.Series, pd.Series, str]:
    import vectorbt as vbt

    indexed_close = close.astype(float).copy()
    indexed_close.index = pd.RangeIndex(len(indexed_close))
    indexed_position = position.reindex(close.index).fillna(0).astype(float)
    indexed_position.index = indexed_close.index
    position_delta = indexed_position.diff().fillna(indexed_position)
    entries = position_delta > 0
    exits = position_delta < 0
    portfolio = vbt.Portfolio.from_signals(
        indexed_close,
        entries,
        exits,
        init_cash=initial_cash,
        fees=fee_rate,
        slippage=slippage_rate,
        freq="1D",
    )
    equity = portfolio.value()
    equity.index = close.index
    strategy_returns = equity.pct_change().fillna(0)
    return equity, strategy_returns, "vectorbt"


def internal_backtest_series(
    close: pd.Series,
    position: pd.Series,
    initial_cash: float,
    fee_rate: float,
    slippage_rate: float,
) -> tuple[pd.Series, pd.Series, str]:
    returns = close.pct_change().fillna(0)
    shifted_position = position.shift(1).fillna(0)
    turnover = position.diff().abs().fillna(0)
    cost = turnover * (fee_rate + slippage_rate)
    strategy_returns = shifted_position * returns - cost
    equity = (1 + strategy_returns).cumprod() * initial_cash
    return equity, strategy_returns, "internal"


def quantstats_metrics(strategy_returns: pd.Series, frame: pd.DataFrame) -> tuple[dict[str, float], str]:
    try:
        import quantstats as qs

        returns = strategy_returns.fillna(0).astype(float)
        if not isinstance(returns.index, pd.DatetimeIndex):
            time_values = pd.to_numeric(frame.get("time"), errors="coerce")
            if len(time_values) == len(returns) and time_values.notna().any():
                index = pd.to_datetime(time_values, unit="s", errors="coerce")
            else:
                index = pd.date_range(end=pd.Timestamp.today().normalize(), periods=len(returns), freq="B")
            if index.isna().any():
                index = pd.date_range(end=pd.Timestamp.today().normalize(), periods=len(returns), freq="B")
            returns = pd.Series(returns.to_numpy(), index=index)
        return (
            {
                "cagr": clean(qs.stats.cagr(returns) * 100, 2),
                "sortino": clean(qs.stats.sortino(returns), 2),
                "calmar": clean(qs.stats.calmar(returns), 2),
                "volatility": clean(qs.stats.volatility(returns) * 100, 2),
            },
            "quantstats",
        )
    except Exception:
        return {}, "internal"


def build_position(frame: pd.DataFrame, strategy: dict[str, Any], config: dict[str, Any]) -> tuple[pd.Series, str]:
    strategy_type = str(strategy.get("type") or config.get("backtest", {}).get("default_strategy") or "ma_cross")
    indicators = compute_indicators(frame.to_dict("records"), config)["frame"]
    close = indicators["close"]

    if strategy_type == "rsi_reversion":
        lower = float(strategy.get("lower", 35))
        upper = float(strategy.get("upper", 65))
        raw = pd.Series(index=indicators.index, dtype=float)
        raw[indicators["rsi"] <= lower] = 1
        raw[indicators["rsi"] >= upper] = 0
        position = raw.ffill().fillna(0)
        return position, f"RSI<{lower:g} 买入，RSI>{upper:g} 退出"

    if strategy_type == "macd_trend":
        ma20 = indicators.get("ma_20")
        trend_filter = close > ma20 if ma20 is not None else True
        position = ((indicators["macd"] > indicators["macd_signal"]) & trend_filter).astype(float)
        return position, "MACD 位于信号线上方且价格站上 MA20"

    if strategy_type == "boll_breakout":
        volume_filter = indicators["volume_ratio"].fillna(0) >= float(strategy.get("volume_ratio", 1.2))
        position = ((close > indicators["boll_upper"]) & volume_filter).astype(float)
        return position, "价格突破布林上轨且成交量放大"

    fast = int(strategy.get("fast", 5))
    slow = int(strategy.get("slow", 20))
    fast_col = f"ma_{fast}"
    slow_col = f"ma_{slow}"
    if fast_col not in indicators.columns or slow_col not in indicators.columns:
        fast_col = "ma_5"
        slow_col = "ma_20"
    position = (indicators[fast_col] > indicators[slow_col]).astype(float)
    return position, f"MA{fast} 上穿/保持 MA{slow} 持有"


def run_backtest(
    symbol: str,
    history: list[dict[str, Any]],
    strategy: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    frame = history_to_frame(history)
    if len(frame) < 40:
        return {
            "symbol": symbol,
            "ok": False,
            "message": "历史数据不足，至少需要 40 根 K 线。",
            "metrics": {},
            "equity_curve": [],
        }

    frame = frame.tail(int(config.get("data", {}).get("lookback_bars", 260))).reset_index(drop=True)
    backtest_config = config.get("backtest", {})
    fee_rate = float(backtest_config.get("fee_rate", 0.0003))
    slippage_rate = float(backtest_config.get("slippage_rate", 0.0005))
    initial_cash = float(backtest_config.get("initial_cash", 100000))

    position, rule_text = build_position(frame, strategy, config)
    close = frame["close"]
    returns = close.pct_change().fillna(0)
    try:
        equity, strategy_returns, engine = apply_vectorbt_backtest(
            close,
            position,
            initial_cash,
            fee_rate,
            slippage_rate,
        )
    except Exception:
        equity, strategy_returns, engine = internal_backtest_series(
            close,
            position,
            initial_cash,
            fee_rate,
            slippage_rate,
        )
    benchmark_equity = (1 + returns).cumprod() * initial_cash

    trade_returns = strategy_returns[position.shift(1).fillna(0) > 0]
    daily_std = strategy_returns.std()
    sharpe = (strategy_returns.mean() / daily_std * math.sqrt(252)) if daily_std and math.isfinite(daily_std) else 0
    wins = trade_returns[trade_returns > 0]
    losses = trade_returns[trade_returns < 0]
    win_rate = len(wins) / len(trade_returns) * 100 if len(trade_returns) else 0
    profit_factor = abs(wins.sum() / losses.sum()) if len(losses) and losses.sum() else 0
    total_return = equity.iloc[-1] / initial_cash - 1
    benchmark_return = benchmark_equity.iloc[-1] / initial_cash - 1
    performance_metrics, analytics_engine = quantstats_metrics(strategy_returns, frame)

    curve = []
    for index, row in frame.tail(90).iterrows():
        curve.append(
            {
                "time": row.get("time"),
                "close": clean(row.get("close"), 3),
                "equity": clean(equity.iloc[index], 2),
                "benchmark": clean(benchmark_equity.iloc[index], 2),
                "position": int(position.iloc[index]),
            }
        )

    last_signal = "持有" if position.iloc[-1] > 0 else "空仓观察"
    return {
        "symbol": symbol,
        "ok": True,
        "engine": engine,
        "analytics_engine": analytics_engine,
        "strategy": {
            "type": str(strategy.get("type") or config.get("backtest", {}).get("default_strategy") or "ma_cross"),
            "rule": rule_text,
        },
        "metrics": {
            "initial_cash": clean(initial_cash, 2),
            "final_equity": clean(equity.iloc[-1], 2),
            "total_return": clean(total_return * 100, 2),
            "benchmark_return": clean(benchmark_return * 100, 2),
            "excess_return": clean((total_return - benchmark_return) * 100, 2),
            "max_drawdown": max_drawdown(equity),
            "sharpe": clean(sharpe, 2),
            "win_rate": clean(win_rate, 2),
            "profit_factor": clean(profit_factor, 2),
            "trade_count": trade_count(position),
            "exposure": clean(position.mean() * 100, 2),
            "last_signal": last_signal,
            **performance_metrics,
        },
        "equity_curve": curve,
        "data_points": len(frame),
        "message": "回测使用收盘价信号与下一根 K 线收益，已扣除配置中的手续费和滑点。",
    }
