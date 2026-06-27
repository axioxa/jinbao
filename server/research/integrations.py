from __future__ import annotations

import os
from importlib.util import find_spec
from pathlib import Path
from shutil import which
from typing import Any


HERMES_AGENT_REPO_URL = "https://github.com/NousResearch/hermes-agent"
HERMES_AGENT_DOCS_URL = "https://hermes-agent.nousresearch.com/docs/"
HERMES_AGENT_INSTALL_WINDOWS = "iex (irm https://hermes-agent.nousresearch.com/install.ps1)"
HERMES_AGENT_INSTALL_UNIX = "curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash"

INTEGRATIONS = {
    "hermes": {
        "label": "Hermes Agent",
        "purpose": "NousResearch/hermes-agent 智能体与调度中枢",
        "package": None,
    },
    "qlib": {
        "label": "Qlib",
        "purpose": "AI 量化研究与因子实验",
        "package": "qlib",
    },
    "vectorbt": {
        "label": "vectorbt",
        "purpose": "参数化策略回测",
        "package": "vectorbt",
    },
    "quantstats": {
        "label": "QuantStats",
        "purpose": "收益、回撤与绩效报告",
        "package": "quantstats",
    },
    "openbb": {
        "label": "OpenBB",
        "purpose": "多资产数据与投研数据源",
        "package": "openbb",
    },
    "ta": {
        "label": "ta",
        "purpose": "技术指标计算",
        "package": "ta",
    },
    "talib": {
        "label": "TA-Lib",
        "purpose": "经典技术指标库",
        "package": "talib",
    },
}


def hermes_cli_path() -> str:
    found = which("hermes")
    if found:
        return found

    candidates: list[Path] = []
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        candidates.extend(
            [
                Path(local_app_data) / "hermes" / "hermes-agent" / "venv" / "Scripts" / "hermes.exe",
                Path(local_app_data) / "hermes" / "bin" / "hermes.exe",
                Path(local_app_data) / "hermes" / "hermes.exe",
            ]
        )

    home = Path.home()
    candidates.extend(
        [
            home / ".hermes" / "bin" / "hermes",
            home / ".local" / "bin" / "hermes",
        ]
    )

    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return ""


def package_available(package: str | None) -> bool:
    if not package:
        return True
    return find_spec(package) is not None


def research_capabilities(config: dict[str, Any]) -> dict[str, Any]:
    qlib_config = config.get("qlib", {})
    hermes_config = config.get("hermes", {})
    agent_config = hermes_config.get("agent", {})
    hermes_path = hermes_cli_path()
    provider_uri = Path(str(qlib_config.get("provider_uri") or "")).expanduser()
    items = []
    for key, meta in INTEGRATIONS.items():
        available = bool(hermes_path) if key == "hermes" else package_available(meta["package"])
        if key == "qlib":
            enabled = bool(qlib_config.get("enabled")) or (available and provider_uri.exists())
        elif key == "hermes":
            enabled = bool(config.get(key, {}).get("enabled"))
        else:
            enabled = available
        detail = ""
        if key == "qlib":
            detail = "数据目录存在" if provider_uri.exists() else "数据目录未检测到"
        elif key == "hermes":
            if not enabled:
                detail = "未启用"
            elif available:
                detail = "Hermes Agent CLI 已检测"
            else:
                detail = "Hermes Agent CLI 未检测"
        elif available:
            detail = "Python 包可用"
        else:
            detail = "Python 包未安装"
        items.append(
            {
                "key": key,
                "label": agent_config.get("name") if key == "hermes" else meta["label"],
                "purpose": agent_config.get("system_role") if key == "hermes" else meta["purpose"],
                "available": available,
                "enabled": enabled,
                "detail": detail,
                "repo_url": agent_config.get("repo_url", HERMES_AGENT_REPO_URL) if key == "hermes" else None,
                "docs_url": agent_config.get("docs_url", HERMES_AGENT_DOCS_URL) if key == "hermes" else None,
            }
        )
    return {
        "items": items,
        "hermes": {
            "enabled": bool(hermes_config.get("enabled")),
            "available": bool(hermes_path),
            "cli_path": hermes_path,
            "agent": agent_config,
            "repo_url": agent_config.get("repo_url", HERMES_AGENT_REPO_URL),
            "docs_url": agent_config.get("docs_url", HERMES_AGENT_DOCS_URL),
            "install_command_windows": agent_config.get("install_command_windows", HERMES_AGENT_INSTALL_WINDOWS),
            "install_command_unix": agent_config.get("install_command_unix", HERMES_AGENT_INSTALL_UNIX),
            "setup_command": agent_config.get("setup_command", "hermes setup --portal"),
            "gateway_command": agent_config.get("gateway_command", "hermes gateway"),
        },
        "qlib": {
            "enabled": bool(qlib_config.get("enabled")) or (package_available("qlib") and provider_uri.exists()),
            "available": package_available("qlib"),
            "provider_uri": str(provider_uri),
            "provider_exists": provider_uri.exists(),
            "region": qlib_config.get("region"),
            "market": qlib_config.get("market"),
            "benchmark": qlib_config.get("benchmark"),
            "experiment_name": qlib_config.get("experiment_name"),
            "model_name": qlib_config.get("model_name"),
            "task_template": qlib_config.get("task_template"),
        },
    }
