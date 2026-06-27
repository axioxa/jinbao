from __future__ import annotations

from importlib.util import find_spec
from pathlib import Path
from typing import Any


INTEGRATIONS = {
    "hermes": {
        "label": "Hermes",
        "purpose": "AI 研究助理与调度中枢",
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


def package_available(package: str | None) -> bool:
    if not package:
        return True
    return find_spec(package) is not None


def research_capabilities(config: dict[str, Any]) -> dict[str, Any]:
    qlib_config = config.get("qlib", {})
    provider_uri = Path(str(qlib_config.get("provider_uri") or "")).expanduser()
    items = []
    for key, meta in INTEGRATIONS.items():
        available = package_available(meta["package"])
        enabled = bool(config.get(key, {}).get("enabled")) if key in {"hermes", "qlib"} else available
        detail = ""
        if key == "qlib":
            detail = "数据目录存在" if provider_uri.exists() else "数据目录未检测到"
        elif key == "hermes":
            detail = "已配置调度任务" if enabled else "未启用"
        elif available:
            detail = "Python 包可用"
        else:
            detail = "Python 包未安装"
        items.append(
            {
                "key": key,
                "label": meta["label"],
                "purpose": meta["purpose"],
                "available": available,
                "enabled": enabled,
                "detail": detail,
            }
        )
    return {
        "items": items,
        "qlib": {
            "enabled": bool(qlib_config.get("enabled")),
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

