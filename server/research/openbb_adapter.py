from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from typing import Any


def openbb_status() -> dict[str, Any]:
    try:
        package_version = version("openbb")
    except PackageNotFoundError:
        package_version = ""

    try:
        from openbb import obb
    except Exception as exc:
        return {
            "ok": False,
            "engine": "openbb",
            "version": package_version,
            "message": f"OpenBB SDK 导入失败：{exc}",
            "features": [],
        }

    feature_names = ["equity", "index", "etf", "economy", "news", "user"]
    features = [name for name in feature_names if hasattr(obb, name)]
    return {
        "ok": True,
        "engine": "openbb",
        "version": package_version,
        "message": "OpenBB SDK 已接入，可作为多资产与投研数据源扩展入口。",
        "features": features,
    }
