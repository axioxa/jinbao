from __future__ import annotations

import json
import math
import os
from datetime import datetime
from typing import Any
from urllib import error as url_error
from urllib import request as url_request


def as_float(value: Any, default: float | None = None) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return number


def round_value(value: Any, digits: int = 2) -> float | None:
    number = as_float(value)
    if number is None:
        return None
    return round(number, digits)


def percent_change(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None or previous == 0:
        return None
    return round((current / previous - 1) * 100, 2)


def compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def extract_json_object(text: str) -> dict[str, Any] | None:
    content = str(text or "").strip()
    if not content:
        return None
    try:
        parsed = json.loads(content)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass

    start = content.find("{")
    end = content.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        parsed = json.loads(content[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def normalize_text(value: Any, limit: int = 320) -> str:
    text = str(value or "").strip()
    return text[:limit] if text else ""


def normalize_list(value: Any, limit: int = 5) -> list[Any]:
    if isinstance(value, list):
        return value[:limit]
    if value:
        return [value]
    return []


def normalize_string_list(value: Any, limit: int = 5) -> list[str]:
    return [normalize_text(item, 180) for item in normalize_list(value, limit) if normalize_text(item, 180)]


def normalize_dict_list(value: Any, fallback_key: str, limit: int = 5) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for item in normalize_list(value, limit):
        if isinstance(item, dict):
            normalized = {
                key: normalize_text(item.get(key), 180)
                for key in ("title", "detail", "label", "threshold", "meaning")
                if normalize_text(item.get(key), 180)
            }
            if normalized:
                items.append(normalized)
        else:
            text = normalize_text(item, 180)
            if text:
                items.append({fallback_key: text})
    return items


def moving_average(values: list[float], window: int) -> float | None:
    if len(values) < window:
        return None
    return sum(values[-window:]) / window


def recent_rows(history: list[dict[str, Any]], limit: int = 12) -> list[dict[str, Any]]:
    rows = []
    for item in history[-limit:]:
        rows.append(
            {
                "time": item.get("time"),
                "open": round_value(item.get("open")),
                "high": round_value(item.get("high")),
                "low": round_value(item.get("low")),
                "close": round_value(item.get("close")),
                "volume": round_value(item.get("volume"), 0),
            }
        )
    return rows


def candle_shape(row: dict[str, Any]) -> dict[str, float | None]:
    open_price = as_float(row.get("open"))
    high = as_float(row.get("high"))
    low = as_float(row.get("low"))
    close = as_float(row.get("close"))
    if None in (open_price, high, low, close):
        return {"range_pct": None, "body_pct": None, "upper_shadow_pct": None, "lower_shadow_pct": None}
    assert open_price is not None and high is not None and low is not None and close is not None
    base = close or open_price or 1
    full_range = max(high - low, 0)
    body = abs(close - open_price)
    upper_shadow = max(high - max(open_price, close), 0)
    lower_shadow = max(min(open_price, close) - low, 0)
    return {
        "range_pct": round(full_range / base * 100, 2),
        "body_pct": round(body / base * 100, 2),
        "upper_shadow_pct": round(upper_shadow / base * 100, 2),
        "lower_shadow_pct": round(lower_shadow / base * 100, 2),
    }


def add_evidence(items: list[dict[str, str]], title: str, detail: str) -> None:
    items.append({"title": title, "detail": detail})


def build_price_volume_evidence(
    symbol: str,
    quote: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    clean_history = [
        item
        for item in history
        if as_float(item.get("close")) is not None and as_float(item.get("volume"), 0) is not None
    ]
    closes = [as_float(item.get("close"), 0) or 0 for item in clean_history]
    highs = [as_float(item.get("high"), 0) or 0 for item in clean_history]
    lows = [as_float(item.get("low"), 0) or 0 for item in clean_history]
    volumes = [as_float(item.get("volume"), 0) or 0 for item in clean_history]
    latest = clean_history[-1] if clean_history else {}
    previous = clean_history[-2] if len(clean_history) >= 2 else {}
    price = round_value(latest.get("close") or quote.get("price"))
    previous_close = as_float(previous.get("close"))
    change_percent = round_value(quote.get("change_percent"))
    if change_percent is None:
        change_percent = percent_change(as_float(latest.get("close")), previous_close)

    ma5 = moving_average(closes, 5)
    ma20 = moving_average(closes, 20)
    ma60 = moving_average(closes, 60)
    volume_ma5 = moving_average(volumes, 5)
    volume_ma20 = moving_average(volumes, 20)
    latest_volume = as_float(latest.get("volume"), 0) or 0
    volume_ratio = round(latest_volume / volume_ma20, 2) if volume_ma20 else round_value(quote.get("volume_ratio"))
    return_5 = percent_change(closes[-1], closes[-6]) if len(closes) >= 6 else None
    return_20 = percent_change(closes[-1], closes[-21]) if len(closes) >= 21 else None
    support_20 = min(lows[-20:]) if len(lows) >= 20 else (min(lows) if lows else None)
    resistance_20 = max(highs[-20:]) if len(highs) >= 20 else (max(highs) if highs else None)
    latest_low = as_float(latest.get("low"))
    latest_high = as_float(latest.get("high"))
    drawdown_20 = percent_change(closes[-1], resistance_20) if closes and resistance_20 else None
    shape = candle_shape(latest)

    evidence: list[dict[str, str]] = []
    if return_20 is not None:
        direction = "累计上涨" if return_20 >= 0 else "累计下跌"
        add_evidence(evidence, "20日位置", f"近20个交易日{direction} {abs(return_20):.2f}%，当前位置决定场内筹码心态。")
    if return_20 is not None and return_20 >= 25 and drawdown_20 is not None and drawdown_20 <= -10:
        add_evidence(evidence, "高位回撤", f"从20日高点回落 {abs(drawdown_20):.2f}%，说明追高资金已经开始承压。")
    if return_5 is not None:
        direction = "走强" if return_5 >= 0 else "走弱"
        add_evidence(evidence, "5日节奏", f"近5日{direction} {abs(return_5):.2f}%，短线情绪偏{'亢奋' if return_5 >= 8 else '承压' if return_5 <= -8 else '摇摆'}。")
    if volume_ratio is not None:
        if volume_ratio >= 1.6:
            add_evidence(evidence, "量能显著放大", f"最新成交量约为20日均量 {volume_ratio:.2f} 倍，说明分歧或资金动作明显。")
        elif volume_ratio <= 0.7:
            add_evidence(evidence, "量能收缩", f"最新成交量约为20日均量 {volume_ratio:.2f} 倍，说明追涨/杀跌意愿暂时不足。")
    if change_percent is not None and volume_ratio is not None:
        if change_percent <= -7 and volume_ratio >= 1.2:
            add_evidence(evidence, "放量大跌", "价格大幅回落且量能放大，筹码松动和恐慌释放都需要警惕。")
        elif change_percent >= 7 and volume_ratio >= 1.2:
            add_evidence(evidence, "放量强攻", "价格大幅上攻且量能配合，资金有制造进攻预期的动作。")
        elif change_percent < 0 and volume_ratio <= 0.8:
            add_evidence(evidence, "缩量下跌", "价格下跌但量能收缩，更像观望或轻度洗盘，暂未见极端抛压。")
    if change_percent is not None and change_percent <= -5 and shape.get("body_pct") and shape["body_pct"] >= 5:
        add_evidence(evidence, "实体大阴", f"最新K线实体约 {shape['body_pct']:.2f}%，说明盘中承接被持续压制。")
    if shape.get("upper_shadow_pct") and shape["upper_shadow_pct"] >= 3:
        add_evidence(evidence, "冲高回落", f"最新K线上影约 {shape['upper_shadow_pct']:.2f}%，上方抛压或诱多兑现明显。")
    if shape.get("lower_shadow_pct") and shape["lower_shadow_pct"] >= 3:
        add_evidence(evidence, "下探回收", f"最新K线下影约 {shape['lower_shadow_pct']:.2f}%，下方有承接或护盘痕迹。")
    if ma20 and price:
        if price >= ma20:
            add_evidence(evidence, "站在MA20上方", "价格仍在20日均线上方，趋势外观尚未彻底破坏。")
        else:
            add_evidence(evidence, "跌破MA20", "价格低于20日均线，趋势修复前资金会更谨慎。")
    if support_20 and resistance_20 and price:
        add_evidence(evidence, "关键区间", f"近20日支撑约 {support_20:.2f}，压力约 {resistance_20:.2f}。")

    stage = classify_stage(change_percent, return_5, return_20, volume_ratio, price, ma20, drawdown_20)
    local_intent = infer_local_intent(stage, change_percent, volume_ratio, drawdown_20, price, ma20)
    watch_points = build_watch_points(support_20, resistance_20, ma20, price, latest_low, stage)

    return {
        "symbol": symbol,
        "name": quote.get("name") or f"{symbol} 股票",
        "price": price,
        "change_percent": change_percent,
        "source": quote.get("source", "unknown"),
        "updated_at": quote.get("updated_at"),
        "stage": stage,
        "local_intent": local_intent,
        "evidence": evidence[:7],
        "watch_points": watch_points,
        "metrics": {
            "ma5": round_value(ma5),
            "ma20": round_value(ma20),
            "ma60": round_value(ma60),
            "volume": round_value(latest_volume, 0),
            "volume_ma5": round_value(volume_ma5, 0),
            "volume_ma20": round_value(volume_ma20, 0),
            "volume_ratio": round_value(volume_ratio),
            "return_5": return_5,
            "return_20": return_20,
            "drawdown_20": drawdown_20,
            "latest_low": round_value(latest_low),
            "latest_high": round_value(latest_high),
            "support_20": round_value(support_20),
            "resistance_20": round_value(resistance_20),
            **shape,
        },
        "recent_bars": recent_rows(clean_history, 12),
        "data_points": len(clean_history),
    }


def classify_stage(
    change_percent: float | None,
    return_5: float | None,
    return_20: float | None,
    volume_ratio: float | None,
    price: float | None,
    ma20: float | None,
    drawdown_20: float | None,
) -> str:
    if return_20 is not None and return_20 >= 25:
        if drawdown_20 is not None and drawdown_20 <= -10:
            return "高位强分歧"
        if change_percent is not None and change_percent <= -5:
            return "高位强分歧"
        return "高位加速后震荡"
    if return_5 is not None and return_5 <= -10:
        return "短线急跌释放"
    if price is not None and ma20 is not None and price < ma20:
        if volume_ratio is not None and volume_ratio <= 0.8:
            return "缩量跌破观察"
        return "破位承压"
    if return_20 is not None and abs(return_20) <= 8 and volume_ratio is not None and volume_ratio <= 0.9:
        return "箱体缩量整理"
    if return_5 is not None and return_5 >= 8 and volume_ratio is not None and volume_ratio >= 1.1:
        return "放量进攻"
    return "震荡观察"


def infer_local_intent(
    stage: str,
    change_percent: float | None,
    volume_ratio: float | None,
    drawdown_20: float | None,
    price: float | None,
    ma20: float | None,
) -> str:
    if stage == "高位强分歧":
        return "边拉边撤 / 测试承接"
    if stage == "高位加速后震荡":
        return "维持热度 / 等待接力"
    if stage == "短线急跌释放":
        return "恐慌释放 / 观察护盘"
    if stage == "缩量跌破观察":
        return "弱洗盘 / 等待修复"
    if stage == "破位承压":
        return "承接不足 / 降低预期"
    if stage == "箱体缩量整理":
        return "压缩波动 / 等方向选择"
    if stage == "放量进攻":
        return "试盘拉升 / 制造关注"
    if change_percent is not None and change_percent < 0 and volume_ratio is not None and volume_ratio < 0.8:
        return "缩量回踩 / 观望为主"
    if price is not None and ma20 is not None and price >= ma20 and (drawdown_20 or 0) > -5:
        return "趋势维持 / 观察接力"
    return "多空试探 / 人心未定"


def build_watch_points(
    support: float | None,
    resistance: float | None,
    ma20: float | None,
    price: float | None,
    latest_low: float | None = None,
    stage: str | None = None,
) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    if latest_low and stage in {"高位强分歧", "短线急跌释放"}:
        points.append(
            {
                "label": "守住最新大阴低点",
                "threshold": round(latest_low, 2),
                "meaning": "若再次跌破，说明反抽承接不足，追高盘容易继续止损。",
            }
        )
    if support:
        points.append(
            {
                "label": "跌破近20日支撑",
                "threshold": round(support, 2),
                "meaning": "若放量跌破，说明下方承接失败，恐慌盘可能扩大。",
            }
        )
    if ma20:
        relation = "重新站回MA20" if price and price < ma20 else "回踩MA20不破"
        points.append(
            {
                "label": relation,
                "threshold": round(ma20, 2),
                "meaning": "这是趋势修复和资金重新表态的关键观察线。",
            }
        )
    if resistance:
        points.append(
            {
                "label": "突破近20日压力",
                "threshold": round(resistance, 2),
                "meaning": "只有放量突破并站稳，才说明主动买盘重新占优。",
            }
        )
    return points[:4]


def local_intent_result(evidence: dict[str, Any], mode: str = "fallback") -> dict[str, Any]:
    stage = evidence.get("stage") or "震荡观察"
    intent = evidence.get("local_intent") or "多空试探"
    facts = evidence.get("evidence") or []
    first_fact = facts[0].get("detail") if facts else "行情证据不足，先观察量价是否共振。"
    main_force = f"盘面更像“{intent}”。{first_fact}"
    retail = "场内资金会根据关键位得失快速切换心态：反弹无量容易兑现，放量破位容易触发止损。"
    if stage in {"高位强分歧", "高位加速后震荡"}:
        retail = "低位筹码倾向兑现利润，追高资金等待反抽解套，场外资金会等更明确的放量确认。"
    elif stage in {"缩量跌破观察", "箱体缩量整理"}:
        retail = "持仓者多半犹豫观望，场外资金会等缩量止跌或重新放量站回关键均线。"
    elif stage in {"短线急跌释放", "破位承压"}:
        retail = "短线追高资金容易恐慌，反抽到套牢区时会出现解套卖压。"

    return {
        "phase": stage,
        "intent": intent,
        "confidence": "中" if evidence.get("data_points", 0) >= 40 else "低",
        "evidence": facts,
        "psychology": {
            "main_force": main_force,
            "retail": retail,
        },
        "watch_points": evidence.get("watch_points") or [],
        "risk_note": (
            "Hermes Agent 未返回有效推演，当前为本地量价规则兜底。"
            if mode == "fallback"
            else "这是基于量价行为的概率推演，不构成投资建议。"
        ),
    }


def hermes_runtime_config(config: dict[str, Any] | None = None) -> dict[str, Any]:
    hermes_config = (config or {}).get("hermes", {})
    agent_config = hermes_config.get("agent", {}) if isinstance(hermes_config.get("agent"), dict) else {}
    api_key_env = (
        os.getenv("HERMES_API_KEY_ENV")
        or os.getenv("HERMES_AGENT_API_KEY_ENV")
        or agent_config.get("api_key_env")
        or "STOCK_LOBSTER_AI_API_KEY"
    )
    api_base = (
        os.getenv("HERMES_GATEWAY_URL")
        or os.getenv("HERMES_API_BASE")
        or os.getenv("HERMES_AGENT_API_BASE")
        or agent_config.get("api_base_url")
        or "http://127.0.0.1:8642/v1"
    )
    api_key = (
        os.getenv("HERMES_GATEWAY_API_KEY")
        or os.getenv("HERMES_API_KEY")
        or os.getenv("HERMES_AGENT_API_KEY")
        or os.getenv(str(api_key_env))
        or ""
    )
    model = (
        os.getenv("HERMES_GATEWAY_MODEL")
        or os.getenv("HERMES_MODEL")
        or os.getenv("HERMES_AGENT_MODEL")
        or agent_config.get("model")
        or "hermes-agent"
    )
    normalized_api_base = str(api_base).rstrip("/")
    if not normalized_api_base.endswith("/v1") and "/v1/" not in normalized_api_base:
        normalized_api_base = f"{normalized_api_base}/v1"

    return {
        "api_base": normalized_api_base,
        "api_key": str(api_key),
        "api_key_env": str(api_key_env),
        "model": str(model),
        "timeout": as_float(os.getenv("HERMES_TIMEOUT_SECONDS"), 45) or 45,
        "system_role": agent_config.get("system_role")
        or "进宝股票研究助理，负责行情分析、盯盘任务、结构化简报和风险提示。",
    }


def build_hermes_prompt(evidence: dict[str, Any]) -> str:
    return (
        "你是A股盘面心理推演助手。请只依据输入的K线和成交量证据，"
        "推演主力可能意图、散户心理和后续观察条件。不要打分，不要给买卖指令，"
        "不要承诺收益，不要编造资金流、龙虎榜、公告或未提供的数据。"
        "必须输出JSON对象，字段如下："
        '{"phase":"盘面阶段","intent":"主力意图短句","confidence":"低|中|高",'
        '"evidence":[{"title":"证据标题","detail":"证据说明"}],'
        '"psychology":{"main_force":"主力心理推演","retail":"散户心理推演"},'
        '"watch_points":[{"label":"观察条件","threshold":0,"meaning":"含义"}],'
        '"risk_note":"风险提示"}。'
        "输入数据："
        f"{compact_json(evidence)}"
    )


def call_hermes_agent(evidence: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any] | None:
    hermes_config = (config or {}).get("hermes", {})
    if hermes_config and not hermes_config.get("enabled", True):
        return None

    runtime = hermes_runtime_config(config)
    if not runtime["api_key"]:
        return None

    prompt = build_hermes_prompt(evidence)
    payload = {
        "model": runtime["model"],
        "messages": [
            {
                "role": "system",
                "content": runtime["system_role"],
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.35,
    }
    request = url_request.Request(
        f"{runtime['api_base']}/chat/completions",
        data=compact_json(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {runtime['api_key']}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with url_request.urlopen(request, timeout=runtime["timeout"]) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (OSError, TimeoutError, url_error.URLError, json.JSONDecodeError):
        return None

    choices = result.get("choices") or []
    content = choices[0].get("message", {}).get("content", "") if choices else ""
    return extract_json_object(content)


def normalize_agent_result(raw: dict[str, Any] | None, evidence: dict[str, Any]) -> dict[str, Any]:
    fallback = local_intent_result(evidence)
    if not isinstance(raw, dict):
        return fallback

    psychology = raw.get("psychology") if isinstance(raw.get("psychology"), dict) else {}
    result = {
        "phase": normalize_text(raw.get("phase"), 40) or fallback["phase"],
        "intent": normalize_text(raw.get("intent"), 60) or fallback["intent"],
        "confidence": normalize_text(raw.get("confidence"), 8) or fallback["confidence"],
        "evidence": normalize_dict_list(raw.get("evidence"), "detail", 6) or fallback["evidence"],
        "psychology": {
            "main_force": normalize_text(psychology.get("main_force"), 360)
            or fallback["psychology"]["main_force"],
            "retail": normalize_text(psychology.get("retail"), 360) or fallback["psychology"]["retail"],
        },
        "watch_points": normalize_dict_list(raw.get("watch_points"), "meaning", 5) or fallback["watch_points"],
        "risk_note": normalize_text(raw.get("risk_note"), 220)
        or "这是基于量价行为的概率推演，不构成投资建议。",
    }
    if result["confidence"] not in {"低", "中", "高"}:
        result["confidence"] = fallback["confidence"]
    return result


def build_intent_item(
    symbol: str,
    quote: dict[str, Any],
    history: list[dict[str, Any]],
    config: dict[str, Any],
    use_hermes: bool = True,
) -> dict[str, Any]:
    evidence = build_price_volume_evidence(symbol, quote, history)
    runtime_config = hermes_runtime_config(config)
    agent_raw = call_hermes_agent(evidence, config) if use_hermes else None
    agent_result = normalize_agent_result(agent_raw, evidence)
    runtime = "Hermes Agent" if agent_raw else "本地量价推演"
    return {
        "symbol": evidence["symbol"],
        "name": evidence["name"],
        "price": evidence["price"],
        "change_percent": evidence["change_percent"],
        "source": evidence["source"],
        "updated_at": evidence["updated_at"],
        "runtime": runtime,
        "agent_available": bool(agent_raw),
        "agent_runtime": {
            "api_base": runtime_config["api_base"],
            "model": runtime_config["model"],
            "api_key_env": runtime_config["api_key_env"],
            "has_api_key": bool(runtime_config["api_key"]),
        },
        "phase": agent_result["phase"],
        "intent": agent_result["intent"],
        "confidence": agent_result["confidence"],
        "evidence": agent_result["evidence"],
        "psychology": agent_result["psychology"],
        "watch_points": agent_result["watch_points"],
        "risk_note": agent_result["risk_note"],
        "metrics": evidence["metrics"],
        "recent_bars": evidence["recent_bars"],
        "data_points": evidence["data_points"],
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
