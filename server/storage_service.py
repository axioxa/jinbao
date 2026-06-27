from __future__ import annotations

import asyncio
import json
import math
import os
import random
import re
import smtplib
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import urlencode
from pathlib import Path
from typing import Any, Optional
from urllib import error as url_error
from urllib import request as url_request
from uuid import uuid4

import pandas as pd
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover - Python without zoneinfo still has a fixed UTC+8 fallback.
    ZoneInfo = None

try:
    import akshare as ak
except Exception:  # pragma: no cover - local fallback still keeps the app usable.
    ak = None

from research.backtest import run_backtest
from research.briefs import build_hermes_tasks, build_research_brief
from research.config import DEFAULT_RESEARCH_CONFIG, as_int, normalize_research_config
from research.dow_theory import analyze_dow_trend
from research.integrations import research_capabilities
from research.intent import build_intent_item
from research.intel import INTEL_CREDIBILITY, collect_watchlist_intel
from research.openbb_adapter import openbb_status
from research.qlib_adapter import qlib_snapshot
from research.signals import analyze_symbol


ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "stock_lobster.sqlite3"


def load_local_env() -> None:
    env_paths = [ROOT.parent / ".env.server.local", ROOT.parent / ".env.local"]
    for env_path in env_paths:
        if not env_path.exists():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


load_local_env()

SEED_STOCKS = [
    {"symbol": "600519", "name": "贵州茅台", "price": 1688.0},
    {"symbol": "300750", "name": "宁德时代", "price": 214.5},
    {"symbol": "000001", "name": "平安银行", "price": 11.6},
    {"symbol": "601318", "name": "中国平安", "price": 45.2},
    {"symbol": "600036", "name": "招商银行", "price": 36.8},
    {"symbol": "002594", "name": "比亚迪", "price": 246.5},
]

METRIC_LABELS = {
    "price": "价格",
    "change_percent": "涨跌幅",
    "volume_ratio": "量比",
    "ma20_break": "20日均线",
    "small_order_burst_proxy": "短时小单/主力异动代理",
}

CONDITION_LABELS = {
    "above": "高于",
    "below": "低于",
}

REALTIME_CACHE: dict[str, Any] = {"expires_at": 0.0, "data": {}}
HISTORY_CACHE: dict[str, tuple[float, list[dict[str, Any]], str]] = {}
QUOTE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
USE_AKSHARE_REALTIME = os.getenv("STOCK_LOBSTER_LIVE", "1") == "1"
EASTMONEY_SPOT_URL = "https://push2.eastmoney.com/api/qt/clist/get"
EASTMONEY_QUOTE_URL = "https://push2.eastmoney.com/api/qt/stock/get"
EASTMONEY_KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
EASTMONEY_TRENDS_URL = "https://push2his.eastmoney.com/api/qt/stock/trends2/get"
TENCENT_QUOTE_URL = "https://qt.gtimg.cn/q="
TENCENT_DAY_URL = "https://web.ifzq.gtimg.cn/appstock/app/day/query"
TENCENT_KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
AI_BASE_URL = os.getenv("STOCK_LOBSTER_AI_BASE_URL", "https://api-proxyhub.jzzcg.com:8443")
AI_MODEL = os.getenv("STOCK_LOBSTER_AI_MODEL", "gpt-5.4-mini")
CHINA_TZ = ZoneInfo("Asia/Shanghai") if ZoneInfo else timezone(timedelta(hours=8))
MARKET_INDEX_SYMBOLS = [
    ("上证指数", "1.000001"),
    ("深证成指", "0.399001"),
    ("创业板指", "0.399006"),
]
HISTORY_PERIODS = {
    "time": {"label": "分时", "chart_type": "line", "limit": 260, "ndays": 1, "cache_seconds": 30},
    "five_day": {"label": "五日", "chart_type": "line", "limit": 1300, "ndays": 5, "cache_seconds": 60},
    "day": {"label": "日K", "klt": "101", "limit": 320, "lookback_days": 520, "cache_seconds": 300},
    "week": {"label": "周K", "klt": "102", "limit": 260, "cache_seconds": 600},
    "month": {"label": "月K", "klt": "103", "limit": 220, "cache_seconds": 1800},
    "quarter": {"label": "季K", "klt": "104", "limit": 160, "cache_seconds": 3600},
    "year": {"label": "年K", "klt": "106", "limit": 80, "cache_seconds": 3600},
    "60m": {"label": "60分", "klt": "60", "limit": 240, "cache_seconds": 60},
    "30m": {"label": "30分", "klt": "30", "limit": 320, "cache_seconds": 60},
    "15m": {"label": "15分", "klt": "15", "limit": 480, "cache_seconds": 60},
    "5m": {"label": "5分", "klt": "5", "limit": 720, "cache_seconds": 60},
    "1m": {"label": "1分", "klt": "1", "limit": 1200, "ndays": 10, "cache_seconds": 30},
}
HISTORY_PERIOD_ALIASES = {
    "": "time",
    "time": "time",
    "trend": "time",
    "intraday": "time",
    "fs": "time",
    "分时": "time",
    "5day": "five_day",
    "five": "five_day",
    "fiveday": "five_day",
    "fivedays": "five_day",
    "five_day": "five_day",
    "五日": "five_day",
    "五日分时": "five_day",
    "101": "day",
    "1d": "day",
    "daily": "day",
    "day": "day",
    "d": "day",
    "日": "day",
    "日k": "day",
    "102": "week",
    "1w": "week",
    "weekly": "week",
    "week": "week",
    "w": "week",
    "周": "week",
    "周k": "week",
    "103": "month",
    "1mo": "month",
    "monthly": "month",
    "month": "month",
    "mon": "month",
    "mo": "month",
    "月": "month",
    "月k": "month",
    "104": "quarter",
    "1q": "quarter",
    "quarterly": "quarter",
    "quarter": "quarter",
    "q": "quarter",
    "季": "quarter",
    "季k": "quarter",
    "106": "year",
    "1y": "year",
    "yearly": "year",
    "year": "year",
    "y": "year",
    "年": "year",
    "年k": "year",
    "60": "60m",
    "60m": "60m",
    "m60": "60m",
    "30": "30m",
    "30m": "30m",
    "m30": "30m",
    "15": "15m",
    "15m": "15m",
    "m15": "15m",
    "5": "5m",
    "5m": "5m",
    "m5": "5m",
    "1": "1m",
    "1m": "1m",
    "m1": "1m",
    "minute": "1m",
    "min": "1m",
}
LINE_HISTORY_PERIODS = {
    key for key, config in HISTORY_PERIODS.items() if config.get("chart_type") == "line"
}
MINUTE_HISTORY_PERIODS = {"60m", "30m", "15m", "5m", "1m"}
INTRADAY_HISTORY_PERIODS = LINE_HISTORY_PERIODS | MINUTE_HISTORY_PERIODS
DATE_KLINE_PERIODS = {"day", "week", "month", "quarter", "year"}
SYMBOL_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")
DEFAULT_CHANNELS = ["browser"]
ALLOWED_ALERT_METRICS = set(METRIC_LABELS)
ALLOWED_ALERT_CONDITIONS = set(CONDITION_LABELS)
AGENT_TOOLS: dict[str, dict[str, Any]] = {
    "show_view": {
        "label": "切换页面",
        "method": "client",
        "endpoint": "workspace.view",
        "risk": "low",
        "schema": {"view": "market|research|intel|settings"},
    },
    "show_stock": {
        "label": "打开股票行情",
        "method": "client",
        "endpoint": "/api/stocks/{symbol}/quote",
        "risk": "low",
        "schema": {"symbol": "6位股票代码", "panels": ["quote", "chart", "alerts"]},
    },
    "search_stock": {
        "label": "搜索股票",
        "method": "GET",
        "endpoint": "/api/stocks/search",
        "risk": "low",
        "schema": {"keyword": "股票名称或代码"},
    },
    "get_quote": {
        "label": "读取实时行情",
        "method": "GET",
        "endpoint": "/api/stocks/{symbol}/quote",
        "risk": "low",
        "schema": {"symbol": "6位股票代码"},
    },
    "get_history": {
        "label": "读取K线",
        "method": "GET",
        "endpoint": "/api/stocks/{symbol}/history",
        "risk": "low",
        "schema": {"symbol": "6位股票代码", "period": "time|five_day|1m|5m|15m|30m|60m|day|week|month"},
    },
    "add_watchlist": {
        "label": "加入自选",
        "method": "POST",
        "endpoint": "/api/watchlist",
        "risk": "low",
        "schema": {"symbol": "6位股票代码"},
    },
    "remove_watchlist": {
        "label": "移出自选",
        "method": "DELETE",
        "endpoint": "/api/watchlist/{symbol}",
        "risk": "medium",
        "schema": {"symbol": "6位股票代码"},
        "requires_confirmation": True,
    },
    "create_alert": {
        "label": "创建盯盘",
        "method": "POST",
        "endpoint": "/api/alerts",
        "risk": "medium",
        "schema": {
            "symbol": "6位股票代码",
            "metric": "price|change_percent|volume_ratio|ma20_break|small_order_burst_proxy",
            "condition": "above|below",
            "threshold": "数字",
            "channels": ["browser", "wechat", "email", "sms"],
        },
    },
    "delete_alert": {
        "label": "删除盯盘",
        "method": "DELETE",
        "endpoint": "/api/alerts/{alert_id}",
        "risk": "high",
        "schema": {"alert_id": "盯盘规则ID"},
        "requires_confirmation": True,
    },
    "clear_alerts": {
        "label": "清空盯盘",
        "method": "DELETE",
        "endpoint": "/api/alerts",
        "risk": "high",
        "schema": {"scope": "current_user"},
        "requires_confirmation": True,
    },
    "create_research_brief": {
        "label": "生成研究简报",
        "method": "POST",
        "endpoint": "/api/research/brief",
        "risk": "low",
        "schema": {"mode": "daily|weekly", "symbols": ["6位股票代码"]},
    },
    "run_backtest": {
        "label": "运行策略回测",
        "method": "POST",
        "endpoint": "/api/research/backtest",
        "risk": "low",
        "schema": {"symbol": "6位股票代码", "period": "day|week|month|60m", "strategy": {"type": "ma_cross|macd_trend|rsi_reversion|boll_breakout"}},
    },
    "run_dow_trend": {
        "label": "运行道氏趋势分析",
        "method": "POST",
        "endpoint": "/api/research/dow-trend",
        "risk": "low",
        "schema": {
            "symbol": "6位股票代码",
            "period": "day|week|month",
            "lookback_bars": 120,
            "projection_bars": 18,
            "pivot_window": 4,
        },
    },
    "get_research_overview": {
        "label": "读取研究台概览",
        "method": "GET",
        "endpoint": "/api/research/overview",
        "risk": "low",
        "schema": {"symbols": ["6位股票代码"]},
    },
    "get_research_signals": {
        "label": "读取研究信号",
        "method": "GET",
        "endpoint": "/api/research/signals",
        "risk": "low",
        "schema": {"symbols": ["6位股票代码"], "period": "day|week|month|60m"},
    },
    "create_research_intent": {
        "label": "生成研究意图",
        "method": "POST",
        "endpoint": "/api/research/intent",
        "risk": "low",
        "schema": {"symbols": ["6位股票代码"], "period": "day|week|month", "lookback_bars": 260, "use_hermes": True},
    },
    "get_hermes_tasks": {
        "label": "读取 Hermes 任务",
        "method": "GET",
        "endpoint": "/api/research/hermes/tasks",
        "risk": "low",
        "schema": {"user_id": "当前用户ID"},
    },
    "get_watchlist_intel": {
        "label": "读取自选情报",
        "method": "GET",
        "endpoint": "/api/intel/watchlist",
        "risk": "low",
        "schema": {"symbols": ["6位股票代码"], "credibility": "A|B|C|D", "limit": 120},
    },
    "collect_watchlist_intel": {
        "label": "采集自选情报",
        "method": "POST",
        "endpoint": "/api/intel/collect",
        "risk": "medium",
        "schema": {"mode": "manual|noon|evening"},
    },
    "create_wechat_bind_code": {
        "label": "创建微信绑定码",
        "method": "POST",
        "endpoint": "/api/wechat/bind-code",
        "risk": "medium",
        "schema": {"user_id": "当前用户ID"},
    },
    "get_wechat_status": {
        "label": "读取微信绑定状态",
        "method": "GET",
        "endpoint": "/api/wechat/status",
        "risk": "low",
        "schema": {"user_id": "当前用户ID"},
    },
    "test_wechat_push": {
        "label": "测试微信推送",
        "method": "POST",
        "endpoint": "/api/wechat/test-push",
        "risk": "medium",
        "schema": {"content": "测试消息"},
    },
    "unbind_wechat": {
        "label": "解绑微信",
        "method": "POST",
        "endpoint": "/api/wechat/unbind",
        "risk": "high",
        "schema": {"user_id": "当前用户ID"},
        "requires_confirmation": True,
    },
    "get_notifications": {
        "label": "读取通知记录",
        "method": "GET",
        "endpoint": "/api/notifications",
        "risk": "low",
        "schema": {"limit": 20},
    },
    "paper_order": {
        "label": "模拟交易下单",
        "method": "POST",
        "endpoint": "/api/paper/order",
        "risk": "high",
        "schema": {"symbol": "6位股票代码", "side": "buy|sell", "quantity": "正整数"},
        "requires_confirmation": True,
    },
}
ALLOWED_AI_ACTIONS = set(AGENT_TOOLS)
DEFAULT_USER_ID = "demo-a"
DEFAULT_CHAT_PROJECT_ID = "stock-workbench"
DEFAULT_LEGACY_STOCK_LOBSTER_DIR = Path("/opt/xiaozuo-toolbox/data/stock_lobster_chat")
DEV_USERS = [
    {"id": "demo-a", "name": "演示用户 A"},
    {"id": "demo-b", "name": "演示用户 B"},
]
BIND_CODE_RE = re.compile(r"绑定\s*([A-Z0-9]{6})", re.IGNORECASE)
STOCK_TOPIC_KEYWORDS = [
    "股票",
    "盯盘",
    "提醒",
    "预警",
    "告警",
    "行情",
    "走势",
    "现价",
    "涨跌",
    "涨幅",
    "跌幅",
    "成交",
    "换手",
    "量比",
    "均线",
    "分时",
    "盘口",
    "内外盘",
    "资金",
    "主力",
    "大单",
    "小单",
    "拆单",
    "板块",
    "大盘",
    "煤炭",
    "火电",
    "电力",
    "有色",
    "创业板",
    "沪深",
    "个股",
    "自选",
    "取消",
    "理奇智能",
    "上海电力",
]


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return default
        if pd.isna(value):
            return default
        return float(value)
    except Exception:
        return default


def normalize_history_period(period: str | None) -> str:
    key = str(period or "day").strip().lower().replace("_", "").replace("-", "")
    return HISTORY_PERIOD_ALIASES.get(key, "day")


def minute_period_value(period: str) -> int:
    return int(normalize_history_period(period).rstrip("m"))


def history_chart_type(period: str) -> str:
    return str(HISTORY_PERIODS[normalize_history_period(period)].get("chart_type", "candlestick"))


def history_cache_ttl(period: str) -> int:
    return int(HISTORY_PERIODS[normalize_history_period(period)].get("cache_seconds", 300))


def china_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=CHINA_TZ)
    return dt.astimezone(CHINA_TZ)


def chart_timestamp(value: Any) -> int | None:
    dt = china_datetime(value)
    if not dt:
        return None
    return int(dt.timestamp())


def normalize_symbol(symbol: str) -> str:
    return "".join(ch for ch in str(symbol) if ch.isdigit())[:6] or "600519"


def parse_channels(value: Any) -> list[str]:
    allowed = {"browser", "email", "wechat", "sms"}
    if isinstance(value, str):
        try:
            items = json.loads(value)
        except json.JSONDecodeError:
            items = [value]
    elif isinstance(value, list):
        items = value
    else:
        items = DEFAULT_CHANNELS

    channels = [str(item) for item in items if str(item) in allowed]
    return channels or DEFAULT_CHANNELS


def compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def agent_tool_specs() -> list[dict[str, Any]]:
    return [
        {
            "action": action,
            "label": meta["label"],
            "method": meta["method"],
            "endpoint": meta["endpoint"],
            "risk": meta["risk"],
            "schema": meta["schema"],
            "requires_confirmation": bool(meta.get("requires_confirmation", False)),
        }
        for action, meta in AGENT_TOOLS.items()
    ]


