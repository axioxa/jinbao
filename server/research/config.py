from __future__ import annotations

from copy import deepcopy
from typing import Any


DEFAULT_RESEARCH_CONFIG: dict[str, Any] = {
    "data": {
        "primary_source": "current",
        "market_region": "cn",
        "benchmark": "000300",
        "symbols": [],
        "history_period": "day",
        "lookback_bars": 260,
    },
    "indicators": {
        "ma_windows": [5, 10, 20, 60],
        "rsi_window": 14,
        "macd_fast": 12,
        "macd_slow": 26,
        "macd_signal": 9,
        "boll_window": 20,
        "boll_std": 2.0,
        "atr_window": 14,
        "volume_window": 20,
    },
    "backtest": {
        "initial_cash": 100000,
        "fee_rate": 0.0003,
        "slippage_rate": 0.0005,
        "default_strategy": "ma_cross",
    },
    "hermes": {
        "enabled": True,
        "agent": {
            "name": "Hermes Agent",
            "source": "NousResearch/hermes-agent",
            "repo_url": "https://github.com/NousResearch/hermes-agent",
            "docs_url": "https://hermes-agent.nousresearch.com/docs/",
            "cli_command": "hermes",
            "install_command_windows": "iex (irm https://hermes-agent.nousresearch.com/install.ps1)",
            "install_command_unix": "curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash",
            "setup_command": "hermes setup --portal",
            "gateway_command": "hermes gateway",
            "api_provider": "OpenAI Compatible",
            "api_base_url": "https://api.sublyx.org",
            "api_key_env": "STOCK_LOBSTER_AI_API_KEY",
            "model": "gpt-5.4-mini",
            "default_mode": "ask",
            "system_role": "进宝股票研究助理，负责行情分析、盯盘任务、结构化简报和风险提示。",
            "use_cli_runtime": False,
        },
        "channels": ["browser"],
        "tasks": [
            {"id": "pre_market", "name": "盘前简报", "time": "09:00", "enabled": True},
            {"id": "morning_scan", "name": "早盘异动", "time": "10:30", "enabled": True},
            {"id": "late_session", "name": "尾盘观察", "time": "14:30", "enabled": True},
            {"id": "post_market", "name": "收盘复盘", "time": "15:30", "enabled": True},
            {"id": "weekly_review", "name": "周复盘", "time": "18:00", "weekday": "friday", "enabled": True},
        ],
    },
    "qlib": {
        "enabled": True,
        "provider_uri": "~/.qlib/qlib_data/cn_data",
        "region": "cn",
        "market": "csi300",
        "benchmark": "SH000300",
        "experiment_name": "jinbao_technical_research",
        "model_name": "LightGBM",
        "task_template": "alpha158",
    },
    "ai": {
        "language": "zh-CN",
        "risk_disclaimer": True,
        "max_symbols_per_brief": 12,
    },
}


def deep_merge(defaults: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(defaults)
    for key, value in (updates or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def as_int(value: Any, default: int, minimum: int | None = None, maximum: int | None = None) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    if minimum is not None:
        number = max(minimum, number)
    if maximum is not None:
        number = min(maximum, number)
    return number


def as_float(value: Any, default: float, minimum: float | None = None, maximum: float | None = None) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = default
    if minimum is not None:
        number = max(minimum, number)
    if maximum is not None:
        number = min(maximum, number)
    return number


def normalize_symbols(value: Any) -> list[str]:
    if isinstance(value, str):
        raw_items = value.replace("，", ",").replace("\n", ",").split(",")
    elif isinstance(value, list):
        raw_items = value
    else:
        raw_items = []

    symbols: list[str] = []
    seen: set[str] = set()
    for item in raw_items[:80]:
        symbol = "".join(ch for ch in str(item) if ch.isdigit())[:6]
        if len(symbol) != 6 or symbol in seen:
            continue
        seen.add(symbol)
        symbols.append(symbol)
    return symbols


def normalize_ma_windows(value: Any) -> list[int]:
    if isinstance(value, str):
        raw_items = value.replace("，", ",").split(",")
    elif isinstance(value, list):
        raw_items = value
    else:
        raw_items = DEFAULT_RESEARCH_CONFIG["indicators"]["ma_windows"]

    windows: list[int] = []
    for item in raw_items:
        window = as_int(item, 0, 2, 250)
        if window and window not in windows:
            windows.append(window)
    return sorted(windows)[:8] or DEFAULT_RESEARCH_CONFIG["indicators"]["ma_windows"]


def normalize_channels(value: Any) -> list[str]:
    allowed = {"browser", "email", "wechat", "sms"}
    if isinstance(value, str):
        raw_items = value.replace("，", ",").split(",")
    elif isinstance(value, list):
        raw_items = value
    else:
        raw_items = ["browser"]
    channels = [str(item) for item in raw_items if str(item) in allowed]
    return channels or ["browser"]


def normalize_research_config(value: dict[str, Any] | None) -> dict[str, Any]:
    config = deep_merge(DEFAULT_RESEARCH_CONFIG, value or {})

    data = config["data"]
    data["primary_source"] = str(data.get("primary_source") or "current")
    if data["primary_source"] not in {"current", "akshare", "openbb"}:
        data["primary_source"] = "current"
    data["market_region"] = str(data.get("market_region") or "cn")
    data["benchmark"] = str(data.get("benchmark") or "000300")[:24]
    data["symbols"] = normalize_symbols(data.get("symbols"))
    data["history_period"] = str(data.get("history_period") or "day")
    data["lookback_bars"] = as_int(data.get("lookback_bars"), 260, 80, 1200)

    indicators = config["indicators"]
    indicators["ma_windows"] = normalize_ma_windows(indicators.get("ma_windows"))
    indicators["rsi_window"] = as_int(indicators.get("rsi_window"), 14, 3, 80)
    indicators["macd_fast"] = as_int(indicators.get("macd_fast"), 12, 3, 80)
    indicators["macd_slow"] = as_int(indicators.get("macd_slow"), 26, 4, 160)
    indicators["macd_signal"] = as_int(indicators.get("macd_signal"), 9, 2, 80)
    if indicators["macd_fast"] >= indicators["macd_slow"]:
        indicators["macd_fast"] = 12
        indicators["macd_slow"] = 26
    indicators["boll_window"] = as_int(indicators.get("boll_window"), 20, 5, 120)
    indicators["boll_std"] = as_float(indicators.get("boll_std"), 2.0, 0.5, 4.0)
    indicators["atr_window"] = as_int(indicators.get("atr_window"), 14, 3, 80)
    indicators["volume_window"] = as_int(indicators.get("volume_window"), 20, 3, 120)

    backtest = config["backtest"]
    backtest["initial_cash"] = as_float(backtest.get("initial_cash"), 100000, 1000, 100000000)
    backtest["fee_rate"] = as_float(backtest.get("fee_rate"), 0.0003, 0.0, 0.02)
    backtest["slippage_rate"] = as_float(backtest.get("slippage_rate"), 0.0005, 0.0, 0.02)
    if backtest.get("default_strategy") not in {
        "ma_cross",
        "rsi_reversion",
        "macd_trend",
        "boll_breakout",
    }:
        backtest["default_strategy"] = "ma_cross"

    hermes = config["hermes"]
    hermes["enabled"] = bool(hermes.get("enabled"))
    agent_defaults = DEFAULT_RESEARCH_CONFIG["hermes"]["agent"]
    agent = hermes.get("agent") if isinstance(hermes.get("agent"), dict) else {}
    hermes["agent"] = {
        "name": str(agent.get("name") or agent_defaults["name"])[:48],
        "source": str(agent.get("source") or agent_defaults["source"])[:80],
        "repo_url": str(agent.get("repo_url") or agent_defaults["repo_url"])[:240],
        "docs_url": str(agent.get("docs_url") or agent_defaults["docs_url"])[:240],
        "cli_command": str(agent.get("cli_command") or agent_defaults["cli_command"])[:64],
        "install_command_windows": str(
            agent.get("install_command_windows") or agent_defaults["install_command_windows"]
        )[:240],
        "install_command_unix": str(agent.get("install_command_unix") or agent_defaults["install_command_unix"])[:240],
        "setup_command": str(agent.get("setup_command") or agent_defaults["setup_command"])[:160],
        "gateway_command": str(agent.get("gateway_command") or agent_defaults["gateway_command"])[:160],
        "api_provider": str(agent.get("api_provider") or agent_defaults["api_provider"])[:64],
        "api_base_url": str(agent.get("api_base_url") or agent_defaults["api_base_url"])[:240],
        "api_key_env": str(agent.get("api_key_env") or agent_defaults["api_key_env"])[:80],
        "model": str(agent.get("model") or agent_defaults["model"])[:96],
        "default_mode": str(agent.get("default_mode") or agent_defaults["default_mode"])[:24],
        "system_role": str(agent.get("system_role") or agent_defaults["system_role"])[:360],
        "use_cli_runtime": bool(agent.get("use_cli_runtime", agent_defaults["use_cli_runtime"])),
    }
    if hermes["agent"]["default_mode"] not in {"ask", "analyze", "watch", "brief"}:
        hermes["agent"]["default_mode"] = agent_defaults["default_mode"]
    hermes["channels"] = normalize_channels(hermes.get("channels"))
    normalized_tasks = []
    for task in hermes.get("tasks") if isinstance(hermes.get("tasks"), list) else []:
        if not isinstance(task, dict):
            continue
        task_id = str(task.get("id") or "")[:40]
        name = str(task.get("name") or task_id or "研究任务")[:32]
        time_text = str(task.get("time") or "09:00")[:5]
        normalized_tasks.append(
            {
                "id": task_id or f"task_{len(normalized_tasks) + 1}",
                "name": name,
                "time": time_text,
                "weekday": str(task.get("weekday") or ""),
                "enabled": bool(task.get("enabled", True)),
            }
        )
    hermes["tasks"] = normalized_tasks or DEFAULT_RESEARCH_CONFIG["hermes"]["tasks"]

    qlib = config["qlib"]
    qlib["enabled"] = bool(qlib.get("enabled"))
    qlib["provider_uri"] = str(qlib.get("provider_uri") or DEFAULT_RESEARCH_CONFIG["qlib"]["provider_uri"])[:240]
    qlib["region"] = str(qlib.get("region") or "cn")[:16]
    qlib["market"] = str(qlib.get("market") or "csi300")[:48]
    qlib["benchmark"] = str(qlib.get("benchmark") or "SH000300")[:48]
    qlib["experiment_name"] = str(qlib.get("experiment_name") or "jinbao_technical_research")[:80]
    qlib["model_name"] = str(qlib.get("model_name") or "LightGBM")[:48]
    qlib["task_template"] = str(qlib.get("task_template") or "alpha158")[:48]

    ai = config["ai"]
    ai["language"] = str(ai.get("language") or "zh-CN")[:16]
    ai["risk_disclaimer"] = bool(ai.get("risk_disclaimer", True))
    ai["max_symbols_per_brief"] = as_int(ai.get("max_symbols_per_brief"), 12, 3, 50)

    return config