def normalize_user_id(user_id: str | None) -> str:
    safe_user_id = str(user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    allowed = {user["id"] for user in DEV_USERS}
    return safe_user_id if safe_user_id in allowed else DEFAULT_USER_ID


def normalize_project_id(project_id: str | None) -> str:
    safe_project_id = str(project_id or DEFAULT_CHAT_PROJECT_ID).strip()
    return safe_project_id[:64] or DEFAULT_CHAT_PROJECT_ID


def normalize_project_name(name: str | None) -> str:
    safe_name = str(name or "").strip()
    return safe_name[:32] or "新对话"


def stock_name(symbol: str) -> str:
    for item in SEED_STOCKS:
        if item["symbol"] == symbol:
            return item["name"]
    return f"{symbol} 股票"


STOCK_ALIASES = {
    "贵州茅台": "600519",
    "宁德时代": "300750",
    "平安银行": "000001",
    "中国平安": "601318",
    "招商银行": "600036",
    "比亚迪": "002594",
    "理奇智能": "301599",
    "上海电力": "600021",
    "惠康科技": "001237",
    "维通利": "001393",
}


def explicit_symbol_from_text_fast(text: str) -> str | None:
    content = str(text or "")
    match = SYMBOL_RE.search(content)
    if match:
        return normalize_symbol(match.group(1))

    lowered = content.lower()
    for name, symbol in STOCK_ALIASES.items():
        if name in content:
            return symbol
    for item in SEED_STOCKS:
        if item["name"] in content or item["symbol"] in lowered:
            return item["symbol"]
    return None


def explicit_symbol_from_text(text: str) -> str | None:
    fast_symbol = explicit_symbol_from_text_fast(text)
    if fast_symbol:
        return fast_symbol

    realtime = get_realtime_map()
    if realtime:
        for item in realtime.values():
            name = str(item.get("name") or "")
            symbol = str(item.get("symbol") or "")
            if name and name in content:
                return normalize_symbol(symbol)
    return None


def mentions_stock_topic(text: str) -> bool:
    content = str(text or "")
    if explicit_symbol_from_text(content):
        return True
    return any(keyword in content for keyword in STOCK_TOPIC_KEYWORDS)


def parse_datetime_text(value: Any) -> str:
    content = str(value or "").strip()
    if not content:
        return now_text()
    content = content.replace("T", " ").replace("Z", "")
    if "." in content:
        content = content.split(".", 1)[0]
    try:
        return datetime.fromisoformat(content).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return content[:19] if len(content) >= 19 else now_text()


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(
            """
            create table if not exists watchlist (
              symbol text primary key,
              created_at text not null
            );

            create table if not exists alerts (
              id text primary key,
              user_id text not null default 'demo-a',
              symbol text not null,
              metric text not null,
              condition text not null,
              threshold real not null,
              channels text not null default '["browser"]',
              cooldown_minutes integer not null default 30,
              enabled integer not null default 1,
              last_triggered_at text
            );

            create table if not exists account (
              id integer primary key check (id = 1),
              cash real not null
            );

            create table if not exists positions (
              symbol text primary key,
              quantity integer not null,
              avg_cost real not null
            );

            create table if not exists trades (
              id text primary key,
              symbol text not null,
              side text not null,
              quantity integer not null,
              price real not null,
              amount real not null,
              created_at text not null
            );

            create table if not exists users (
              id text primary key,
              name text not null,
              created_at text not null
            );

            create table if not exists wechat_bind_tickets (
              code text primary key,
              user_id text not null,
              status text not null,
              created_at text not null,
              expires_at text not null,
              used_at text,
              openid text
            );

            create table if not exists wechat_bindings (
              user_id text primary key,
              openid text not null unique,
              status text not null,
              bound_at text not null
            );

            create table if not exists notification_outbox (
              id text primary key,
              user_id text not null,
              channel text not null,
              recipient text not null,
              subject text not null,
              content text not null,
              status text not null,
              created_at text not null,
              meta text not null default '{}'
            );

            create table if not exists chat_projects (
              id text not null,
              user_id text not null,
              name text not null,
              created_at text not null,
              updated_at text not null,
              primary key (id, user_id)
            );

            create table if not exists chat_messages (
              id text primary key,
              project_id text not null,
              user_id text not null,
              role text not null,
              content text not null,
              actions text not null default '[]',
              symbol text,
              created_at text not null
            );

            create table if not exists research_config (
              user_id text primary key,
              config text not null,
              updated_at text not null
            );

            create table if not exists stock_intel_items (
              id text primary key,
              symbol text not null,
              name text not null,
              title text not null,
              summary text not null,
              source_type text not null,
              source_name text not null,
              source_url text not null,
              source_domain text not null default '',
              published_at text,
              detected_at text not null,
              credibility text not null,
              event_type text not null,
              entities text not null default '[]',
              raw text not null default '{}',
              run_id text,
              unique_key text not null unique
            );

            create table if not exists stock_intel_runs (
              id text primary key,
              mode text not null,
              started_at text not null,
              finished_at text,
              status text not null,
              symbols text not null default '[]',
              item_count integer not null default 0,
              new_count integer not null default 0,
              error_count integer not null default 0,
              hermes_task text not null default '{}',
              errors text not null default '[]'
            );

            create table if not exists stock_intel_entities (
              id text primary key,
              symbol text not null,
              entity text not null,
              item_id text not null,
              detected_at text not null,
              unique(symbol, entity, item_id)
            );
            """
        )
        existing_columns = {
            row["name"] for row in conn.execute("pragma table_info(alerts)").fetchall()
        }
        if "user_id" not in existing_columns:
            conn.execute("alter table alerts add column user_id text not null default 'demo-a'")
        if "channels" not in existing_columns:
            conn.execute("alter table alerts add column channels text not null default '[\"browser\"]'")
        if "cooldown_minutes" not in existing_columns:
            conn.execute("alter table alerts add column cooldown_minutes integer not null default 30")
        for user in DEV_USERS:
            conn.execute(
                "insert or ignore into users (id, name, created_at) values (?, ?, ?)",
                (user["id"], user["name"], now_text()),
            )
            conn.execute(
                """
                insert or ignore into chat_projects (id, user_id, name, created_at, updated_at)
                values (?, ?, ?, ?, ?)
                """,
                (
                    DEFAULT_CHAT_PROJECT_ID,
                    user["id"],
                    "股票工作台",
                    now_text(),
                    now_text(),
                ),
            )
            conn.execute(
                """
                insert or ignore into research_config (user_id, config, updated_at)
                values (?, ?, ?)
                """,
                (user["id"], compact_json(DEFAULT_RESEARCH_CONFIG), now_text()),
            )
        conn.execute("insert or ignore into account (id, cash) values (1, 1000000)")
        for symbol in ["600519", "300750", "000001"]:
            conn.execute(
                "insert or ignore into watchlist (symbol, created_at) values (?, ?)",
                (symbol, now_text()),
            )
        conn.commit()


def eastmoney_secid(symbol: str) -> str:
    symbol = normalize_symbol(symbol)
    market = "1" if symbol.startswith(("5", "6", "9")) else "0"
    return f"{market}.{symbol}"


def market_symbol(symbol: str) -> str:
    symbol = normalize_symbol(symbol)
    prefix = "sh" if symbol.startswith(("5", "6", "9")) else "sz"
    return f"{prefix}{symbol}"


def decode_tencent_jsonp(text: str) -> Any:
    content = str(text or "").strip()
    if "=" in content and content.endswith(";"):
        content = content.split("=", 1)[1].rstrip(";")
    return json.loads(content)


def fetch_tencent_quote(symbol: str) -> dict[str, Any] | None:
    symbol = normalize_symbol(symbol)
    request = url_request.Request(
        f"{TENCENT_QUOTE_URL}{market_symbol(symbol)}",
        headers={"User-Agent": "Mozilla/5.0"},
    )
    with url_request.urlopen(request, timeout=10) as response:
        text = response.read().decode("gbk", errors="ignore")

    if '="' not in text:
        return None
    parts = text.split('="', 1)[1].rsplit('"', 1)[0].split("~")
    if len(parts) < 44:
        return None

    price = to_float(parts[3])
    if price <= 0:
        return None
    previous = to_float(parts[4], price - to_float(parts[31]))
    return {
        "symbol": symbol,
        "name": parts[1] or stock_name(symbol),
        "price": price,
        "change": to_float(parts[31]),
        "change_percent": to_float(parts[32]),
        "open": to_float(parts[5], price),
        "high": to_float(parts[33], price),
        "low": to_float(parts[34], price),
        "volume": to_float(parts[36]),
        "turnover_rate": to_float(parts[38]),
        "volume_ratio": to_float(parts[49], 1.0),
        "previous_close": previous,
        "source": "tencent",
        "updated_at": now_text(),
    }


def fetch_eastmoney_quote(symbol: str) -> dict[str, Any] | None:
    symbol = normalize_symbol(symbol)
    params = {
        "ut": "bd1d9ddb04089700cf9c27f6f7426281",
        "fltt": "2",
        "invt": "2",
        "secid": eastmoney_secid(symbol),
        "fields": "f43,f44,f45,f46,f47,f50,f57,f58,f60,f168,f169,f170",
    }
    request = url_request.Request(
        f"{EASTMONEY_QUOTE_URL}?{urlencode(params)}",
        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
    )
    with url_request.urlopen(request, timeout=10) as response:
        payload = json.loads(response.read().decode("utf-8"))

    row = payload.get("data") or {}
    price = to_float(row.get("f43"))
    if price <= 0:
        return None

    change = to_float(row.get("f169"))
    previous = to_float(row.get("f60"), price - change)
    return {
        "symbol": symbol,
        "name": str(row.get("f58") or stock_name(symbol)),
        "price": price,
        "change": change,
        "change_percent": to_float(row.get("f170")),
        "open": to_float(row.get("f46"), price),
        "high": to_float(row.get("f44"), price),
        "low": to_float(row.get("f45"), price),
        "volume": to_float(row.get("f47")),
        "turnover_rate": to_float(row.get("f168")),
        "volume_ratio": to_float(row.get("f50"), 1.0),
        "previous_close": previous,
        "source": "eastmoney",
        "updated_at": now_text(),
    }


def fetch_eastmoney_realtime_map() -> dict[str, dict[str, Any]]:
    params = {
        "pn": "1",
        "pz": "6000",
        "po": "1",
        "np": "1",
        "ut": "bd1d9ddb04089700cf9c27f6f7426281",
        "fltt": "2",
        "invt": "2",
        "fid": "f12",
        "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048",
        "fields": "f2,f3,f4,f5,f8,f10,f12,f14,f15,f16,f17,f18",
    }
    request = url_request.Request(
        f"{EASTMONEY_SPOT_URL}?{urlencode(params)}",
        headers={"User-Agent": "Mozilla/5.0"},
    )
    with url_request.urlopen(request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8"))

    rows = payload.get("data", {}).get("diff") or []
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = normalize_symbol(row.get("f12", ""))
        price = to_float(row.get("f2"))
        change = to_float(row.get("f4"))
        previous = to_float(row.get("f18"), price - change)
        if not symbol or price <= 0:
            continue
        result[symbol] = {
            "symbol": symbol,
            "name": str(row.get("f14") or stock_name(symbol)),
            "price": price,
            "change": change,
            "change_percent": to_float(row.get("f3")),
            "open": to_float(row.get("f17"), price),
            "high": to_float(row.get("f15"), price),
            "low": to_float(row.get("f16"), price),
            "volume": to_float(row.get("f5")),
            "turnover_rate": to_float(row.get("f8")),
            "volume_ratio": to_float(row.get("f10"), 1.0),
            "previous_close": previous,
            "source": "eastmoney",
            "updated_at": now_text(),
        }
    return result


def fetch_eastmoney_indices() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for name, secid in MARKET_INDEX_SYMBOLS:
        params = {
            "ut": "bd1d9ddb04089700cf9c27f6f7426281",
            "fltt": "2",
            "invt": "2",
            "secid": secid,
            "fields": "f43,f57,f58,f170",
        }
        request = url_request.Request(
            f"{EASTMONEY_QUOTE_URL}?{urlencode(params)}",
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
        )
        with url_request.urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
        row = payload.get("data") or {}
        value = to_float(row.get("f43"))
        if value <= 0:
            continue
        items.append(
            {
                "name": str(row.get("f58") or name),
                "value": value,
                "change_percent": to_float(row.get("f170")),
                "source": "eastmoney",
                "updated_at": now_text(),
            }
        )
    return items


def fetch_eastmoney_sectors() -> list[dict[str, Any]]:
    params = {
        "pn": "1",
        "pz": "50",
        "po": "1",
        "np": "1",
        "ut": "bd1d9ddb04089700cf9c27f6f7426281",
        "fltt": "2",
        "fid": "f3",
        "fs": "m:90+t:2",
        "fields": "f3,f12,f14,f20",
    }
    request = url_request.Request(
        f"{EASTMONEY_SPOT_URL}?{urlencode(params)}",
        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
    )
    with url_request.urlopen(request, timeout=12) as response:
        payload = json.loads(response.read().decode("utf-8"))

    rows = payload.get("data", {}).get("diff") or []
    items = []
    for row in rows:
        name = str(row.get("f14") or "").strip()
        if not name:
            continue
        items.append(
            {
                "name": name,
                "weight": max(1, int(to_float(row.get("f20"), 1) / 1_000_000_000)),
                "change": to_float(row.get("f3")),
                "source": "eastmoney",
                "updated_at": now_text(),
            }
        )
    return items


def seed_price(symbol: str) -> float:
    symbol = normalize_symbol(symbol)
    for item in SEED_STOCKS:
        if item["symbol"] == symbol:
            return float(item["price"])
    suffix = int(symbol[-2:] or "0")
    if symbol.startswith("6"):
        return round(8 + suffix * 0.65, 2)
    if symbol.startswith("3"):
        return round(18 + suffix * 1.15, 2)
    return round(6 + suffix * 0.48, 2)


def fallback_quote(symbol: str) -> dict[str, Any]:
    symbol = normalize_symbol(symbol)
    base_price = seed_price(symbol)
    phase = int(symbol[-3:] or "0") % 29
    change_percent = round((phase - 14) * 0.18, 2)
    price = round(base_price * (1 + change_percent / 100), 2)
    change = round(price - base_price, 2)
    return {
        "symbol": symbol,
        "name": stock_name(symbol),
        "price": price,
        "change": change,
        "change_percent": change_percent,
        "open": round(base_price * (1 + (phase - 12) * 0.0008), 2),
        "high": round(max(price, base_price) * 1.012, 2),
        "low": round(min(price, base_price) * 0.988, 2),
        "volume": 120000 + phase * 3200,
        "turnover_rate": round(0.7 + phase * 0.06, 2),
        "volume_ratio": round(0.85 + phase * 0.018, 2),
        "previous_close": base_price,
        "source": "fallback",
        "updated_at": now_text(),
    }


def get_realtime_map() -> dict[str, dict[str, Any]]:
    if not USE_AKSHARE_REALTIME:
        return {}

    if time.time() < REALTIME_CACHE["expires_at"]:
        return REALTIME_CACHE["data"]

    if ak is None:
        try:
            result = fetch_eastmoney_realtime_map()
        except Exception:
            result = {}
        REALTIME_CACHE["expires_at"] = time.time() + 45
        REALTIME_CACHE["data"] = result
        return result

    try:
        frame = ak.stock_zh_a_spot_em()
    except Exception:
        try:
            result = fetch_eastmoney_realtime_map()
        except Exception:
            result = {}
        REALTIME_CACHE["expires_at"] = time.time() + 45
        REALTIME_CACHE["data"] = result
        return result

    result: dict[str, dict[str, Any]] = {}
    for _, row in frame.iterrows():
        symbol = normalize_symbol(row.get("代码", ""))
        price = to_float(row.get("最新价"))
        previous = price - to_float(row.get("涨跌额"))
        result[symbol] = {
            "symbol": symbol,
            "name": str(row.get("名称") or stock_name(symbol)),
            "price": price,
            "change": to_float(row.get("涨跌额")),
            "change_percent": to_float(row.get("涨跌幅")),
            "open": to_float(row.get("今开"), price),
            "high": to_float(row.get("最高"), price),
            "low": to_float(row.get("最低"), price),
            "volume": to_float(row.get("成交量")),
            "turnover_rate": to_float(row.get("换手率")),
            "volume_ratio": to_float(row.get("量比"), 1.0),
            "previous_close": previous,
            "source": "akshare",
            "updated_at": now_text(),
        }
    REALTIME_CACHE["expires_at"] = time.time() + 45
    REALTIME_CACHE["data"] = result
    return result


def get_quote(symbol: str) -> dict[str, Any]:
    symbol = normalize_symbol(symbol)
    cached = QUOTE_CACHE.get(symbol)
    if cached and time.time() < cached[0]:
        return dict(cached[1])

    quote = None
    if USE_AKSHARE_REALTIME:
        for fetcher in (fetch_tencent_quote, fetch_eastmoney_quote):
            try:
                quote = fetcher(symbol)
            except Exception:
                quote = None
            if quote:
                break

    if not quote:
        quote = get_realtime_map().get(symbol)

    if not quote and USE_AKSHARE_REALTIME:
        try:
            quote = fetch_eastmoney_quote(symbol)
        except Exception:
            quote = None
    if not quote:
        quote = fallback_quote(symbol)

    try:
        history, history_source = get_history_with_source(symbol, "day")
    except Exception:
        history = []
        history_source = "unavailable"

    if history_source == "unavailable":
        quote["ma5"] = None
        quote["ma20"] = None
        quote["trend_label"] = "日线数据暂不可用"
    elif len(history) >= 20:
        last_close = to_float(history[-1].get("close"))
        price = to_float(quote.get("price"))
        if last_close > 0 and price > 0 and abs(last_close - price) / price <= 0.08:
            ma5 = sum(item["close"] for item in history[-5:]) / 5
            ma20 = sum(item["close"] for item in history[-20:]) / 20
            quote["ma5"] = round(ma5, 2)
            quote["ma20"] = round(ma20, 2)
            if quote["price"] >= ma5 >= ma20:
                quote["trend_label"] = "多头排列"
            elif quote["price"] < ma20:
                quote["trend_label"] = "跌破MA20"
            else:
                quote["trend_label"] = "震荡观察"
        else:
            quote["ma5"] = None
            quote["ma20"] = None
            quote["trend_label"] = "日线数据待同步"
    else:
        quote["ma5"] = None
        quote["ma20"] = None
        quote["trend_label"] = "历史数据不足"
    QUOTE_CACHE[symbol] = (time.time() + 12, dict(quote))
    return quote


def fetch_eastmoney_history(symbol: str, period: str = "day") -> list[dict[str, Any]]:
    symbol = normalize_symbol(symbol)
    period = normalize_history_period(period)
    config = HISTORY_PERIODS[period]
    if period in LINE_HISTORY_PERIODS:
        params = {
            "secid": eastmoney_secid(symbol),
            "fields1": "f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13",
            "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
            "ut": "7eea3edcaed734bea9cbfc24409ed989",
            "ndays": str(config.get("ndays", 5)),
            "iscr": "0",
        }
        request = url_request.Request(
            f"{EASTMONEY_TRENDS_URL}?{urlencode(params)}",
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
        )
        with url_request.urlopen(request, timeout=12) as response:
            payload = json.loads(response.read().decode("utf-8"))

        data = payload.get("data") or {}
        trends = data.get("trends") or []
        previous_close = to_float(data.get("preClose") or data.get("prePrice"))
        items = []
        for line in trends[-int(config["limit"]) :]:
            parts = str(line).split(",")
            if len(parts) < 6:
                continue
            timestamp = chart_timestamp(parts[0])
            if not timestamp:
                continue
            items.append(
                {
                    "time": timestamp,
                    "open": to_float(parts[1]),
                    "close": to_float(parts[2]),
                    "high": to_float(parts[3]),
                    "low": to_float(parts[4]),
                    "volume": to_float(parts[5]),
                    "amount": to_float(parts[6]) if len(parts) > 6 else 0,
                    "average": to_float(parts[7]) if len(parts) > 7 else 0,
                    "previous_close": previous_close,
                }
            )
        return items

    params = {
        "secid": eastmoney_secid(symbol),
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "klt": str(config["klt"]),
        "fqt": "1",
        "beg": (
            "0"
            if period != "day"
            else (date.today() - timedelta(days=int(config.get("lookback_days", 260)))).strftime("%Y%m%d")
        ),
        "end": date.today().strftime("%Y%m%d"),
        "lmt": str(config["limit"]),
    }
    request = url_request.Request(
        f"{EASTMONEY_KLINE_URL}?{urlencode(params)}",
        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
    )
    with url_request.urlopen(request, timeout=12) as response:
        payload = json.loads(response.read().decode("utf-8"))

    klines = payload.get("data", {}).get("klines") or []
    items = []
    for line in klines[-int(config["limit"]) :]:
        parts = str(line).split(",")
        if len(parts) < 6:
            continue
        if period in DATE_KLINE_PERIODS:
            try:
                day = date.fromisoformat(parts[0])
            except ValueError:
                continue
            if period == "day" and day > date.today():
                continue
            time_value: str | int = parts[0]
        else:
            timestamp = chart_timestamp(parts[0])
            if not timestamp:
                continue
            time_value = timestamp
        items.append(
            {
                "time": time_value,
                "open": to_float(parts[1]),
                "close": to_float(parts[2]),
                "high": to_float(parts[3]),
                "low": to_float(parts[4]),
                "volume": to_float(parts[5]),
            }
        )
    return items


def fetch_tencent_intraday_history(symbol: str, period: str) -> list[dict[str, Any]]:
    symbol = normalize_symbol(symbol)
    period = normalize_history_period(period)
    if period not in LINE_HISTORY_PERIODS:
        return []

    code = market_symbol(symbol)
    params = {"code": code}
    request = url_request.Request(
        f"{TENCENT_DAY_URL}?{urlencode(params)}",
        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"},
    )
    with url_request.urlopen(request, timeout=12) as response:
        payload = decode_tencent_jsonp(response.read().decode("utf-8", errors="ignore"))

    stock_data = (payload.get("data") or {}).get(code) or {}
    day_rows = stock_data.get("data") or []
    if not day_rows:
        return []

    quote_parts = ((stock_data.get("qt") or {}).get(code)) or []
    previous_close = to_float(quote_parts[4]) if len(quote_parts) > 4 else 0
    limit = int(HISTORY_PERIODS[period]["limit"])
    sorted_days = sorted(
        (row for row in day_rows if row.get("date")),
        key=lambda row: str(row.get("date")),
    )
    selected_days = sorted_days[-int(HISTORY_PERIODS[period].get("ndays", 1)) :]
    items: list[dict[str, Any]] = []

    for day_row in selected_days:
        day_text = str(day_row.get("date") or "").strip()
        if len(day_text) != 8:
            continue
        try:
            trade_date = date(
                int(day_text[:4]),
                int(day_text[4:6]),
                int(day_text[6:8]),
            )
        except ValueError:
            continue

        previous_volume = 0.0
        previous_amount = 0.0
        for line in day_row.get("data") or []:
            parts = str(line).split()
            if len(parts) < 4 or len(parts[0]) != 4:
                continue
            try:
                minute_time = datetime_time(int(parts[0][:2]), int(parts[0][2:4]))
            except ValueError:
                continue
            timestamp = chart_timestamp(datetime.combine(trade_date, minute_time, CHINA_TZ))
            if not timestamp:
                continue

            close = to_float(parts[1])
            cumulative_volume = to_float(parts[2])
            cumulative_amount = to_float(parts[3])
            volume = max(cumulative_volume - previous_volume, 0)
            amount = max(cumulative_amount - previous_amount, 0)
            average = cumulative_amount / cumulative_volume / 100 if cumulative_volume > 0 else 0
            previous_volume = cumulative_volume
            previous_amount = cumulative_amount
            items.append(
                {
                    "time": timestamp,
                    "open": close,
                    "close": close,
                    "high": close,
                    "low": close,
                    "volume": volume,
                    "amount": amount,
                    "average": round(average, 3),
                    "previous_close": previous_close,
                }
            )

    return items[-limit:]


def normalize_kline_date(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return pd.to_datetime(text).date().isoformat()
    except Exception:
        return None


def resample_kline_items(items: list[dict[str, Any]], period: str) -> list[dict[str, Any]]:
    period = normalize_history_period(period)
    items = [
        item
        for item in items
        if min(
            to_float(item.get("open")),
            to_float(item.get("high")),
            to_float(item.get("low")),
            to_float(item.get("close")),
        )
        > 0
    ]
    if period == "day":
        return items[-int(HISTORY_PERIODS[period]["limit"]) :]
    if not items:
        return []

    frame = pd.DataFrame(items)
    if frame.empty or "time" not in frame:
        return []
    frame["date"] = pd.to_datetime(frame["time"], errors="coerce")
    frame = frame.dropna(subset=["date"]).sort_values("date")
    if frame.empty:
        return []

    rule = {"week": "W-FRI", "month": "ME", "quarter": "QE", "year": "YE"}.get(period)
    if not rule:
        return []

    aggregations = {
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
    }
    if "amount" in frame:
        aggregations["amount"] = "sum"
    sampled = (
        frame.assign(period_end=frame["date"])
        .set_index("date")
        .resample(rule)
        .agg({**aggregations, "period_end": "last"})
        .dropna(subset=["open", "high", "low", "close"])
        .tail(int(HISTORY_PERIODS[period]["limit"]))
    )

    result: list[dict[str, Any]] = []
    for _, row in sampled.iterrows():
        day = normalize_kline_date(row.get("period_end"))
        if not day:
            continue
        item = {
            "time": day,
            "open": to_float(row.get("open")),
            "high": to_float(row.get("high")),
            "low": to_float(row.get("low")),
            "close": to_float(row.get("close")),
            "volume": to_float(row.get("volume")),
        }
        amount = to_float(row.get("amount"))
        if amount:
            item["amount"] = amount
        result.append(item)
    return result


def fetch_tencent_kline_history(symbol: str, period: str) -> list[dict[str, Any]]:
    symbol = normalize_symbol(symbol)
    period = normalize_history_period(period)
    if period not in DATE_KLINE_PERIODS:
        return []

    code = market_symbol(symbol)
    tencent_period = period if period in {"day", "week", "month"} else "day"
    limit = 1000 if period in {"quarter", "year"} else int(HISTORY_PERIODS[period]["limit"])
    params = {"param": f"{code},{tencent_period},,,{limit},qfq"}
    request = url_request.Request(
        f"{TENCENT_KLINE_URL}?{urlencode(params)}",
        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"},
    )
    with url_request.urlopen(request, timeout=12) as response:
        payload = decode_tencent_jsonp(response.read().decode("utf-8", errors="ignore"))

    stock_data = (payload.get("data") or {}).get(code) or {}
    rows = stock_data.get(f"qfq{tencent_period}") or stock_data.get(tencent_period) or []
    items: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            continue
        day = normalize_kline_date(row[0])
        if not day:
            continue
        items.append(
            {
                "time": day,
                "open": to_float(row[1]),
                "close": to_float(row[2]),
                "high": to_float(row[3]),
                "low": to_float(row[4]),
                "volume": to_float(row[5]),
            }
        )

    return resample_kline_items(items, period)


def akshare_tx_daily_frame(symbol: str, lookback_days: int = 3650) -> Any:
    if ak is None:
        return None
    return ak.stock_zh_a_hist_tx(
        symbol=market_symbol(symbol),
        start_date=(date.today() - timedelta(days=lookback_days)).strftime("%Y%m%d"),
        end_date=date.today().strftime("%Y%m%d"),
        adjust="qfq",
    )


def frame_to_kline_items(frame: Any) -> list[dict[str, Any]]:
    if frame is None or frame.empty:
        return []

    date_column = None
    for candidate in ("日期", "date", "day", "时间"):
        if candidate in frame.columns:
            date_column = candidate
            break
    if date_column is None:
        date_column = frame.columns[0]

    column_map = {
        "open": ("开盘", "open"),
        "high": ("最高", "high"),
        "low": ("最低", "low"),
        "close": ("收盘", "close"),
        "volume": ("成交量", "volume", "amount"),
        "amount": ("成交额",),
    }

    def pick(row: Any, key: str) -> float:
        for column in column_map[key]:
            if column in frame.columns:
                return to_float(row.get(column))
        return 0

    items: list[dict[str, Any]] = []
    for _, row in frame.iterrows():
        day = normalize_kline_date(row.get(date_column))
        if not day:
            continue
        item = {
            "time": day,
            "open": pick(row, "open"),
            "high": pick(row, "high"),
            "low": pick(row, "low"),
            "close": pick(row, "close"),
            "volume": pick(row, "volume"),
        }
        amount = pick(row, "amount")
        if amount:
            item["amount"] = amount
        items.append(item)
    return items


def fetch_akshare_tx_kline_history(symbol: str, period: str) -> list[dict[str, Any]]:
    period = normalize_history_period(period)
    if period not in DATE_KLINE_PERIODS or ak is None:
        return []
    frame = akshare_tx_daily_frame(symbol)
    items = frame_to_kline_items(frame)
    return resample_kline_items(items, period)


def fetch_akshare_sina_kline_history(symbol: str, period: str) -> list[dict[str, Any]]:
    period = normalize_history_period(period)
    if period not in DATE_KLINE_PERIODS or ak is None:
        return []
    frame = ak.stock_zh_a_daily(
        symbol=market_symbol(symbol),
        start_date=(date.today() - timedelta(days=3650)).strftime("%Y%m%d"),
        end_date=date.today().strftime("%Y%m%d"),
        adjust="qfq",
    )
    items = frame_to_kline_items(frame)
    return resample_kline_items(items, period)


def fetch_akshare_intraday_history(symbol: str, period: str) -> list[dict[str, Any]]:
    if ak is None:
        return []
    period = normalize_history_period(period)
    if period not in INTRADAY_HISTORY_PERIODS:
        return []
    minute = "1" if period in LINE_HISTORY_PERIODS else str(minute_period_value(period))
    end_dt = datetime.now(CHINA_TZ)
    ndays = int(HISTORY_PERIODS[period].get("ndays", 1))
    start_dt = end_dt - timedelta(days=max(7 if period in {"1m", "5m", "15m"} else 30, ndays + 7))
    frame = ak.stock_zh_a_hist_min_em(
        symbol=symbol,
        period=minute,
        start_date=start_dt.strftime("%Y-%m-%d %H:%M:%S"),
        end_date=end_dt.strftime("%Y-%m-%d %H:%M:%S"),
        adjust="qfq",
    )
    if frame.empty:
        return []

    previous_close = to_float(get_quote(symbol).get("previous_close")) if period in LINE_HISTORY_PERIODS else 0
    items = []
    for _, row in frame.tail(int(HISTORY_PERIODS[period]["limit"])).iterrows():
        timestamp = chart_timestamp(row.get("时间"))
        if not timestamp:
            continue
        items.append(
            {
                "time": timestamp,
                "open": to_float(row.get("开盘")),
                "high": to_float(row.get("最高")),
                "low": to_float(row.get("最低")),
                "close": to_float(row.get("收盘")),
                "volume": to_float(row.get("成交量")),
                "amount": to_float(row.get("成交额")),
                "average": to_float(row.get("均价")),
                "previous_close": previous_close,
            }
        )
    return items


def fallback_history(symbol: str, period: str) -> list[dict[str, Any]]:
    symbol = normalize_symbol(symbol)
    period = normalize_history_period(period)
    config = HISTORY_PERIODS[period]
    limit = int(config["limit"])
    base_price = seed_price(symbol)

    if period == "day":
        step = timedelta(days=1)
        end_day = date.today()
        start_dt = datetime.combine(end_day, datetime_time(0, 0), CHINA_TZ) - step * (limit - 1)
    elif period == "week":
        step = timedelta(days=7)
        end_day = date.today()
        start_dt = datetime.combine(end_day, datetime_time(0, 0), CHINA_TZ) - step * (limit - 1)
    elif period == "month":
        month_start = date.today().replace(day=1)
        months_back = limit - 1
        start_month_index = month_start.year * 12 + month_start.month - 1 - months_back
        start_dt = datetime(
            start_month_index // 12,
            start_month_index % 12 + 1,
            1,
            tzinfo=CHINA_TZ,
        )
    elif period == "quarter":
        today = date.today()
        quarter_month = ((today.month - 1) // 3) * 3 + 1
        quarter_index = today.year * 4 + (quarter_month - 1) // 3 - (limit - 1)
        start_dt = datetime(quarter_index // 4, (quarter_index % 4) * 3 + 1, 1, tzinfo=CHINA_TZ)
    else:
        start_dt = datetime(date.today().year - (limit - 1), 1, 1, tzinfo=CHINA_TZ)

    items: list[dict[str, Any]] = []
    previous_close = base_price
    phase_seed = int(symbol[-3:] or "0") / 37
    for index in range(limit):
        if period == "month":
            month_index = start_dt.year * 12 + start_dt.month - 1 + index
            current_dt = datetime(month_index // 12, month_index % 12 + 1, 1, tzinfo=CHINA_TZ)
        elif period == "quarter":
            quarter_index = start_dt.year * 4 + (start_dt.month - 1) // 3 + index
            current_dt = datetime(quarter_index // 4, (quarter_index % 4) * 3 + 1, 1, tzinfo=CHINA_TZ)
        elif period == "year":
            current_dt = datetime(start_dt.year + index, 1, 1, tzinfo=CHINA_TZ)
        else:
            current_dt = start_dt + step * index
        wave = math.sin(index / 7 + phase_seed) * 0.018 + math.cos(index / 17 + phase_seed) * 0.012
        close = round(base_price * (1 + wave + index * 0.00035), 2)
        open_price = round(previous_close * (1 + math.sin(index / 5 + phase_seed) * 0.004), 2)
        high = round(max(open_price, close) * 1.012, 2)
        low = round(min(open_price, close) * 0.988, 2)
        volume = int(90000 + (index % 18) * 4200 + abs(close - open_price) * 2600)
        items.append(
            {
                "time": current_dt.date().isoformat(),
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
                "volume": volume,
            }
        )
        previous_close = close
    return items


def fallback_intraday_history(symbol: str, period: str) -> list[dict[str, Any]]:
    symbol = normalize_symbol(symbol)
    period = normalize_history_period(period)
    config = HISTORY_PERIODS[period]
    limit = int(config["limit"])
    base_price = seed_price(symbol)
    phase_seed = int(symbol[-3:] or "0") / 29

    if period in LINE_HISTORY_PERIODS:
        minutes_per_day = 242
        ndays = int(config.get("ndays", 1))
        total_points = min(limit, minutes_per_day * ndays)
        trade_days = [
            date.today() - timedelta(days=offset)
            for offset in range(ndays * 2)
            if (date.today() - timedelta(days=offset)).weekday() < 5
        ][:ndays]
        trade_days.reverse()
        minute_offsets = list(range(9 * 60 + 30, 11 * 60 + 31)) + list(range(13 * 60, 15 * 60 + 1))
    else:
        minute = minute_period_value(period)
        total_points = limit
        end_dt = datetime.now(CHINA_TZ).replace(second=0, microsecond=0)
        start_dt = end_dt - timedelta(minutes=minute * (total_points - 1))
        minute_offsets = []
        trade_days = []

    items: list[dict[str, Any]] = []
    previous_close = base_price
    cumulative_amount = 0.0
    cumulative_volume = 0.0
    for index in range(total_points):
        if period in LINE_HISTORY_PERIODS:
            trade_date = trade_days[index // len(minute_offsets)] if trade_days else date.today()
            offset = minute_offsets[index % len(minute_offsets)]
            current_dt = datetime.combine(
                trade_date,
                datetime_time(offset // 60, offset % 60),
                CHINA_TZ,
            )
        else:
            current_dt = start_dt + timedelta(minutes=minute_period_value(period) * index)

        wave = math.sin(index / 16 + phase_seed) * 0.006 + math.cos(index / 41 + phase_seed) * 0.004
        close = round(base_price * (1 + wave + index * 0.00002), 2)
        open_price = round(previous_close, 2)
        high = round(max(open_price, close) * 1.003, 2)
        low = round(min(open_price, close) * 0.997, 2)
        volume = int(1800 + (index % 23) * 120 + abs(close - open_price) * 1800)
        cumulative_volume += volume
        cumulative_amount += close * volume
        average = round(cumulative_amount / cumulative_volume, 3) if cumulative_volume else close
        items.append(
            {
                "time": int(current_dt.timestamp()),
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
                "volume": volume,
                "amount": round(close * volume, 2),
                "average": average,
                "previous_close": base_price,
            }
        )
        previous_close = close
    return items[-limit:]


def get_history_with_source(symbol: str, period: str = "day") -> tuple[list[dict[str, Any]], str]:
    symbol = normalize_symbol(symbol)
    period = normalize_history_period(period)
    cached = HISTORY_CACHE.get(f"{symbol}:{period}")
    if cached and time.time() < cached[0]:
        return cached[1], cached[2]

    if period in LINE_HISTORY_PERIODS:
        history_fetchers = [
            ("tencent", fetch_tencent_intraday_history),
            ("eastmoney", fetch_eastmoney_history),
        ]
        for source, fetcher in history_fetchers:
            try:
                items = fetcher(symbol, period)
            except Exception:
                items = []
            if items:
                HISTORY_CACHE[f"{symbol}:{period}"] = (
                    time.time() + history_cache_ttl(period),
                    items,
                    source,
                )
                return items, source

    if period in DATE_KLINE_PERIODS:
        history_fetchers = [
            ("tencent", fetch_tencent_kline_history),
            ("akshare_tx", fetch_akshare_tx_kline_history),
            ("akshare_sina", fetch_akshare_sina_kline_history),
            ("eastmoney", fetch_eastmoney_history),
        ]
        for source, fetcher in history_fetchers:
            try:
                items = fetcher(symbol, period)
            except Exception:
                items = []
            if items:
                HISTORY_CACHE[f"{symbol}:{period}"] = (
                    time.time() + history_cache_ttl(period),
                    items,
                    source,
                )
                return items, source

        HISTORY_CACHE[f"{symbol}:{period}"] = (time.time() + min(history_cache_ttl(period), 60), [], "unavailable")
        return [], "unavailable"

    history_fetchers = [
        ("eastmoney", fetch_eastmoney_history),
        ("akshare", fetch_akshare_intraday_history),
    ]
    for source, fetcher in history_fetchers:
        try:
            items = fetcher(symbol, period)
        except Exception:
            items = []
        if items:
            HISTORY_CACHE[f"{symbol}:{period}"] = (
                time.time() + history_cache_ttl(period),
                items,
                source,
            )
            return items, source

    items = fallback_intraday_history(symbol, period)
    HISTORY_CACHE[f"{symbol}:{period}"] = (time.time() + history_cache_ttl(period), items, "fallback")
    return items, "fallback"


def get_history(symbol: str, period: str = "day") -> list[dict[str, Any]]:
    items, _ = get_history_with_source(symbol, period)
    return items


def search_stocks(keyword: str) -> list[dict[str, str]]:
    keyword = keyword.strip().lower()
    if not keyword:
        return []

    if SYMBOL_RE.fullmatch(keyword):
        try:
            quote = get_quote(keyword)
            return [{"symbol": quote["symbol"], "name": quote["name"]}]
        except HTTPException:
            return [{"symbol": normalize_symbol(keyword), "name": stock_name(keyword)}]

    realtime = get_realtime_map()
    if realtime:
        items = [
            {"symbol": item["symbol"], "name": item["name"]}
            for item in realtime.values()
            if keyword in item["symbol"].lower() or keyword in item["name"].lower()
        ]
        if items:
            return items[:12]

    return [
        {"symbol": item["symbol"], "name": item["name"]}
        for item in SEED_STOCKS
        if keyword in item["symbol"] or keyword in item["name"].lower()
    ][:12]


def list_watchlist() -> list[dict[str, Any]]:
    with connect() as conn:
        symbols = [row["symbol"] for row in conn.execute("select symbol from watchlist order by created_at")]

    items = []
    for symbol in symbols:
        try:
            items.append(get_quote(symbol))
        except HTTPException:
            items.append(
                {
                    "symbol": symbol,
                    "name": stock_name(symbol),
                    "price": None,
                    "change": None,
                    "change_percent": None,
                    "source": "unavailable",
                    "updated_at": now_text(),
                }
            )
    return items


def parse_symbol_list(value: Any) -> list[str]:
    if isinstance(value, str):
        raw_items = value.replace("，", ",").replace("\n", ",").split(",")
    elif isinstance(value, list):
        raw_items = value
    else:
        raw_items = []

    symbols: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        symbol = "".join(ch for ch in str(item) if ch.isdigit())[:6]
        if len(symbol) != 6 or symbol in seen:
            continue
        seen.add(symbol)
        symbols.append(symbol)
    return symbols


def get_research_config(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    with connect() as conn:
        row = conn.execute(
            "select config from research_config where user_id = ?",
            (safe_user_id,),
        ).fetchone()
    if not row:
        return normalize_research_config(DEFAULT_RESEARCH_CONFIG)

    try:
        data = json.loads(row["config"])
    except json.JSONDecodeError:
        data = DEFAULT_RESEARCH_CONFIG
    return normalize_research_config(data)


def save_research_config(user_id: str, config: dict[str, Any]) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    normalized = normalize_research_config(config)
    with connect() as conn:
        conn.execute(
            """
            insert into research_config (user_id, config, updated_at)
            values (?, ?, ?)
            on conflict(user_id) do update set config = excluded.config, updated_at = excluded.updated_at
            """,
            (safe_user_id, compact_json(normalized), now_text()),
        )
        conn.commit()
    return normalized


def research_symbols(config: dict[str, Any], symbols: str | None = None, include_watchlist: bool = True) -> list[str]:
    selected = parse_symbol_list(symbols) if symbols else []
    if not selected:
        selected = parse_symbol_list(config.get("data", {}).get("symbols"))
    if include_watchlist:
        for item in list_watchlist():
            symbol = item.get("symbol")
            if symbol and symbol not in selected:
                selected.append(symbol)
    return selected[: int(config.get("ai", {}).get("max_symbols_per_brief", 12))]


def build_research_signals(
    symbols: list[str],
    config: dict[str, Any],
    period: str | None = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    safe_period = normalize_history_period(period or config.get("data", {}).get("history_period"))
    lookback = int(config.get("data", {}).get("lookback_bars", 260))
    for symbol in symbols:
        safe_symbol = normalize_symbol(symbol)
        try:
            quote = get_quote(safe_symbol)
            history = get_history(safe_symbol, safe_period)[-lookback:]
            items.append(analyze_symbol(safe_symbol, quote, history, config))
        except HTTPException:
            items.append(
                {
                    "symbol": safe_symbol,
                    "name": stock_name(safe_symbol),
                    "price": None,
                    "change_percent": None,
                    "score": 0,
                    "stance": "数据不可用",
                    "score_parts": {"trend": 0, "momentum": 0, "volume": 0, "risk": 0},
                    "signals": [{"tone": "negative", "title": "数据不可用", "detail": "行情源暂时没有返回有效数据。"}],
                    "watch_conditions": [],
                    "indicators": {},
                    "levels": {},
                    "data_points": 0,
                    "source": "unavailable",
                    "updated_at": now_text(),
                }
            )
    return sorted(items, key=lambda item: item.get("score", 0), reverse=True)


def intel_unique_key(item: dict[str, Any]) -> str:
    source_url = str(item.get("source_url") or "").strip()
    if source_url:
        return f"{item.get('symbol')}|{source_url}"
    return "|".join(
        [
            str(item.get("symbol") or ""),
            str(item.get("title") or ""),
            str(item.get("published_at") or ""),
        ]
    )


def normalize_intel_item(item: dict[str, Any], run_id: str | None = None) -> dict[str, Any]:
    entities = item.get("entities") if isinstance(item.get("entities"), list) else []
    raw = item.get("raw") if isinstance(item.get("raw"), dict) else {}
    credibility = str(item.get("credibility") or "C").upper()
    if credibility not in INTEL_CREDIBILITY:
        credibility = "C"
    return {
        "id": uuid4().hex,
        "symbol": normalize_symbol(str(item.get("symbol") or "")),
        "name": str(item.get("name") or stock_name(str(item.get("symbol") or "")))[:64],
        "title": str(item.get("title") or "未命名情报")[:220],
        "summary": str(item.get("summary") or "")[:1200],
        "source_type": str(item.get("source_type") or "media")[:32],
        "source_name": str(item.get("source_name") or "未知来源")[:64],
        "source_url": str(item.get("source_url") or "")[:600],
        "source_domain": str(item.get("source_domain") or "")[:120],
        "published_at": parse_datetime_text(item.get("published_at")) if item.get("published_at") else "",
        "detected_at": now_text(),
        "credibility": credibility,
        "event_type": str(item.get("event_type") or item.get("source_type") or "intel")[:48],
        "entities": entities[:16],
        "raw": raw,
        "run_id": run_id or "",
    }


def save_intel_items(items: list[dict[str, Any]], run_id: str | None = None) -> dict[str, int]:
    inserted = 0
    updated = 0
    with connect() as conn:
        for raw_item in items:
            item = normalize_intel_item(raw_item, run_id)
            if not item["symbol"] or not item["source_url"]:
                continue
            unique_key = intel_unique_key(item)
            existing = conn.execute(
                "select id from stock_intel_items where unique_key = ?",
                (unique_key,),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    update stock_intel_items
                    set summary = ?, detected_at = ?, credibility = ?, entities = ?, raw = ?, run_id = ?
                    where id = ?
                    """,
                    (
                        item["summary"],
                        item["detected_at"],
                        item["credibility"],
                        compact_json(item["entities"]),
                        compact_json(item["raw"]),
                        item["run_id"],
                        existing["id"],
                    ),
                )
                item_id = existing["id"]
                updated += 1
            else:
                item_id = item["id"]
                conn.execute(
                    """
                    insert into stock_intel_items (
                      id, symbol, name, title, summary, source_type, source_name, source_url,
                      source_domain, published_at, detected_at, credibility, event_type,
                      entities, raw, run_id, unique_key
                    )
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item_id,
                        item["symbol"],
                        item["name"],
                        item["title"],
                        item["summary"],
                        item["source_type"],
                        item["source_name"],
                        item["source_url"],
                        item["source_domain"],
                        item["published_at"],
                        item["detected_at"],
                        item["credibility"],
                        item["event_type"],
                        compact_json(item["entities"]),
                        compact_json(item["raw"]),
                        item["run_id"],
                        unique_key,
                    ),
                )
                inserted += 1
            for entity in item["entities"]:
                conn.execute(
                    """
                    insert or ignore into stock_intel_entities (id, symbol, entity, item_id, detected_at)
                    values (?, ?, ?, ?, ?)
                    """,
                    (uuid4().hex, item["symbol"], str(entity)[:80], item_id, item["detected_at"]),
                )
        conn.commit()
    return {"inserted": inserted, "updated": updated}


def stock_intel_row(row: sqlite3.Row) -> dict[str, Any]:
    try:
        entities = json.loads(row["entities"] or "[]")
    except json.JSONDecodeError:
        entities = []
    return {
        "id": row["id"],
        "symbol": row["symbol"],
        "name": row["name"],
        "title": row["title"],
        "summary": row["summary"],
        "source_type": row["source_type"],
        "source_name": row["source_name"],
        "source_url": row["source_url"],
        "source_domain": row["source_domain"],
        "published_at": row["published_at"],
        "detected_at": row["detected_at"],
        "credibility": row["credibility"],
        "credibility_label": INTEL_CREDIBILITY.get(row["credibility"], "未分类"),
        "event_type": row["event_type"],
        "entities": entities,
        "run_id": row["run_id"],
    }


def list_intel_items(
    symbols: list[str] | None = None,
    credibility: str | None = None,
    limit: int = 120,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    selected = [normalize_symbol(symbol) for symbol in symbols or [] if normalize_symbol(symbol)]
    if selected:
        placeholders = ",".join("?" for _ in selected)
        clauses.append(f"symbol in ({placeholders})")
        params.extend(selected)
    if credibility and credibility.upper() in INTEL_CREDIBILITY:
        clauses.append("credibility = ?")
        params.append(credibility.upper())
    where = f"where {' and '.join(clauses)}" if clauses else ""
    safe_limit = max(1, min(int(limit or 120), 300))
    with connect() as conn:
        rows = conn.execute(
            f"""
            select * from stock_intel_items
            {where}
            order by coalesce(nullif(published_at, ''), detected_at) desc, detected_at desc
            limit ?
            """,
            (*params, safe_limit),
        ).fetchall()
    return [stock_intel_row(row) for row in rows]


def list_intel_runs(limit: int = 20) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit or 20), 80))
    with connect() as conn:
        rows = conn.execute(
            "select * from stock_intel_runs order by started_at desc limit ?",
            (safe_limit,),
        ).fetchall()
    items = []
    for row in rows:
        try:
            symbols = json.loads(row["symbols"] or "[]")
        except json.JSONDecodeError:
            symbols = []
        try:
            errors = json.loads(row["errors"] or "[]")
        except json.JSONDecodeError:
            errors = []
        try:
            hermes_task = json.loads(row["hermes_task"] or "{}")
        except json.JSONDecodeError:
            hermes_task = {}
        items.append(
            {
                "id": row["id"],
                "mode": row["mode"],
                "started_at": row["started_at"],
                "finished_at": row["finished_at"],
                "status": row["status"],
                "symbols": symbols,
                "item_count": row["item_count"],
                "new_count": row["new_count"],
                "error_count": row["error_count"],
                "errors": errors,
                "hermes_task": hermes_task,
            }
        )
    return items


def run_watchlist_intel_collection(mode: str = "manual") -> dict[str, Any]:
    run_id = uuid4().hex
    started_at = now_text()
    watchlist = [
        {"symbol": item["symbol"], "name": item.get("name") or stock_name(item["symbol"])}
        for item in list_watchlist()
        if item.get("symbol")
    ]
    with connect() as conn:
        conn.execute(
            """
            insert into stock_intel_runs (id, mode, started_at, status, symbols)
            values (?, ?, ?, 'running', ?)
            """,
            (run_id, mode, started_at, compact_json(watchlist)),
        )
        conn.commit()

    status = "done"
    result: dict[str, Any] = {"items": [], "errors": [], "hermes_task": {}}
    counts = {"inserted": 0, "updated": 0}
    try:
        result = collect_watchlist_intel(watchlist, mode)
        counts = save_intel_items(result["items"], run_id)
    except Exception as exc:
        status = "error"
        result["errors"] = [{"error": str(exc)}]

    finished_at = now_text()
    with connect() as conn:
        conn.execute(
            """
            update stock_intel_runs
            set finished_at = ?, status = ?, item_count = ?, new_count = ?,
                error_count = ?, hermes_task = ?, errors = ?
            where id = ?
            """,
            (
                finished_at,
                status,
                len(result.get("items") or []),
                counts["inserted"],
                len(result.get("errors") or []),
                compact_json(result.get("hermes_task") or {}),
                compact_json(result.get("errors") or []),
                run_id,
            ),
        )
        conn.commit()

    return {
        "ok": status == "done",
        "run_id": run_id,
        "mode": mode,
        "symbols": watchlist,
        "item_count": len(result.get("items") or []),
        "new_count": counts["inserted"],
        "updated_count": counts["updated"],
        "error_count": len(result.get("errors") or []),
        "errors": result.get("errors") or [],
        "hermes_task": result.get("hermes_task") or {},
        "items": list_intel_items([item["symbol"] for item in watchlist], limit=120),
    }


def build_research_intents(
    symbols: list[str],
    config: dict[str, Any],
    period: str | None = None,
    lookback_bars: int | None = None,
    use_hermes: bool = True,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    safe_period = normalize_history_period(period or config.get("data", {}).get("history_period"))
    default_lookback = int(config.get("data", {}).get("lookback_bars", 260))
    safe_lookback = max(40, min(int(lookback_bars or default_lookback), 260))
    for symbol in symbols:
        safe_symbol = normalize_symbol(symbol)
        try:
            quote = get_quote(safe_symbol)
            history = get_history(safe_symbol, safe_period)[-safe_lookback:]
            items.append(build_intent_item(safe_symbol, quote, history, config, use_hermes))
        except HTTPException:
            items.append(
                {
                    "symbol": safe_symbol,
                    "name": stock_name(safe_symbol),
                    "price": None,
                    "change_percent": None,
                    "source": "unavailable",
                    "updated_at": now_text(),
                    "runtime": "数据不可用",
                    "agent_available": False,
                    "phase": "数据不足",
                    "intent": "无法推演",
                    "confidence": "低",
                    "evidence": [{"title": "数据不可用", "detail": "行情源暂时没有返回有效数据。"}],
                    "psychology": {
                        "main_force": "缺少有效K线和成交量，不能推演主力意图。",
                        "retail": "缺少有效行情上下文，散户心理无法判断。",
                    },
                    "watch_points": [],
                    "risk_note": "数据不足时不应做盘面推演。",
                    "metrics": {},
                    "recent_bars": [],
                    "data_points": 0,
                    "generated_at": now_text(),
                }
            )
    return items


def list_alerts(user_id: str = DEFAULT_USER_ID) -> list[dict[str, Any]]:
    safe_user_id = normalize_user_id(user_id)
    with connect() as conn:
        rows = conn.execute(
            "select * from alerts where enabled = 1 and user_id = ? order by rowid desc",
            (safe_user_id,),
        ).fetchall()
    return [
        {
            **dict(row),
            "channels": parse_channels(row["channels"]),
            "metric_label": METRIC_LABELS.get(row["metric"], row["metric"]),
            "condition_label": CONDITION_LABELS.get(row["condition"], row["condition"]),
        }
        for row in rows
    ]


def clear_alerts(user_id: str = DEFAULT_USER_ID) -> int:
    safe_user_id = normalize_user_id(user_id)
    with connect() as conn:
        cursor = conn.execute("delete from alerts where user_id = ?", (safe_user_id,))
        conn.commit()
    return int(cursor.rowcount or 0)


def ensure_chat_project(
    conn: sqlite3.Connection,
    user_id: str,
    project_id: str = DEFAULT_CHAT_PROJECT_ID,
    name: str = "股票工作台",
) -> None:
    now = now_text()
    conn.execute(
        """
        insert or ignore into chat_projects (id, user_id, name, created_at, updated_at)
        values (?, ?, ?, ?, ?)
        """,
        (project_id, user_id, name, now, now),
    )


def chat_project_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "name": row["name"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "message_count": int(row["message_count"] or 0),
        "last_message": row["last_message"],
        "last_message_at": row["last_message_at"],
    }


def list_chat_projects(user_id: str = DEFAULT_USER_ID) -> list[dict[str, Any]]:
    safe_user_id = normalize_user_id(user_id)
    with connect() as conn:
        ensure_chat_project(conn, safe_user_id, DEFAULT_CHAT_PROJECT_ID, "股票工作台")
        rows = conn.execute(
            """
            select
              p.id,
              p.user_id,
              p.name,
              p.created_at,
              p.updated_at,
              count(m.id) as message_count,
              max(m.created_at) as last_message_at,
              (
                select lm.content
                from chat_messages lm
                where lm.user_id = p.user_id and lm.project_id = p.id
                order by lm.created_at desc, lm.rowid desc
                limit 1
              ) as last_message
            from chat_projects p
            left join chat_messages m
              on m.user_id = p.user_id and m.project_id = p.id
            where p.user_id = ?
            group by p.id, p.user_id, p.name, p.created_at, p.updated_at
            order by coalesce(max(m.created_at), p.updated_at) desc, p.created_at desc
            """,
            (safe_user_id,),
        ).fetchall()
    return [chat_project_from_row(row) for row in rows]


def create_chat_project(
    user_id: str = DEFAULT_USER_ID,
    name: str | None = None,
) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    project_id = f"chat-{uuid4().hex[:16]}"
    project_name = normalize_project_name(name)
    now = now_text()
    with connect() as conn:
        conn.execute(
            """
            insert into chat_projects (id, user_id, name, created_at, updated_at)
            values (?, ?, ?, ?, ?)
            """,
            (project_id, safe_user_id, project_name, now, now),
        )
        conn.commit()
    return {
        "id": project_id,
        "user_id": safe_user_id,
        "name": project_name,
        "created_at": now,
        "updated_at": now,
        "message_count": 0,
        "last_message": None,
        "last_message_at": None,
    }


def list_chat_messages(
    user_id: str = DEFAULT_USER_ID,
    project_id: str = DEFAULT_CHAT_PROJECT_ID,
    limit: int = 80,
) -> list[dict[str, Any]]:
    safe_user_id = normalize_user_id(user_id)
    safe_project_id = normalize_project_id(project_id)
    safe_limit = min(max(int(limit or 80), 1), 200)
    with connect() as conn:
        ensure_chat_project(conn, safe_user_id, safe_project_id)
        rows = conn.execute(
            """
            select * from (
              select rowid as message_order, * from chat_messages
              where user_id = ? and project_id = ?
              order by created_at desc, message_order desc
              limit ?
            )
            order by created_at asc, message_order asc
            """,
            (safe_user_id, safe_project_id, safe_limit),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "role": row["role"],
            "content": row["content"],
            "actions": json.loads(row["actions"] or "[]"),
            "symbol": row["symbol"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def save_chat_message(
    *,
    user_id: str,
    project_id: str,
    role: str,
    content: str,
    actions: list[dict[str, Any]] | None = None,
    symbol: str | None = None,
    message_id: str | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    safe_project_id = normalize_project_id(project_id)
    safe_role = role if role in {"user", "assistant"} else "assistant"
    safe_content = str(content or "").strip()
    if not safe_content:
        raise ValueError("消息内容不能为空")
    safe_message_id = str(message_id or uuid4().hex).strip()[:180] or uuid4().hex
    safe_created_at = parse_datetime_text(created_at) if created_at else now_text()
    safe_actions = actions or []
    safe_symbol = normalize_symbol(symbol) if symbol else None
    with connect() as conn:
        ensure_chat_project(conn, safe_user_id, safe_project_id)
        conn.execute(
            """
            insert or ignore into chat_messages (
              id, project_id, user_id, role, content, actions, symbol, created_at
            )
            values (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                safe_message_id,
                safe_project_id,
                safe_user_id,
                safe_role,
                safe_content,
                compact_json(safe_actions),
                safe_symbol,
                safe_created_at,
            ),
        )
        conn.execute(
            """
            update chat_projects
            set updated_at = ?
            where id = ? and user_id = ?
            """,
            (safe_created_at, safe_project_id, safe_user_id),
        )
        conn.commit()
    return {
        "id": safe_message_id,
        "role": safe_role,
        "content": safe_content,
        "actions": safe_actions,
        "symbol": safe_symbol,
        "created_at": safe_created_at,
    }


def clear_chat_messages(
    user_id: str = DEFAULT_USER_ID,
    project_id: str = DEFAULT_CHAT_PROJECT_ID,
) -> None:
    safe_user_id = normalize_user_id(user_id)
    safe_project_id = normalize_project_id(project_id)
    with connect() as conn:
        conn.execute(
            "delete from chat_messages where user_id = ? and project_id = ?",
            (safe_user_id, safe_project_id),
        )
        conn.commit()


def legacy_message_actions(content: str, symbol: str | None) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    if "已开始盯盘" in content:
        actions.append(
            {
                "action": "legacy_monitor_started",
                "symbol": symbol,
                "label": f"旧站盯盘已启动 {symbol}" if symbol else "旧站盯盘已启动",
            }
        )
    if "盯盘提醒触发" in content:
        actions.append(
            {
                "action": "legacy_monitor_triggered",
                "symbol": symbol,
                "label": f"旧站盯盘已触发 {symbol}" if symbol else "旧站盯盘已触发",
            }
        )
    return actions


def legacy_keep_flags(messages: list[dict[str, Any]]) -> list[bool]:
    topic_flags = [mentions_stock_topic(message.get("content", "")) for message in messages]
    keep_flags = topic_flags[:]
    for index, message in enumerate(messages):
        role = message.get("role")
        if role == "assistant":
            previous_is_topic = index > 0 and topic_flags[index - 1]
            next_is_topic = index + 1 < len(topic_flags) and topic_flags[index + 1]
            if previous_is_topic or next_is_topic:
                keep_flags[index] = True
        elif role == "user":
            previous_is_topic = index > 0 and topic_flags[index - 1]
            if previous_is_topic and str(message.get("content", "")).strip() in {"确认", "好的", "好", "可以"}:
                keep_flags[index] = True
    return keep_flags


def import_legacy_stock_lobster_chats(
    *,
    source_dir: str | Path = DEFAULT_LEGACY_STOCK_LOBSTER_DIR,
    user_id: str = DEFAULT_USER_ID,
    project_id: str = DEFAULT_CHAT_PROJECT_ID,
    include_non_stock: bool = False,
) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    safe_project_id = normalize_project_id(project_id)
    root = Path(source_dir).expanduser()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"旧站对话目录不存在：{root}")

    session_files = sorted(
        path
        for path in root.glob("*.json")
        if path.name != "stock_monitors.json" and not path.name.startswith("stock_monitors.")
    )
    imported = 0
    skipped = 0
    sessions = 0
    active_monitors = 0

    with connect() as conn:
        ensure_chat_project(conn, safe_user_id, safe_project_id, "股票工作台")
        for path in session_files:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                skipped += 1
                continue
            messages = payload.get("messages")
            if not isinstance(messages, list):
                skipped += 1
                continue

            keep_flags = [True] * len(messages) if include_non_stock else legacy_keep_flags(messages)
            if not any(keep_flags):
                skipped += len(messages)
                continue

            sessions += 1
            session_id = str(payload.get("session_id") or path.stem)
            current_symbol: str | None = None
            for index, message in enumerate(messages):
                content = str(message.get("content") or "").strip()
                role = str(message.get("role") or "assistant").strip()
                if not content or role not in {"user", "assistant"}:
                    skipped += 1
                    continue

                explicit_symbol = explicit_symbol_from_text(content)
                if explicit_symbol:
                    current_symbol = explicit_symbol
                if not keep_flags[index]:
                    skipped += 1
                    continue

                created_at = parse_datetime_text(
                    message.get("created_at") or payload.get("created_at")
                )
                old_id = str(message.get("id") or f"{index:04d}")
                message_id = f"legacy-stock-lobster:{session_id}:{old_id}"
                actions = legacy_message_actions(content, current_symbol) if role == "assistant" else []
                before = conn.total_changes
                conn.execute(
                    """
                    insert or ignore into chat_messages (
                      id, project_id, user_id, role, content, actions, symbol, created_at
                    )
                    values (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        message_id,
                        safe_project_id,
                        safe_user_id,
                        role,
                        content,
                        compact_json(actions),
                        current_symbol,
                        created_at,
                    ),
                )
                if conn.total_changes > before:
                    imported += 1
                else:
                    skipped += 1

        monitor_path = root / "stock_monitors.json"
        if monitor_path.exists():
            try:
                monitor_payload = json.loads(monitor_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                monitor_payload = {}
            monitors = monitor_payload.get("monitors") if isinstance(monitor_payload, dict) else []
            if isinstance(monitors, list):
                for monitor in monitors:
                    if str(monitor.get("status")) != "active":
                        continue
                    symbol = normalize_symbol(monitor.get("symbol", ""))
                    metric = "volume_ratio"
                    threshold = 2.0
                    source_text = str(monitor.get("source_text") or "")
                    if "均线" in source_text:
                        metric = "ma20_break"
                        ma20 = get_quote(symbol).get("ma20")
                        if ma20 is None:
                            skipped += 1
                            continue
                        threshold = ma20
                    if any(word in source_text for word in ["小单", "拆单", "主力", "资金"]):
                        metric = "small_order_burst_proxy"
                        threshold = 2.0
                    alert_id = f"legacy-stock-lobster:{monitor.get('id')}"
                    before = conn.total_changes
                    conn.execute(
                        """
                        insert or ignore into alerts (
                          id, user_id, symbol, metric, condition, threshold,
                          channels, cooldown_minutes, enabled, last_triggered_at
                        )
                        values (?, ?, ?, ?, 'above', ?, ?, 30, 1, null)
                        """,
                        (
                            alert_id,
                            safe_user_id,
                            symbol,
                            metric,
                            threshold,
                            compact_json(DEFAULT_CHANNELS),
                        ),
                    )
                    if conn.total_changes > before:
                        active_monitors += 1

        conn.execute(
            """
            update chat_projects
            set updated_at = ?
            where id = ? and user_id = ?
            """,
            (now_text(), safe_project_id, safe_user_id),
        )
        conn.commit()

    return {
        "ok": True,
        "source_dir": str(root),
        "project_id": safe_project_id,
        "user_id": safe_user_id,
        "sessions": sessions,
        "imported_messages": imported,
        "skipped_messages": skipped,
        "active_monitors_imported": active_monitors,
    }


def create_wechat_bind_code(user_id: str) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    code = "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
    created_at = now_text()
    expires_at = (datetime.now() + timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        conn.execute(
            """
            update wechat_bind_tickets
            set status = 'expired'
            where user_id = ? and status = 'pending'
            """,
            (safe_user_id,),
        )
        conn.execute(
            """
            insert into wechat_bind_tickets (
              code, user_id, status, created_at, expires_at
            )
            values (?, ?, 'pending', ?, ?)
            """,
            (code, safe_user_id, created_at, expires_at),
        )
        conn.commit()
    return {"code": code, "user_id": safe_user_id, "expires_at": expires_at}


def get_wechat_binding(user_id: str) -> dict[str, Any] | None:
    safe_user_id = normalize_user_id(user_id)
    with connect() as conn:
        row = conn.execute(
            "select * from wechat_bindings where user_id = ? and status = 'active'",
            (safe_user_id,),
        ).fetchone()
    return dict(row) if row else None


def list_wechat_bindings() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            select b.user_id, u.name, b.openid, b.status, b.bound_at
            from wechat_bindings b
            left join users u on u.id = b.user_id
            where b.status = 'active'
            order by b.bound_at desc
            """
        ).fetchall()
    return [dict(row) for row in rows]


def bind_wechat_openid_by_code(openid: str, code: str) -> dict[str, Any]:
    safe_openid = str(openid or "").strip()
    safe_code = str(code or "").strip().upper()
    if not safe_openid:
        raise ValueError("缺少公众号 openid")
    if not BIND_CODE_RE.fullmatch(f"绑定 {safe_code}"):
        raise ValueError("绑定码格式不正确")

    now = datetime.now()
    with connect() as conn:
        row = conn.execute(
            """
            select * from wechat_bind_tickets
            where code = ? and status = 'pending'
            """,
            (safe_code,),
        ).fetchone()
        if not row:
            raise ValueError("绑定码不存在或已使用")
        expires_at = datetime.strptime(row["expires_at"], "%Y-%m-%d %H:%M:%S")
        if expires_at < now:
            conn.execute(
                "update wechat_bind_tickets set status = 'expired' where code = ?",
                (safe_code,),
            )
            conn.commit()
            raise ValueError("绑定码已过期，请重新生成")

        user_id = normalize_user_id(row["user_id"])
        bound_at = now_text()
        conn.execute("delete from wechat_bindings where openid = ?", (safe_openid,))
        conn.execute("delete from wechat_bindings where user_id = ?", (user_id,))
        conn.execute(
            """
            insert into wechat_bindings (user_id, openid, status, bound_at)
            values (?, ?, 'active', ?)
            """,
            (user_id, safe_openid, bound_at),
        )
        conn.execute(
            """
            update wechat_bind_tickets
            set status = 'used', used_at = ?, openid = ?
            where code = ?
            """,
            (bound_at, safe_openid, safe_code),
        )
        conn.commit()
    return {"user_id": user_id, "openid": safe_openid, "bound_at": bound_at}


def unbind_wechat_user(user_id: str) -> None:
    safe_user_id = normalize_user_id(user_id)
    with connect() as conn:
        conn.execute("delete from wechat_bindings where user_id = ?", (safe_user_id,))
        conn.commit()


def record_notification(
    *,
    user_id: str,
    channel: str,
    recipient: str,
    subject: str,
    content: str,
    status: str,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    notification = {
        "id": uuid4().hex,
        "user_id": normalize_user_id(user_id),
        "channel": channel,
        "recipient": recipient,
        "subject": subject,
        "content": content,
        "status": status,
        "created_at": now_text(),
        "meta": meta or {},
    }
    with connect() as conn:
        conn.execute(
            """
            insert into notification_outbox (
              id, user_id, channel, recipient, subject, content, status, created_at, meta
            )
            values (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                notification["id"],
                notification["user_id"],
                notification["channel"],
                notification["recipient"],
                notification["subject"],
                notification["content"],
                notification["status"],
                notification["created_at"],
                compact_json(notification["meta"]),
            ),
        )
        conn.commit()
    return notification


def send_real_wechat_text(openid: str, content: str) -> tuple[bool, str]:
    base_url = os.getenv("STOCK_LOBSTER_WECHAT_GATEWAY_URL", "").strip()
    url = os.getenv("STOCK_LOBSTER_WECHAT_PUSH_URL", "").strip()
    token = os.getenv("STOCK_LOBSTER_WECHAT_PUSH_TOKEN", "").strip()
    if not url and base_url:
        url = f"{base_url.rstrip('/')}/internal/wechat/send-text"
    if not url or not token:
        return False, "missing real wechat push env"

    data = compact_json({"openid": openid, "content": content}).encode("utf-8")
    request = url_request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with url_request.urlopen(request, timeout=15) as response:
            body = response.read().decode("utf-8", errors="replace")
            if 200 <= response.status < 300:
                try:
                    payload = json.loads(body)
                except json.JSONDecodeError:
                    payload = {}
                if payload.get("ok") is False:
                    return False, str(payload.get("error") or body[:300])
                return True, "wechat gateway"
            return False, body[:300]
    except url_error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(body)
            detail = payload.get("error") or payload.get("detail") or body[:300]
        except json.JSONDecodeError:
            detail = body[:300]
        return False, f"wechat gateway {exc.code}: {detail}"
    except (url_error.URLError, TimeoutError) as exc:
        return False, f"wechat gateway request failed: {exc}"


def fetch_remote_wechat_users() -> tuple[list[dict[str, Any]], str]:
    base_url = os.getenv("STOCK_LOBSTER_WECHAT_GATEWAY_URL", "").strip()
    token = os.getenv("STOCK_LOBSTER_WECHAT_PUSH_TOKEN", "").strip()
    if not base_url or not token:
        return [], "missing gateway env"
    request = url_request.Request(
        f"{base_url.rstrip('/')}/internal/wechat/recent-users",
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    try:
        with url_request.urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except url_error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return [], f"wechat gateway {exc.code}: {body[:160]}"
    except (url_error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return [], f"wechat gateway request failed: {exc}"
    if payload.get("ok") is False:
        return [], str(payload.get("error") or "gateway error")
    users = payload.get("users") if isinstance(payload.get("users"), list) else []
    return users, "wechat gateway"


def send_wechat_notification(user_id: str, subject: str, content: str, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    binding = get_wechat_binding(safe_user_id)
    if not binding:
        notice = record_notification(
            user_id=safe_user_id,
            channel="wechat",
            recipient="",
            subject=subject,
            content=content,
            status="failed",
            meta={**(meta or {}), "detail": "wechat not bound"},
        )
        return {"ok": False, "detail": "wechat not bound", "notification": notice}

    pushed, detail = send_real_wechat_text(binding["openid"], content)
    status = "sent" if pushed else "mock_sent"
    if detail != "missing real wechat push env" and not pushed:
        status = "failed"
    notice = record_notification(
        user_id=safe_user_id,
        channel="wechat",
        recipient=binding["openid"],
        subject=subject,
        content=content,
        status=status,
        meta={**(meta or {}), "detail": detail},
    )
    return {"ok": pushed or status == "mock_sent", "detail": detail, "notification": notice}


def list_notifications(user_id: str, limit: int = 20) -> list[dict[str, Any]]:
    safe_user_id = normalize_user_id(user_id)
    with connect() as conn:
        rows = conn.execute(
            """
            select * from notification_outbox
            where user_id = ?
            order by created_at desc, rowid desc
            limit ?
            """,
            (safe_user_id, max(1, min(int(limit or 20), 80))),
        ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        try:
            item["meta"] = json.loads(item.get("meta") or "{}")
        except json.JSONDecodeError:
            item["meta"] = {}
        items.append(item)
    return items


def wechat_status(user_id: str) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    binding = get_wechat_binding(safe_user_id)
    with connect() as conn:
        ticket = conn.execute(
            """
            select code, user_id, status, created_at, expires_at
            from wechat_bind_tickets
            where user_id = ? and status = 'pending'
            order by created_at desc
            limit 1
            """,
            (safe_user_id,),
        ).fetchone()
    pending_ticket = dict(ticket) if ticket else None
    if pending_ticket:
        try:
            if datetime.strptime(pending_ticket["expires_at"], "%Y-%m-%d %H:%M:%S") < datetime.now():
                pending_ticket["status"] = "expired"
        except ValueError:
            pending_ticket["status"] = "expired"
    try:
        remote_users, remote_detail = fetch_remote_wechat_users()
    except Exception as exc:
        remote_users, remote_detail = [], str(exc)
    return {
        "user": next((user for user in DEV_USERS if user["id"] == safe_user_id), DEV_USERS[0]),
        "users": DEV_USERS,
        "binding": binding,
        "bindings": list_wechat_bindings(),
        "remote_users": remote_users,
        "remote_detail": remote_detail,
        "pending_ticket": pending_ticket,
        "notifications": list_notifications(safe_user_id),
    }


def market_indices() -> list[dict[str, Any]]:
    try:
        return fetch_eastmoney_indices()
    except Exception:
        return []


def market_sectors() -> list[dict[str, Any]]:
    try:
        return fetch_eastmoney_sectors()
    except Exception:
        return []


def get_account() -> dict[str, Any]:
    with connect() as conn:
        cash = conn.execute("select cash from account where id = 1").fetchone()["cash"]
        rows = conn.execute("select * from positions order by symbol").fetchall()
        trades = conn.execute("select * from trades order by created_at desc limit 20").fetchall()

    positions = []
    market_value = 0.0
    for row in rows:
        quote = get_quote(row["symbol"])
        value = quote["price"] * row["quantity"]
        market_value += value
        positions.append(
            {
                "symbol": row["symbol"],
                "name": quote["name"],
                "quantity": row["quantity"],
                "avg_cost": row["avg_cost"],
                "price": quote["price"],
                "market_value": round(value, 2),
                "pnl": round((quote["price"] - row["avg_cost"]) * row["quantity"], 2),
            }
        )

    return {
        "cash": round(cash, 2),
        "market_value": round(market_value, 2),
        "equity": round(cash + market_value, 2),
        "positions": positions,
        "trades": [dict(row) for row in trades],
    }


def metric_value(alert: sqlite3.Row, quote: dict[str, Any]) -> float:
    metric = alert["metric"]
    if metric == "ma20_break":
        return to_float(quote.get("ma20"), quote["price"])
    if metric == "small_order_burst_proxy":
        volume_score = to_float(quote.get("volume_ratio"), 1.0)
        momentum_score = abs(to_float(quote.get("change_percent"), 0.0)) / 2.0
        return max(volume_score, momentum_score)
    return to_float(quote.get(metric), quote["price"])


def alert_triggered(alert: sqlite3.Row, quote: dict[str, Any]) -> tuple[bool, float]:
    value = metric_value(alert, quote)
    threshold = to_float(alert["threshold"])
    if alert["condition"] == "above":
        return value >= threshold, value
    return value <= threshold, value


def send_email_notification(subject: str, body: str) -> bool:
    host = os.getenv("STOCK_LOBSTER_SMTP_HOST")
    username = os.getenv("STOCK_LOBSTER_SMTP_USER")
    password = os.getenv("STOCK_LOBSTER_SMTP_PASSWORD")
    recipient = os.getenv("STOCK_LOBSTER_EMAIL_TO")
    if not all([host, username, password, recipient]):
        return False

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = username
    message["To"] = recipient
    message.set_content(body)
    port = int(os.getenv("STOCK_LOBSTER_SMTP_PORT", "465"))
    with smtplib.SMTP_SSL(host, port, timeout=10) as smtp:
        smtp.login(username, password)
        smtp.send_message(message)
    return True


def post_json_webhook(url: str, payload: dict[str, Any]) -> bool:
    if not url:
        return False
    data = compact_json(payload).encode("utf-8")
    req = url_request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with url_request.urlopen(req, timeout=10) as response:
        return 200 <= response.status < 300


def send_channel_notifications(channels: list[str], payload: dict[str, Any]) -> list[dict[str, Any]]:
    subject = f"进宝股票工作台盯盘提醒：{payload['symbol']}"
    body = f"{payload['message']}\n触发时间：{payload['triggered_at']}"
    user_id = normalize_user_id(payload.get("user_id"))
    results = []
    for channel in channels:
        ok = True
        detail = "queued"
        try:
            if channel == "browser":
                detail = "websocket"
            elif channel == "email":
                ok = send_email_notification(subject, body)
                detail = "smtp" if ok else "missing email env"
            elif channel == "wechat":
                result = send_wechat_notification(
                    user_id,
                    subject,
                    body,
                    {
                        "symbol": payload["symbol"],
                        "alert_id": payload["alert_id"],
                        "triggered_at": payload["triggered_at"],
                    },
                )
                ok = bool(result["ok"])
                detail = str(result["detail"])
            elif channel == "sms":
                ok = post_json_webhook(
                    os.getenv("STOCK_LOBSTER_SMS_WEBHOOK", ""),
                    {"title": subject, "content": body, "symbol": payload["symbol"]},
                )
                detail = "webhook" if ok else "missing sms webhook"
        except Exception as exc:
            ok = False
            detail = str(exc)
        results.append({"channel": channel, "ok": ok, "detail": detail})
    return results


def build_ai_answer(symbol: str, question: str) -> str:
    quote = get_quote(symbol)
    try:
        history = get_history(symbol)
    except HTTPException:
        history = []
    recent = history[-6:]
    avg_volume = sum(item["volume"] for item in recent[:-1]) / max(1, len(recent) - 1)
    volume_ratio = recent[-1]["volume"] / avg_volume if recent and avg_volume else None
    direction = "偏强" if quote["change_percent"] >= 0 else "偏弱"
    ma_state = quote["trend_label"]
    volume_text = f"最近成交量约为近5日均量的 {volume_ratio:.2f} 倍；" if volume_ratio else "历史成交量暂时不可用；"
    ma_text = (
        f"MA5={quote['ma5']:.2f}，MA20={quote['ma20']:.2f}。"
        if quote.get("ma5") is not None and quote.get("ma20") is not None
        else "均线数据暂时不可用。"
    )

    return (
        f"当前状态：{quote['name']}（{quote['symbol']}）现价 {quote['price']:.2f}，"
        f"涨跌幅 {quote['change_percent']:.2f}%，盘面短线{direction}，均线状态为“{ma_state}”。\n\n"
        f"关键依据：{volume_text}{ma_text}你的问题是“{question}”。\n\n"
        "风险点：如果价格跌回 MA20 下方且成交量继续放大，说明分歧增强；"
        "如果上涨但量能不足，也要防止冲高回落。\n\n"
        "可观察条件：先盯价格是否守住 MA20，同时观察成交量是否温和放大。"
        "这是一版基于行情规则的辅助诊断，不构成投资建议。"
    )


def build_ai_context(symbol: str) -> str:
    quote = get_quote(symbol)
    try:
        history = get_history(symbol)
    except HTTPException:
        history = []
    recent = history[-8:]
    closes = ", ".join(str(item["close"]) for item in recent[-5:])
    avg_volume = sum(item["volume"] for item in recent[:-1]) / max(1, len(recent) - 1)
    volume_ratio = recent[-1]["volume"] / avg_volume if recent and avg_volume else None
    ma_text = (
        f"MA5：{quote['ma5']:.2f}，MA20：{quote['ma20']:.2f}，均线状态：{quote['trend_label']}"
        if quote.get("ma5") is not None and quote.get("ma20") is not None
        else f"均线状态：{quote['trend_label']}"
    )
    close_text = closes or "历史收盘价暂时不可用"
    volume_text = f"{volume_ratio:.2f} 倍" if volume_ratio else "暂时不可用"
    return (
        f"股票：{quote['name']}（{quote['symbol']}）\n"
        f"现价：{quote['price']:.2f}，涨跌幅：{quote['change_percent']:.2f}%\n"
        f"{ma_text}\n"
        f"换手率：{quote['turnover_rate']:.2f}% ，量比：{quote['volume_ratio']:.2f}\n"
        f"近5个收盘价：{close_text}\n"
        f"最近成交量约为近7日均量的 {volume_text}"
    )


def extract_json_object(text: str) -> dict[str, Any] | None:
    content = str(text or "").strip()
    if not content:
        return None
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*", "", content, flags=re.IGNORECASE)
        content = re.sub(r"\s*```$", "", content)
    try:
        data = json.loads(content)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass

    start = content.find("{")
    end = content.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(content[start : end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def normalize_ai_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def build_ai_response_context(symbol: str) -> dict[str, Any]:
    quote = get_quote(symbol)
    return {
        "symbol": quote["symbol"],
        "name": quote["name"],
        "source": quote.get("source", "unknown"),
        "updated_at": quote.get("updated_at") or now_text(),
    }


def build_light_ai_response_context(symbol: str) -> dict[str, Any]:
    safe_symbol = normalize_symbol(symbol)
    return {
        "symbol": safe_symbol,
        "name": stock_name(safe_symbol),
        "source": "local",
        "updated_at": now_text(),
    }


def action_symbol(value: Any) -> str | None:
    symbol = "".join(ch for ch in str(value or "") if ch.isdigit())[:6]
    return symbol if len(symbol) == 6 else None


def safe_action_base(name: str, action: dict[str, Any]) -> dict[str, Any]:
    meta = AGENT_TOOLS.get(name, {})
    return {
        "action": name,
        "tool_label": meta.get("label", name),
        "risk": meta.get("risk", "medium"),
        "requires_confirmation": bool(meta.get("requires_confirmation")) or bool(action.get("requires_confirmation", False)),
    }


def safe_period(value: Any, default: str = "day") -> str:
    return normalize_history_period(str(value or default))


def safe_symbols(value: Any, fallback: str | None = None) -> list[str]:
    if isinstance(value, list):
        symbols = [action_symbol(item) for item in value]
    elif isinstance(value, str):
        symbols = [action_symbol(item) for item in re.split(r"[,，\s]+", value)]
    else:
        symbols = []
    clean = [symbol for symbol in symbols if symbol]
    fallback_symbol = action_symbol(fallback)
    if not clean and fallback_symbol:
        clean = [fallback_symbol]
    return clean[:20]


def safe_limit(value: Any, default: int = 20, minimum: int = 1, maximum: int = 200) -> int:
    return as_int(value, default, minimum, maximum)


def sanitize_ai_action(action: Any) -> dict[str, Any] | None:
    if not isinstance(action, dict):
        return None

    name = str(action.get("action") or "").strip()
    if name not in ALLOWED_AI_ACTIONS:
        return None

    if name == "show_view":
        view = str(action.get("view") or "").strip()
        view_aliases = {
            "配置": "settings",
            "配置页": "settings",
            "设置": "settings",
            "设置页": "settings",
            "研究": "research",
            "研究页": "research",
            "研究台": "research",
            "情报": "intel",
            "情报页": "intel",
            "资讯": "intel",
            "新闻": "intel",
            "行情": "market",
            "行情页": "market",
            "市场": "market",
        }
        view = view_aliases.get(view, view)
        if view not in {"market", "research", "intel", "settings"}:
            return None
        return {**safe_action_base(name, action), "view": view}

    if name == "clear_alerts":
        return {
            **safe_action_base(name, action),
            "scope": "current_user",
        }

    if name == "search_stock":
        keyword = str(action.get("keyword") or action.get("query") or "").strip()[:40]
        if not keyword:
            return None
        return {**safe_action_base(name, action), "keyword": keyword}

    if name in {"create_research_brief", "create_research_intent"}:
        symbols = safe_symbols(action.get("symbols"), action.get("symbol"))
        if name == "create_research_brief":
            mode = str(action.get("mode") or "daily").strip()
            if mode not in {"daily", "weekly"}:
                mode = "daily"
            return {**safe_action_base(name, action), "mode": mode, "symbols": symbols}
        lookback_bars = as_int(action.get("lookback_bars"), 260, 80, 1200)
        return {
            **safe_action_base(name, action),
            "symbols": symbols,
            "period": safe_period(action.get("period")),
            "lookback_bars": lookback_bars,
            "use_hermes": bool(action.get("use_hermes", True)),
        }

    if name in {"get_research_overview", "get_research_signals"}:
        safe_action = {
            **safe_action_base(name, action),
            "symbols": safe_symbols(action.get("symbols"), action.get("symbol")),
        }
        if name == "get_research_signals":
            safe_action["period"] = safe_period(action.get("period"), "day")
        return safe_action

    if name == "get_hermes_tasks":
        return safe_action_base(name, action)

    if name == "get_watchlist_intel":
        credibility = str(action.get("credibility") or "").strip().upper()
        safe_action = {
            **safe_action_base(name, action),
            "symbols": safe_symbols(action.get("symbols"), action.get("symbol")),
            "limit": safe_limit(action.get("limit"), 120, 1, 200),
        }
        if credibility in INTEL_CREDIBILITY:
            safe_action["credibility"] = credibility
        return safe_action

    if name == "collect_watchlist_intel":
        mode = str(action.get("mode") or "manual").strip().lower()
        if mode not in {"manual", "noon", "evening"}:
            mode = "manual"
        return {**safe_action_base(name, action), "mode": mode}

    if name in {"get_wechat_status", "get_notifications"}:
        safe_action = safe_action_base(name, action)
        if name == "get_notifications":
            safe_action["limit"] = safe_limit(action.get("limit"), 20, 1, 100)
        return safe_action

    if name in {"create_wechat_bind_code", "test_wechat_push", "unbind_wechat"}:
        safe_action = safe_action_base(name, action)
        if name == "test_wechat_push":
            safe_action["content"] = str(action.get("content") or "进宝股票工作台测试推送")[:240]
        return safe_action

    symbol = action_symbol(action.get("symbol"))
    if not symbol and name in {
        "show_stock",
        "get_quote",
        "get_history",
        "add_watchlist",
        "remove_watchlist",
        "create_alert",
        "run_backtest",
        "run_dow_trend",
        "paper_order",
    }:
        return None

    if name == "show_stock":
        panels = action.get("panels")
        safe_panels = [str(item) for item in panels if str(item) in {"quote", "chart", "alerts"}] if isinstance(panels, list) else []
        return {
            **safe_action_base(name, action),
            "symbol": symbol,
            "panels": safe_panels or ["quote", "chart", "alerts"],
        }

    if name in {"get_quote", "add_watchlist", "remove_watchlist"}:
        return {**safe_action_base(name, action), "symbol": symbol}

    if name == "get_history":
        return {**safe_action_base(name, action), "symbol": symbol, "period": safe_period(action.get("period"), "day")}

    if name == "run_backtest":
        strategy = action.get("strategy") if isinstance(action.get("strategy"), dict) else {}
        strategy_type = str(strategy.get("type") or action.get("strategy_type") or "ma_cross")
        if strategy_type not in {"ma_cross", "rsi_reversion", "macd_trend", "boll_breakout"}:
            strategy_type = "ma_cross"
        return {
            **safe_action_base(name, action),
            "symbol": symbol,
            "period": safe_period(action.get("period"), "day"),
            "strategy": {"type": strategy_type},
        }

    if name == "run_dow_trend":
        return {
            **safe_action_base(name, action),
            "symbol": symbol,
            "period": safe_period(action.get("period"), "day"),
            "lookback_bars": safe_limit(action.get("lookback_bars"), 120, 60, 260),
            "projection_bars": safe_limit(action.get("projection_bars"), 18, 6, 36),
            "pivot_window": safe_limit(action.get("pivot_window"), 4, 2, 8),
        }

    if name == "paper_order":
        side = str(action.get("side") or "").strip()
        if side not in {"buy", "sell"}:
            return None
        quantity = as_int(action.get("quantity"), 0, 1, 1000000)
        return {**safe_action_base(name, action), "symbol": symbol, "side": side, "quantity": quantity}

    metric = str(action.get("metric") or "").strip()
    condition = str(action.get("condition") or "").strip()
    if name == "create_alert" and metric in ALLOWED_ALERT_METRICS and condition in ALLOWED_ALERT_CONDITIONS:
        try:
            threshold = round(float(action.get("threshold")), 2)
        except (TypeError, ValueError):
            return None
        channels = parse_channels(action.get("channels"))
        try:
            cooldown_minutes = int(action.get("cooldown_minutes", 30))
        except (TypeError, ValueError):
            cooldown_minutes = 30
        cooldown_minutes = min(max(cooldown_minutes, 1), 1440)
        safe_action = {
            **safe_action_base(name, action),
            "symbol": symbol,
            "metric": metric,
            "condition": condition,
            "threshold": threshold,
            "unit": str(action.get("unit") or ""),
            "channels": channels,
            "cooldown_minutes": cooldown_minutes,
        }
        if action.get("label"):
            safe_action["label"] = str(action["label"])[:80]
        if action.get("note"):
            safe_action["note"] = str(action["note"])[:240]
        return safe_action

    return None


def sanitize_ai_actions(actions: Any) -> list[dict[str, Any]]:
    if not isinstance(actions, list):
        return []

    safe_actions: list[dict[str, Any]] = []
    seen: set[str] = set()
    for action in actions[:8]:
        safe_action = sanitize_ai_action(action)
        if not safe_action:
            continue
        key = compact_json(safe_action)
        if key in seen:
            continue
        seen.add(key)
        safe_actions.append(safe_action)
    return safe_actions


def infer_agent_actions(question: str, fallback_symbol: str) -> list[dict[str, Any]]:
    text = str(question or "").strip()
    if not text:
        return []

    symbol = explicit_symbol_from_text_fast(text) or action_symbol(fallback_symbol)
    lowered = text.lower()
    actions: list[dict[str, Any]] = []

    def add(action: dict[str, Any]) -> None:
        safe_action = sanitize_ai_action(action)
        if not safe_action:
            return
        if compact_json(safe_action) not in {compact_json(item) for item in actions}:
            actions.append(safe_action)

    if any(word in text for word in ("配置页", "设置页", "配置", "设置")):
        add({"action": "show_view", "view": "settings"})
    if any(word in text for word in ("研究页", "研究台", "研究面板")):
        add({"action": "show_view", "view": "research"})
    if any(word in text for word in ("情报页", "情报", "资讯", "新闻")):
        add({"action": "show_view", "view": "intel"})
    if any(word in text for word in ("行情页", "市场页", "市场")):
        add({"action": "show_view", "view": "market"})

    if any(word in text for word in ("打开", "切到", "展示", "查看")) and symbol:
        if any(word in text for word in ("股票", "行情", "走势", "k线", "K线", "分时")):
            add({"action": "show_stock", "symbol": symbol})

    if any(word in text for word in ("搜索", "查找")):
        keyword = SYMBOL_RE.sub("", text).strip(" ，,。")
        if keyword:
            add({"action": "search_stock", "keyword": keyword[:40]})

    if any(word in text for word in ("实时报价", "实时行情", "最新价", "现价", "读取行情")) and symbol:
        add({"action": "get_quote", "symbol": symbol})
    if any(word in text for word in ("k线", "K线", "历史行情", "读取历史")) and symbol:
        add({"action": "get_history", "symbol": symbol, "period": "day"})

    if any(word in text for word in ("生成简报", "研究简报", "复盘")):
        add({"action": "create_research_brief", "symbols": [symbol] if symbol else []})
    if any(word in text for word in ("研究意图", "研究任务")):
        add({"action": "create_research_intent", "symbols": [symbol] if symbol else [], "use_hermes": True})
    if any(word in text for word in ("研究概览", "研究台概览")):
        add({"action": "get_research_overview", "symbols": [symbol] if symbol else []})
    if any(word in text for word in ("研究信号", "信号列表", "技术信号")):
        add({"action": "get_research_signals", "symbols": [symbol] if symbol else []})
    if any(word in text for word in ("道琼斯法则", "道氏理论", "道氏法则", "道氏趋势")) and symbol:
        add({"action": "show_view", "view": "research"})
        add({"action": "run_dow_trend", "symbol": symbol})
    elif any(word in text for word in ("回测", "验证策略")) and symbol:
        strategy_type = "ma_cross"
        if "macd" in lowered:
            strategy_type = "macd_trend"
        elif "rsi" in lowered:
            strategy_type = "rsi_reversion"
        elif any(word in text for word in ("布林", "boll", "BOLL")):
            strategy_type = "boll_breakout"
        add({"action": "run_backtest", "symbol": symbol, "strategy": {"type": strategy_type}})

    if any(word in text for word in ("hermes任务", "hermes 任务", "智能体任务", "任务列表")):
        add({"action": "get_hermes_tasks"})
    if any(word in text for word in ("自选情报", "情报扫描", "读取情报")):
        add({"action": "show_view", "view": "intel"})
        add({"action": "get_watchlist_intel", "symbols": [symbol] if symbol else [], "limit": 120})
    if any(word in text for word in ("采集情报", "扫描情报", "手动采集")):
        add({"action": "show_view", "view": "intel"})
        add({"action": "collect_watchlist_intel", "mode": "manual"})

    if any(word in text for word in ("加入自选", "加自选")) and symbol:
        add({"action": "add_watchlist", "symbol": symbol})
    if any(word in text for word in ("移出自选", "删除自选", "取消自选")) and symbol:
        add({"action": "remove_watchlist", "symbol": symbol, "requires_confirmation": True})

    if any(word in text for word in ("微信绑定码", "绑定码")):
        add({"action": "create_wechat_bind_code"})
    if any(word in text for word in ("微信状态", "绑定状态")):
        add({"action": "get_wechat_status"})
    if any(word in text for word in ("测试微信推送", "微信测试推送", "测试推送")):
        add({"action": "test_wechat_push"})
    if any(word in text for word in ("通知记录", "消息记录", "最近通知")):
        add({"action": "get_notifications", "limit": 20})

    return actions[:8]


def build_inferred_action_reply(actions: list[dict[str, Any]]) -> str:
    labels = [str(action.get("tool_label") or action.get("action")) for action in actions]
    action_text = "、".join(labels) if labels else "网页工具"
    return (
        "**结论**\n"
        f"已识别为网页工具指令，将执行：{action_text}。\n\n"
        "**依据**\n"
        "- 这类请求属于页面切换、数据读取或工具运行，不需要等待外部模型生成长文本。\n"
        "- 高风险动作会保留为建议，不会自动执行。\n\n"
        "**风险**\n"
        "- 工具结果取决于本地后端接口和当前行情数据源状态。\n\n"
        "**下一步**\n"
        "我会把动作交给 Hermes Agent 工具轨迹执行，并在面板里显示结果。"
    )


def build_recent_chat_context(messages: list[dict[str, Any]], current_question: str) -> str:
    lines: list[str] = []
    current_text = str(current_question or "").strip()
    for message in messages[-8:]:
        content = str(message.get("content") or "").strip()
        if not content or content == current_text:
            continue
        role = "用户" if message.get("role") == "user" else "AI"
        lines.append(f"{role}：{content[:300]}")
    return "\n".join(lines) or "暂无"


def build_ai_command_payload(symbol: str, question: str, recent_messages: list[dict[str, Any]]) -> dict[str, Any]:
    tools_text = json.dumps(agent_tool_specs(), ensure_ascii=False, indent=2)
    return {
        "model": AI_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "你是进宝股票工作台里的股票辅助分析助手，必须使用中文。"
                    "你现在以 Hermes Agent 工具编排方式工作，负责理解用户意图，并决定是否输出网页工具动作。"
                    "程序不会再用关键词判断用户指令，所以只有你返回 actions 时前端才会执行动作。"
                    "普通解释、行情分析、走势讨论、风险说明时可以只回答，actions 返回空数组。"
                    "当用户明确要求打开页面、读取数据、生成简报、运行回测、创建规则、微信操作等网页能力时，返回匹配工具 action。"
                    "不要承诺收益，不给确定性买卖结论。"
                    "你必须只输出 JSON 对象，不要输出 JSON 以外的文字。"
                    "answer 字段必须使用 Markdown，优先按 **结论**、**依据**、**风险**、**下一步** 四段组织。"
                    "缺少资金流、财报、业务数据时要明确说明缺口，不能编造。"
                    "高风险工具必须设置 requires_confirmation:true。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"可用网页工具注册表：\n{tools_text}\n\n"
                    "输出格式必须是：\n"
                    '{"answer":"**结论**\\n...\\n\\n**依据**\\n- ...\\n\\n**风险**\\n- ...\\n\\n**下一步**\\n...","actions":[{"action":"show_stock","symbol":"600021"}]}\n\n'
                    "判断规则：\n"
                    "- 用户说“打开/切到/展示行情”时返回 show_stock，并可加 show_view:market。\n"
                    "- 用户说“配置页/设置页”时返回 show_view，view 必须为 settings；“研究页/研究台”对应 research；“行情页/市场”对应 market。\n"
                    "- 用户说“生成简报/复盘”时返回 create_research_brief。\n"
                    "- 用户说“回测/验证策略”时返回 run_backtest。\n"
                    "- 用户说“道琼斯法则/道氏理论/道氏法则/道氏趋势”时，返回 show_view:research 和 run_dow_trend，不要派发 run_backtest。\n"
                    "- 用户说“研究概览/研究信号/Hermes 任务/自选情报/采集情报/通知记录/微信状态”时，返回对应工具。\n"
                    "- 用户说“研究意图/研究任务”时返回 create_research_intent。\n"
                    "- 用户说“微信绑定码/测试推送”时返回对应微信工具。\n"
                    "- 删除、清空、解绑、下单等高风险操作必须 requires_confirmation:true。\n"
                    "- 用户要求动作但缺少必要条件时，不要猜，actions 返回 []，在 answer 中追问。\n"
                    "- symbol 必须是 6 位股票代码；如果当前行情上下文已经给出股票代码，可以使用该代码。\n"
                    "- channels 只能从 browser、email、wechat、sms 中选择；默认 browser。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"当前行情上下文：\n{build_ai_context(symbol)}\n\n"
                    f"最近对话：\n{build_recent_chat_context(recent_messages, question)}\n\n"
                    f"用户本轮输入：{question}"
                ),
            },
        ],
    }


def fallback_ai_command(symbol: str, question: str) -> dict[str, Any]:
    return {
        "type": "stock_lobster.command",
        "version": "2.0",
        "reply": build_ai_answer(symbol, question),
        "actions": infer_agent_actions(question, symbol),
        "warnings": [],
        "context": build_ai_response_context(symbol),
    }


def call_ai_command_model(symbol: str, question: str, recent_messages: list[dict[str, Any]]) -> dict[str, Any]:
    inferred_actions = infer_agent_actions(question, symbol)
    if inferred_actions:
        return {
            "type": "stock_lobster.command",
            "version": "2.0",
            "reply": build_inferred_action_reply(inferred_actions),
            "actions": inferred_actions,
            "warnings": [],
            "context": build_light_ai_response_context(symbol),
        }

    api_key = os.getenv("STOCK_LOBSTER_AI_API_KEY")
    if not api_key:
        return fallback_ai_command(symbol, question)

    payload = build_ai_command_payload(symbol, question, recent_messages)
    data = compact_json(payload).encode("utf-8")
    req = url_request.Request(
        f"{AI_BASE_URL.rstrip('/')}/v1/chat/completions",
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with url_request.urlopen(req, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (url_error.URLError, TimeoutError, json.JSONDecodeError):
        return fallback_ai_command(symbol, question)

    choices = result.get("choices") or []
    content = choices[0].get("message", {}).get("content", "") if choices else ""
    parsed = extract_json_object(content)
    if not parsed:
        reply = normalize_ai_text(content) or build_ai_answer(symbol, question)
        return {
            "type": "stock_lobster.command",
            "version": "2.0",
            "reply": reply,
            "actions": [],
            "warnings": [],
            "context": build_ai_response_context(symbol),
        }

    reply = normalize_ai_text(parsed.get("answer")) or build_ai_answer(symbol, question)
    raw_actions = parsed.get("actions")
    actions = sanitize_ai_actions(raw_actions)
    if not actions:
        actions = infer_agent_actions(question, symbol)
    warnings = []
    if isinstance(raw_actions, list) and len(actions) < len(raw_actions):
        warnings.append(
            {
                "action": "validation_warning",
                "status": "failed",
                "label": f"{len(raw_actions) - len(actions)} 个 AI 动作未执行",
                "detail": "字段不完整或不在允许动作范围内。",
            }
        )
    return {
        "type": "stock_lobster.command",
        "version": "2.0",
        "reply": reply,
        "actions": actions,
        "warnings": warnings,
        "context": build_ai_response_context(symbol),
    }


class WatchlistIn(BaseModel):
    symbol: str


class AlertIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    symbol: str
    metric: str = Field(default="price")
    condition: str = Field(default="above")
    threshold: float
    channels: list[str] = Field(default_factory=lambda: DEFAULT_CHANNELS.copy())
    cooldown_minutes: int = Field(default=30, ge=1, le=1440)


class OrderIn(BaseModel):
    symbol: str
    side: str
    quantity: int = Field(gt=0)


class DiagnoseIn(BaseModel):
    symbol: str
    question: str
    user_id: str = Field(default=DEFAULT_USER_ID)
    project_id: str = Field(default=DEFAULT_CHAT_PROJECT_ID)


class ChatMessageIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    project_id: str = Field(default=DEFAULT_CHAT_PROJECT_ID)
    role: str
    content: str
    actions: list[dict[str, Any]] = Field(default_factory=list)
    symbol: Optional[str] = None


class ChatProjectIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    name: Optional[str] = None


class ResearchConfigIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    config: dict[str, Any] = Field(default_factory=dict)


class ResearchBacktestIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    symbol: str
    period: str = Field(default="day")
    strategy: dict[str, Any] = Field(default_factory=dict)


class ResearchDowTrendIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    symbol: str
    period: str = Field(default="day")
    lookback_bars: int = Field(default=120, ge=60, le=260)
    projection_bars: int = Field(default=18, ge=6, le=36)
    pivot_window: int = Field(default=4, ge=2, le=8)


class ResearchBriefIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    symbols: list[str] = Field(default_factory=list)
    mode: str = Field(default="daily")


class ResearchIntentIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    symbols: list[str] = Field(default_factory=list)
    period: str = Field(default="day")
    lookback_bars: int = Field(default=80, ge=40, le=260)
    use_hermes: bool = Field(default=True)


class IntelCollectIn(BaseModel):
    mode: str = Field(default="manual")


class LegacyImportIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    project_id: str = Field(default=DEFAULT_CHAT_PROJECT_ID)
    source_dir: Optional[str] = None
    include_non_stock: bool = Field(default=False)


class WechatBindCodeIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)


class WechatSimulateMessageIn(BaseModel):
    open_id: str
    content: str


class WechatUnbindIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)


class WechatTestPushIn(BaseModel):
    user_id: str = Field(default=DEFAULT_USER_ID)
    content: str = Field(default="进宝股票工作台公众号推送测试")


class ConnectionManager:
    def __init__(self) -> None:
        self.connections: dict[WebSocket, str] = {}

    async def connect(self, websocket: WebSocket, user_id: str) -> None:
        await websocket.accept()
        self.connections[websocket] = normalize_user_id(user_id)

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.pop(websocket, None)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        target_user_id = normalize_user_id(payload.get("user_id"))
        for websocket, user_id in list(self.connections.items()):
            if user_id != target_user_id:
                continue
            try:
                await websocket.send_json(payload)
            except Exception:
                stale.append(websocket)
        for websocket in stale:
            self.disconnect(websocket)


manager = ConnectionManager()


async def alert_loop() -> None:
    while True:
        await asyncio.sleep(12)
        alerts = []
        with connect() as conn:
            rows = conn.execute("select * from alerts where enabled = 1").fetchall()
            for row in rows:
                quote = get_quote(row["symbol"])
                triggered, value = alert_triggered(row, quote)
                if not triggered:
                    continue
                last = row["last_triggered_at"]
                if last:
                    last_time = datetime.strptime(last, "%Y-%m-%d %H:%M:%S")
                    if datetime.now() - last_time < timedelta(minutes=int(row["cooldown_minutes"])):
                        continue
                timestamp = now_text()
                conn.execute(
                    "update alerts set last_triggered_at = ? where id = ?",
                    (timestamp, row["id"]),
                )
                channels = parse_channels(row["channels"])
                payload = {
                    "alert_id": row["id"],
                    "user_id": row["user_id"],
                    "symbol": row["symbol"],
                    "triggered_at": timestamp,
                    "channels": channels,
                    "message": (
                        f"{METRIC_LABELS.get(row['metric'], row['metric'])}"
                        f"已{CONDITION_LABELS.get(row['condition'], row['condition'])}"
                        f"{row['threshold']}，当前值 {value:.2f}"
                    ),
                }
                payload["deliveries"] = send_channel_notifications(channels, payload)
                alerts.append(payload)
            conn.commit()

        for payload in alerts:
            await manager.broadcast(payload)


async def intel_schedule_loop() -> None:
    last_run_key = ""
    schedule = {"12:10": "noon", "20:30": "evening"}
    while True:
        await asyncio.sleep(60)
        current = datetime.now(CHINA_TZ) if ZoneInfo else datetime.now()
        time_key = current.strftime("%H:%M")
        if time_key not in schedule:
            continue
        run_key = f"{current.strftime('%Y-%m-%d')} {time_key}"
        if run_key == last_run_key:
            continue
        last_run_key = run_key
        mode = schedule[time_key]
        await asyncio.to_thread(run_watchlist_intel_collection, mode)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    alert_task = asyncio.create_task(alert_loop())
    intel_task = asyncio.create_task(intel_schedule_loop())
    try:
        yield
    finally:
        alert_task.cancel()
        intel_task.cancel()


app = FastAPI(title="进宝股票工作台 API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^http://(localhost|127\.0\.0\.1):(5173|5174|518[0-9])$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/overview")
def overview(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    return {
        "watchlist": list_watchlist(),
        "alerts": list_alerts(safe_user_id),
        "indices": market_indices(),
        "sectors": market_sectors(),
        "account": get_account(),
        "user": next((user for user in DEV_USERS if user["id"] == safe_user_id), DEV_USERS[0]),
        "users": DEV_USERS,
        "wechat": wechat_status(safe_user_id),
    }


@app.get("/api/agent/tools")
def api_agent_tools() -> dict[str, Any]:
    return {
        "items": agent_tool_specs(),
        "policy": {
            "auto_execute": ["low", "medium"],
            "require_confirmation": ["high"],
            "note": "高风险工具必须由前端展示为建议，不自动执行。",
        },
    }


@app.get("/api/research/config")
def api_research_config(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    config = get_research_config(safe_user_id)
    return {
        "user_id": safe_user_id,
        "config": config,
        "capabilities": research_capabilities(config),
        "hermes_tasks": build_hermes_tasks(config),
    }


@app.put("/api/research/config")
def api_save_research_config(payload: ResearchConfigIn) -> dict[str, Any]:
    safe_user_id = normalize_user_id(payload.user_id)
    config = save_research_config(safe_user_id, payload.config)
    return {
        "ok": True,
        "user_id": safe_user_id,
        "config": config,
        "capabilities": research_capabilities(config),
        "hermes_tasks": build_hermes_tasks(config),
    }


@app.get("/api/research/integrations")
def api_research_integrations(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    config = get_research_config(user_id)
    return {"items": research_capabilities(config)["items"], "qlib": research_capabilities(config)["qlib"]}


@app.get("/api/research/tools/snapshot")
def api_research_tools_snapshot(
    user_id: str = DEFAULT_USER_ID,
    symbol: str = "600519",
) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    safe_symbol = normalize_symbol(symbol)
    config = get_research_config(safe_user_id)
    capabilities = research_capabilities(config)
    hermes = capabilities.get("hermes", {})
    agent = hermes.get("agent", {}) if isinstance(hermes.get("agent"), dict) else {}
    api_key_env = str(agent.get("api_key_env") or "STOCK_LOBSTER_AI_API_KEY")
    use_cli_runtime = bool(agent.get("use_cli_runtime"))
    api_key_present = bool(os.getenv(api_key_env))
    return {
        "user_id": safe_user_id,
        "symbol": safe_symbol,
        "qlib": qlib_snapshot(safe_symbol, config),
        "openbb": openbb_status(),
        "capabilities": capabilities,
        "hermes": {
            **hermes,
            "api_key_env": api_key_env,
            "api_key_present": api_key_present,
            "use_cli_runtime": use_cli_runtime,
            "runtime": "hermes-cli" if use_cli_runtime and hermes.get("available") else "local-llm",
            "fallback": not api_key_present,
            "message": "Hermes CLI 已接入" if hermes.get("available") else "Hermes CLI 未检测，使用本地量价推演",
        },
        "updated_at": now_text(),
    }


@app.get("/api/research/signals")
def api_research_signals(
    user_id: str = DEFAULT_USER_ID,
    symbols: Optional[str] = None,
    period: Optional[str] = None,
) -> dict[str, Any]:
    config = get_research_config(user_id)
    selected = research_symbols(config, symbols)
    return {
        "items": build_research_signals(selected, config, period),
        "symbols": selected,
        "period": normalize_history_period(period or config.get("data", {}).get("history_period")),
        "updated_at": now_text(),
    }


@app.get("/api/research/overview")
def api_research_overview(
    user_id: str = DEFAULT_USER_ID,
    symbols: Optional[str] = None,
) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    config = get_research_config(safe_user_id)
    selected = research_symbols(config, symbols)
    signals = build_research_signals(selected, config)
    indices = market_indices()
    brief = build_research_brief(signals, indices, config)
    return {
        "user_id": safe_user_id,
        "symbols": selected,
        "signals": signals,
        "brief": brief,
        "capabilities": research_capabilities(config),
        "hermes_tasks": build_hermes_tasks(config),
        "updated_at": now_text(),
    }


@app.post("/api/research/backtest")
def api_research_backtest(payload: ResearchBacktestIn) -> dict[str, Any]:
    config = get_research_config(payload.user_id)
    symbol = normalize_symbol(payload.symbol)
    period = normalize_history_period(payload.period)
    history = get_history(symbol, period)
    return run_backtest(symbol, history, payload.strategy, config)


@app.post("/api/research/dow-trend")
def api_research_dow_trend(payload: ResearchDowTrendIn) -> dict[str, Any]:
    config = get_research_config(payload.user_id)
    symbol = normalize_symbol(payload.symbol)
    period = normalize_history_period(payload.period)
    history = get_history(symbol, period)
    return analyze_dow_trend(
        symbol,
        history,
        config,
        period=period,
        lookback_bars=payload.lookback_bars,
        projection_bars=payload.projection_bars,
        pivot_window=payload.pivot_window,
    )


@app.post("/api/research/brief")
def api_research_brief(payload: ResearchBriefIn) -> dict[str, Any]:
    config = get_research_config(payload.user_id)
    symbols = payload.symbols or research_symbols(config, include_watchlist=True)
    selected = parse_symbol_list(symbols)
    if not selected:
        selected = research_symbols(config)
    signals = build_research_signals(selected, config)
    brief = build_research_brief(signals, market_indices(), config, payload.mode)
    return {"brief": brief, "signals": signals, "symbols": selected}


@app.post("/api/research/intent")
def api_research_intent(payload: ResearchIntentIn) -> dict[str, Any]:
    config = get_research_config(payload.user_id)
    selected = parse_symbol_list(payload.symbols)
    if not selected:
        selected = research_symbols(config, include_watchlist=True)
    safe_period = normalize_history_period(payload.period)
    return {
        "items": build_research_intents(
            selected,
            config,
            safe_period,
            payload.lookback_bars,
            payload.use_hermes,
        ),
        "symbols": selected,
        "period": safe_period,
        "enabled": bool(config.get("hermes", {}).get("enabled")),
        "updated_at": now_text(),
    }


@app.get("/api/research/hermes/tasks")
def api_research_hermes_tasks(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    config = get_research_config(user_id)
    return {"items": build_hermes_tasks(config), "enabled": bool(config.get("hermes", {}).get("enabled"))}


@app.get("/api/intel/watchlist")
def api_watchlist_intel(
    symbols: Optional[str] = None,
    credibility: Optional[str] = None,
    limit: int = 120,
) -> dict[str, Any]:
    selected = parse_symbol_list(symbols) if symbols else [item["symbol"] for item in list_watchlist()]
    items = list_intel_items(selected, credibility, limit)
    grouped = {key: [] for key in INTEL_CREDIBILITY}
    by_symbol = {
        symbol: {
            "symbol": symbol,
            "name": stock_name(symbol),
            "items": [],
            "groups": {key: [] for key in INTEL_CREDIBILITY},
        }
        for symbol in selected
    }
    for item in items:
        grouped.setdefault(item["credibility"], []).append(item)
        symbol_bucket = by_symbol.setdefault(
            item["symbol"],
            {
                "symbol": item["symbol"],
                "name": item.get("name") or stock_name(item["symbol"]),
                "items": [],
                "groups": {key: [] for key in INTEL_CREDIBILITY},
            },
        )
        if item.get("name"):
            symbol_bucket["name"] = item["name"]
        symbol_bucket["items"].append(item)
        symbol_bucket["groups"].setdefault(item["credibility"], []).append(item)
    return {
        "items": items,
        "groups": grouped,
        "by_symbol": by_symbol,
        "credibility": INTEL_CREDIBILITY,
        "symbols": selected,
        "runs": list_intel_runs(6),
        "schedule": [
            {"mode": "noon", "time": "12:10", "label": "午间自选股情报扫描"},
            {"mode": "evening", "time": "20:30", "label": "晚间自选股情报扫描"},
        ],
        "updated_at": now_text(),
    }


@app.post("/api/intel/collect")
def api_collect_watchlist_intel(payload: IntelCollectIn) -> dict[str, Any]:
    safe_mode = str(payload.mode or "manual")[:32]
    return run_watchlist_intel_collection(safe_mode)


@app.get("/api/intel/runs")
def api_intel_runs(limit: int = 20) -> dict[str, Any]:
    return {"items": list_intel_runs(limit), "updated_at": now_text()}


@app.get("/api/stocks/search")
def stocks_search(q: str = "") -> dict[str, Any]:
    return {"items": search_stocks(q)}


@app.get("/api/stocks/{symbol}/quote")
def stock_quote(symbol: str) -> dict[str, Any]:
    return get_quote(symbol)


@app.get("/api/stocks/{symbol}/history")
def stock_history(symbol: str, period: str = "day") -> dict[str, Any]:
    safe_period = normalize_history_period(period)
    items, source = get_history_with_source(symbol, safe_period)
    message = None
    if source == "unavailable" and safe_period in DATE_KLINE_PERIODS:
        message = f"{HISTORY_PERIODS[safe_period]['label']}真实行情源暂不可用，已停止返回模拟K线。"
    return {
        "items": items,
        "period": safe_period,
        "label": HISTORY_PERIODS[safe_period]["label"],
        "chart_type": history_chart_type(safe_period),
        "source": source,
        "message": message,
        "updated_at": now_text(),
    }


@app.get("/api/chat/messages")
def api_chat_messages(
    user_id: str = DEFAULT_USER_ID,
    project_id: str = DEFAULT_CHAT_PROJECT_ID,
    limit: int = 80,
) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    safe_project_id = normalize_project_id(project_id)
    return {
        "items": list_chat_messages(safe_user_id, safe_project_id, limit),
        "project_id": safe_project_id,
        "user_id": safe_user_id,
    }


@app.get("/api/chat/projects")
def api_chat_projects(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    safe_user_id = normalize_user_id(user_id)
    return {"items": list_chat_projects(safe_user_id), "user_id": safe_user_id}


@app.post("/api/chat/projects")
def api_create_chat_project(payload: ChatProjectIn) -> dict[str, Any]:
    return {"item": create_chat_project(payload.user_id, payload.name)}


@app.post("/api/chat/messages")
def api_add_chat_message(payload: ChatMessageIn) -> dict[str, Any]:
    message = save_chat_message(
        user_id=payload.user_id,
        project_id=payload.project_id,
        role=payload.role,
        content=payload.content,
        actions=payload.actions,
        symbol=payload.symbol,
    )
    return {"item": message}


@app.delete("/api/chat/messages", status_code=204)
def api_clear_chat_messages(
    user_id: str = DEFAULT_USER_ID,
    project_id: str = DEFAULT_CHAT_PROJECT_ID,
) -> None:
    clear_chat_messages(user_id, project_id)


@app.post("/api/legacy/stock-lobster/import")
def api_import_legacy_stock_lobster(payload: LegacyImportIn) -> dict[str, Any]:
    source_dir = payload.source_dir or DEFAULT_LEGACY_STOCK_LOBSTER_DIR
    try:
        result = import_legacy_stock_lobster_chats(
            source_dir=source_dir,
            user_id=payload.user_id,
            project_id=payload.project_id,
            include_non_stock=payload.include_non_stock,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return result


@app.post("/api/watchlist")
def add_watchlist(payload: WatchlistIn) -> dict[str, Any]:
    symbol = normalize_symbol(payload.symbol)
    with connect() as conn:
        conn.execute(
            "insert or ignore into watchlist (symbol, created_at) values (?, ?)",
            (symbol, now_text()),
        )
        conn.commit()
    return {"ok": True, "symbol": symbol}


@app.delete("/api/watchlist/{symbol}", status_code=204)
def remove_watchlist(symbol: str) -> None:
    with connect() as conn:
        conn.execute("delete from watchlist where symbol = ?", (normalize_symbol(symbol),))
        conn.commit()


@app.post("/api/alerts")
def add_alert(payload: AlertIn) -> dict[str, Any]:
    alert_id = uuid4().hex
    channels = parse_channels(payload.channels)
    user_id = normalize_user_id(payload.user_id)
    with connect() as conn:
        conn.execute(
            """
            insert into alerts (
              id, user_id, symbol, metric, condition, threshold, channels, cooldown_minutes, enabled
            )
            values (?, ?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                alert_id,
                user_id,
                normalize_symbol(payload.symbol),
                payload.metric,
                payload.condition,
                payload.threshold,
                compact_json(channels),
                payload.cooldown_minutes,
            ),
        )
        conn.commit()
    return {"ok": True, "id": alert_id, "channels": channels}


@app.delete("/api/alerts/{alert_id}", status_code=204)
def remove_alert(alert_id: str) -> None:
    with connect() as conn:
        conn.execute("delete from alerts where id = ?", (alert_id,))
        conn.commit()


@app.delete("/api/alerts", status_code=204)
def remove_alerts(user_id: str = DEFAULT_USER_ID) -> None:
    clear_alerts(user_id)


@app.get("/api/wechat/status")
def api_wechat_status(user_id: str = DEFAULT_USER_ID) -> dict[str, Any]:
    return wechat_status(user_id)


@app.post("/api/wechat/bind-code")
def api_wechat_bind_code(payload: WechatBindCodeIn) -> dict[str, Any]:
    return create_wechat_bind_code(payload.user_id)


@app.post("/api/wechat/unbind")
def api_wechat_unbind(payload: WechatUnbindIn) -> dict[str, Any]:
    unbind_wechat_user(payload.user_id)
    return {"ok": True, "user_id": normalize_user_id(payload.user_id)}


@app.post("/api/wechat/test-push")
def api_wechat_test_push(payload: WechatTestPushIn) -> dict[str, Any]:
    safe_user_id = normalize_user_id(payload.user_id)
    content = str(payload.content or "").strip() or "进宝股票工作台公众号推送测试"
    result = send_wechat_notification(
        safe_user_id,
        "进宝股票工作台公众号测试推送",
        content,
        {"manual_test": True},
    )
    return result


@app.get("/api/notifications")
def api_notifications(user_id: str = DEFAULT_USER_ID, limit: int = 20) -> dict[str, Any]:
    return {"items": list_notifications(user_id, limit)}


@app.post("/api/dev/wechat/simulate-message")
def api_dev_wechat_simulate_message(payload: WechatSimulateMessageIn) -> dict[str, Any]:
    content = str(payload.content or "").strip()
    match = BIND_CODE_RE.search(content)
    if not match:
        return {
            "ok": False,
            "reply": "未识别绑定指令，请发送：绑定 6位绑定码",
        }
    try:
        binding = bind_wechat_openid_by_code(payload.open_id, match.group(1))
    except ValueError as exc:
        return {"ok": False, "reply": str(exc)}
    return {
        "ok": True,
        "reply": f"绑定成功，后续盯盘提醒会发送到 openid：{binding['openid']}",
        "binding": binding,
    }


@app.post("/api/paper/order")
def paper_order(payload: OrderIn) -> dict[str, Any]:
    symbol = normalize_symbol(payload.symbol)
    side = payload.side.lower()
    quantity = int(payload.quantity)
    quote = get_quote(symbol)
    price = quote["price"]
    amount = round(price * quantity, 2)
    trade_id = uuid4().hex

    with connect() as conn:
        account = conn.execute("select cash from account where id = 1").fetchone()
        cash = float(account["cash"])
        position = conn.execute("select * from positions where symbol = ?", (symbol,)).fetchone()

        if side == "buy":
            if cash < amount:
                return {"ok": False, "message": "虚拟现金不足"}
            if position:
                total_qty = int(position["quantity"]) + quantity
                total_cost = float(position["avg_cost"]) * int(position["quantity"]) + amount
                conn.execute(
                    "update positions set quantity = ?, avg_cost = ? where symbol = ?",
                    (total_qty, total_cost / total_qty, symbol),
                )
            else:
                conn.execute(
                    "insert into positions (symbol, quantity, avg_cost) values (?, ?, ?)",
                    (symbol, quantity, price),
                )
            cash -= amount
        elif side == "sell":
            if not position or int(position["quantity"]) < quantity:
                return {"ok": False, "message": "持仓数量不足"}
            left = int(position["quantity"]) - quantity
            if left:
                conn.execute("update positions set quantity = ? where symbol = ?", (left, symbol))
            else:
                conn.execute("delete from positions where symbol = ?", (symbol,))
            cash += amount
        else:
            return {"ok": False, "message": "交易方向不正确"}

        conn.execute("update account set cash = ? where id = 1", (cash,))
        conn.execute(
            """
            insert into trades (id, symbol, side, quantity, price, amount, created_at)
            values (?, ?, ?, ?, ?, ?, ?)
            """,
            (trade_id, symbol, side, quantity, price, amount, now_text()),
        )
        conn.commit()

    return {"ok": True, "trade_id": trade_id, "price": price, "amount": amount}


@app.post("/api/ai/diagnose")
def diagnose(payload: DiagnoseIn) -> dict[str, Any]:
    fallback_symbol = normalize_symbol(payload.symbol)
    explicit_symbol = explicit_symbol_from_text_fast(payload.question)
    if explicit_symbol:
        fallback_symbol = explicit_symbol

    inferred_actions = infer_agent_actions(payload.question, fallback_symbol)
    if inferred_actions:
        command = {
            "type": "stock_lobster.command",
            "version": "2.0",
            "reply": build_inferred_action_reply(inferred_actions),
            "actions": inferred_actions,
            "warnings": [],
            "context": build_light_ai_response_context(fallback_symbol),
        }
        return {"answer": command["reply"], "command": command}

    recent_messages = list_chat_messages(payload.user_id, payload.project_id, 20)
    should_use_history = (
        not explicit_symbol
        and fallback_symbol == "600519"
        and "600519" not in str(payload.question)
    )
    if should_use_history:
        for message in reversed(recent_messages):
            content = message.get("content", "")
            if str(content).strip() == str(payload.question or "").strip():
                continue
            inferred = message.get("symbol") or explicit_symbol_from_text(content)
            if inferred:
                fallback_symbol = inferred
                break
    command = call_ai_command_model(fallback_symbol, payload.question, recent_messages)
    return {"answer": command["reply"], "command": command}


@app.websocket("/ws/alerts")
async def websocket_alerts(websocket: WebSocket, user_id: str = DEFAULT_USER_ID) -> None:
    await manager.connect(websocket, user_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("STOCK_LOBSTER_PORT", "8001"))
    uvicorn.run("storage_service:app", host="0.0.0.0", port=port, reload=True)
