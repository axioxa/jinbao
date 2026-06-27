from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from html import unescape
from typing import Any
from urllib import error as url_error
from urllib import parse, request


EASTMONEY_NOTICE_LIST_URL = "https://np-anotice-stock.eastmoney.com/api/security/ann"
EASTMONEY_NOTICE_CONTENT_URL = "https://np-cnotice-stock.eastmoney.com/api/content/ann"
EASTMONEY_KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
EASTMONEY_BILLBOARD_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
EASTMONEY_GUBA_LIST_URL = "https://guba.eastmoney.com/list,{symbol}.html"
TIEBA_FORUM_URL = "https://tieba.baidu.com/f"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

INTEL_CREDIBILITY = {
    "A": "官方事实",
    "B": "结构化验证",
    "C": "媒体解读",
    "D": "社区情绪",
}

ENTITY_KEYWORDS = [
    "中晟微",
    "福建金字半导体",
    "光芯片",
    "CPO",
    "AI",
    "算力",
    "半导体",
    "芯片",
    "盈利",
    "订单",
    "减持",
    "回购",
    "重组",
    "质押",
    "业绩",
    "龙虎榜",
]


def normalize_symbol(symbol: str) -> str:
    return "".join(ch for ch in str(symbol or "") if ch.isdigit())[:6]


def compact_text(value: Any, limit: int = 320) -> str:
    text = re.sub(r"\s+", " ", unescape(str(value or ""))).strip()
    return text[:limit]


def http_json(url: str, params: dict[str, Any], referer: str = "") -> dict[str, Any]:
    full_url = f"{url}?{parse.urlencode(params)}"
    headers = {"User-Agent": USER_AGENT}
    if referer:
        headers["Referer"] = referer
    req = request.Request(full_url, headers=headers)
    with request.urlopen(req, timeout=15) as response:
        text = response.read().decode("utf-8", errors="ignore").strip()
    if text and not text.startswith("{"):
        match = re.match(r"^[^(]+\((.*)\);?$", text, re.S)
        if match:
            text = match.group(1)
    return json.loads(text or "{}")


def eastmoney_secid(symbol: str) -> str:
    safe_symbol = normalize_symbol(symbol)
    market = "1" if safe_symbol.startswith(("5", "6", "9")) else "0"
    return f"{market}.{safe_symbol}"


def source_domain(url: str) -> str:
    try:
        return parse.urlparse(url).netloc
    except Exception:
        return ""


def extract_entities(*parts: Any) -> list[str]:
    text = " ".join(str(part or "") for part in parts)
    entities: list[str] = []
    lower = text.lower()
    for keyword in ENTITY_KEYWORDS:
        probe = keyword.lower()
        if probe in lower and keyword not in entities:
            entities.append(keyword)
    return entities


def classify_item(source_type: str, source_name: str, title: str = "") -> str:
    source_type = str(source_type or "").lower()
    source_name = str(source_name or "")
    title = str(title or "")
    if source_type in {"announcement", "official_report"}:
        return "A"
    if source_type in {"market", "billboard", "interaction", "company_site"}:
        return "B"
    if source_type in {"media", "rss", "guba_media"}:
        return "C"
    if source_type in {"tieba", "community", "guba_community"}:
        return "D"
    if any(name in source_name for name in ["巨潮", "交易所", "公告"]):
        return "A"
    if any(word in title for word in ["龙虎榜", "成交额", "换手率", "涨跌幅"]):
        return "B"
    return "C"


def build_intel_item(
    *,
    symbol: str,
    name: str,
    title: str,
    summary: str,
    source_type: str,
    source_name: str,
    source_url: str,
    published_at: str = "",
    event_type: str = "",
    entities: list[str] | None = None,
    raw: dict[str, Any] | None = None,
) -> dict[str, Any]:
    credibility = classify_item(source_type, source_name, title)
    return {
        "symbol": normalize_symbol(symbol),
        "name": name,
        "title": compact_text(title, 180),
        "summary": compact_text(summary, 520),
        "source_type": source_type,
        "source_name": source_name,
        "source_url": source_url,
        "source_domain": source_domain(source_url),
        "published_at": published_at,
        "credibility": credibility,
        "credibility_label": INTEL_CREDIBILITY.get(credibility, "未分类"),
        "event_type": event_type or source_type,
        "entities": entities or extract_entities(title, summary),
        "raw": raw or {},
    }


def fetch_announcement_content(art_code: str) -> dict[str, Any]:
    if not art_code:
        return {}
    try:
        payload = http_json(
            EASTMONEY_NOTICE_CONTENT_URL,
            {"art_code": art_code, "client_source": "web", "page_index": 1},
            "https://data.eastmoney.com/notices/",
        )
    except Exception:
        return {}
    return payload.get("data") or {}


def collect_announcements(symbol: str, name: str, days: int = 7) -> list[dict[str, Any]]:
    safe_symbol = normalize_symbol(symbol)
    try:
        payload = http_json(
            EASTMONEY_NOTICE_LIST_URL,
            {
                "ann_type": "A",
                "client_source": "web",
                "stock_list": safe_symbol,
                "page_index": 1,
                "page_size": 30,
                "f_node": 0,
                "s_node": 0,
                "st": "notice_date",
                "sr": -1,
            },
            f"https://data.eastmoney.com/notices/stock/{safe_symbol}.html",
        )
    except Exception:
        return []

    cutoff = datetime.now() - timedelta(days=days)
    items: list[dict[str, Any]] = []
    for row in (payload.get("data") or {}).get("list") or []:
        notice_date = str(row.get("notice_date") or "")
        try:
            dt = datetime.fromisoformat(notice_date.replace("Z", "").split(".")[0])
        except ValueError:
            dt = datetime.now()
        if dt < cutoff:
            continue
        art_code = str(row.get("art_code") or "")
        content = fetch_announcement_content(art_code)
        text = content.get("notice_content") or row.get("title") or ""
        source_url = f"https://data.eastmoney.com/notices/detail/{safe_symbol}/{art_code}.html"
        items.append(
            build_intel_item(
                symbol=safe_symbol,
                name=name,
                title=row.get("title") or content.get("notice_title") or "公司公告",
                summary=text,
                source_type="announcement",
                source_name="东方财富公告",
                source_url=source_url,
                published_at=notice_date[:19].replace("T", " "),
                event_type="official_fact",
                entities=extract_entities(row.get("title"), text),
                raw={"art_code": art_code, "columns": row.get("columns") or [], "pdf": content.get("attach_url_web")},
            )
        )
    return items


def collect_market_moves(symbol: str, name: str, days: int = 3) -> list[dict[str, Any]]:
    safe_symbol = normalize_symbol(symbol)
    end = datetime.now()
    begin = end - timedelta(days=days + 8)
    try:
        payload = http_json(
            EASTMONEY_KLINE_URL,
            {
                "secid": eastmoney_secid(safe_symbol),
                "ut": "fa5fd1943c7b386f172d6893dbfba10b",
                "fields1": "f1,f2,f3,f4,f5,f6",
                "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                "klt": "101",
                "fqt": "1",
                "beg": begin.strftime("%Y%m%d"),
                "end": end.strftime("%Y%m%d"),
                "lmt": "20",
            },
            f"https://quote.eastmoney.com/sz{safe_symbol}.html",
        )
    except Exception:
        return []

    items: list[dict[str, Any]] = []
    klines = (payload.get("data") or {}).get("klines") or []
    for raw_line in klines[-days:]:
        parts = str(raw_line).split(",")
        if len(parts) < 11:
            continue
        date_text, open_price, close, high, low, volume, amount, amplitude, pct, change, turnover = parts[:11]
        pct_value = float(pct)
        amount_value = float(amount)
        turnover_value = float(turnover)
        if abs(pct_value) < 5 and amount_value < 500000000 and turnover_value < 8:
            continue
        direction = "上涨" if pct_value >= 0 else "下跌"
        title = f"{name} {date_text} {direction}{pct_value:+.2f}%，成交额{amount_value / 100000000:.2f}亿"
        summary = (
            f"收盘 {float(close):.2f}，振幅 {float(amplitude):.2f}%，换手率 {turnover_value:.2f}%。"
            "该条为行情结构化异动，不代表公司基本面已发生变化。"
        )
        items.append(
            build_intel_item(
                symbol=safe_symbol,
                name=name,
                title=title,
                summary=summary,
                source_type="market",
                source_name="东方财富行情",
                source_url=f"https://quote.eastmoney.com/unify/r/{eastmoney_secid(safe_symbol)}",
                published_at=f"{date_text} 15:00:00",
                event_type="market_move",
                entities=extract_entities(title, summary, "龙虎榜" if turnover_value >= 15 else ""),
                raw={
                    "open": open_price,
                    "close": close,
                    "high": high,
                    "low": low,
                    "volume": volume,
                    "amount": amount,
                    "amplitude": amplitude,
                    "change_percent": pct,
                    "change": change,
                    "turnover_rate": turnover,
                },
            )
        )
    return items


def collect_billboard(symbol: str, name: str, days: int = 7) -> list[dict[str, Any]]:
    safe_symbol = normalize_symbol(symbol)
    end = datetime.now()
    begin = end - timedelta(days=days)
    filter_text = (
        f'(SECURITY_CODE="{safe_symbol}")'
        f"(TRADE_DATE>='{begin.strftime('%Y-%m-%d')}')"
        f"(TRADE_DATE<='{end.strftime('%Y-%m-%d')}')"
    )
    try:
        payload = http_json(
            EASTMONEY_BILLBOARD_URL,
            {
                "reportName": "RPT_DAILYBILLBOARD_DETAILS",
                "columns": "ALL",
                "filter": filter_text,
                "pageNumber": 1,
                "pageSize": 20,
                "sortColumns": "TRADE_DATE",
                "sortTypes": -1,
                "source": "WEB",
                "client": "WEB",
            },
            f"https://data.eastmoney.com/stock/lhb/{safe_symbol}.html",
        )
    except Exception:
        return []

    items: list[dict[str, Any]] = []
    for row in (payload.get("result") or {}).get("data") or []:
        trade_date = str(row.get("TRADE_DATE") or "")[:10]
        net_amount = float(row.get("BILLBOARD_NET_AMT") or 0)
        title = f"{name} {trade_date} 龙虎榜净买入{net_amount / 100000000:+.2f}亿"
        summary = (
            f"{row.get('EXPLANATION') or '龙虎榜异动'}；"
            f"榜单买入 {float(row.get('BILLBOARD_BUY_AMT') or 0) / 100000000:.2f} 亿，"
            f"卖出 {float(row.get('BILLBOARD_SELL_AMT') or 0) / 100000000:.2f} 亿。"
        )
        items.append(
            build_intel_item(
                symbol=safe_symbol,
                name=name,
                title=title,
                summary=summary,
                source_type="billboard",
                source_name="东方财富龙虎榜",
                source_url=f"https://data.eastmoney.com/stock/lhb/{safe_symbol}.html",
                published_at=f"{trade_date} 16:30:00",
                event_type="capital_flow",
                entities=extract_entities(title, summary, "龙虎榜"),
                raw=row,
            )
        )
    return items


def parse_guba_time(value: str) -> str:
    text = compact_text(value, 32)
    now = datetime.now()
    if re.match(r"^\d{2}-\d{2}\s+\d{2}:\d{2}$", text):
        return f"{now.year}-{text}:00"
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return text[:19]
    return ""


def fetch_guba_rows(symbol: str) -> list[dict[str, Any]]:
    safe_symbol = normalize_symbol(symbol)
    url = EASTMONEY_GUBA_LIST_URL.format(symbol=safe_symbol)
    req = request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Referer": "https://guba.eastmoney.com/"},
    )
    with request.urlopen(req, timeout=15) as response:
        html = response.read().decode("utf-8", errors="ignore")
    rows: list[dict[str, Any]] = []
    for row_html in re.findall(r'<tr class="listitem">(.*?)</tr>', html, flags=re.I | re.S):
        link_match = re.search(
            r'<a[^>]+data-postid="(\d+)"[^>]+data-posttype="([^"]+)"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            row_html,
            flags=re.I | re.S,
        )
        if not link_match:
            continue
        post_id, post_type, href, title_html = link_match.groups()
        author_match = re.search(r'<td><div class="author">.*?<a[^>]*>(.*?)</a>', row_html, flags=re.I | re.S)
        update_match = re.search(r'<td><div class="update">(.*?)</div></td>', row_html, flags=re.I | re.S)
        read_match = re.search(r'<td><div class="read">(.*?)</div></td>', row_html, flags=re.I | re.S)
        reply_match = re.search(r'<td><div class="reply">(.*?)</div></td>', row_html, flags=re.I | re.S)
        if f"/news,{safe_symbol}," not in href:
            continue
        href = href if href.startswith("http") else f"https://guba.eastmoney.com{href}"
        rows.append(
            {
                "post_id": post_id,
                "post_type": post_type,
                "title": compact_text(re.sub(r"<[^>]+>", "", title_html), 180),
                "author": compact_text(re.sub(r"<[^>]+>", "", author_match.group(1) if author_match else ""), 80),
                "updated_at": parse_guba_time(update_match.group(1) if update_match else ""),
                "read": compact_text(read_match.group(1) if read_match else "", 32),
                "reply": compact_text(reply_match.group(1) if reply_match else "", 32),
                "url": href,
            }
        )
    return rows


def is_guba_media_row(row: dict[str, Any], name: str) -> bool:
    author = str(row.get("author") or "")
    title = str(row.get("title") or "")
    post_type = str(row.get("post_type") or "")
    if post_type == "1" or author.endswith("资讯") or "资讯" in author:
        return True
    media_words = ("新闻", "报道", "调研", "签署", "合作", "复产", "项目", "订单", "业绩")
    return name in title and any(word in title for word in media_words)


def collect_guba_media(symbol: str, name: str, limit: int = 8) -> list[dict[str, Any]]:
    safe_symbol = normalize_symbol(symbol)
    items: list[dict[str, Any]] = []
    for row in fetch_guba_rows(safe_symbol):
        if len(items) >= limit:
            break
        if not row["title"] or row.get("post_type") == "3" or not is_guba_media_row(row, name):
            continue
        summary = (
            f"东方财富股吧资讯/转发类条目，作者 {row.get('author') or '未知'}，"
            f"阅读 {row.get('read') or '-'}，评论 {row.get('reply') or '-'}。"
        )
        items.append(
            build_intel_item(
                symbol=safe_symbol,
                name=name,
                title=row["title"],
                summary=summary,
                source_type="guba_media",
                source_name="东方财富股吧资讯",
                source_url=row["url"],
                published_at=row["updated_at"],
                event_type="media_signal",
                entities=extract_entities(row["title"], summary),
                raw=row,
            )
        )
    return items


def collect_guba_community(symbol: str, name: str, limit: int = 8) -> list[dict[str, Any]]:
    safe_symbol = normalize_symbol(symbol)
    items: list[dict[str, Any]] = []
    for row in fetch_guba_rows(safe_symbol):
        if len(items) >= limit:
            break
        if not row["title"] or is_guba_media_row(row, name) or row.get("post_type") == "3":
            continue
        summary = (
            f"东方财富股吧公开讨论，仅作为情绪观察；阅读 {row.get('read') or '-'}，"
            f"评论 {row.get('reply') or '-'}，作者 {row.get('author') or '未知'}。"
        )
        items.append(
            build_intel_item(
                symbol=safe_symbol,
                name=name,
                title=row["title"],
                summary=summary,
                source_type="guba_community",
                source_name="东方财富股吧",
                source_url=row["url"],
                published_at=row["updated_at"],
                event_type="community_signal",
                entities=extract_entities(row["title"], summary),
                raw=row,
            )
        )
    return items


def collect_tieba(symbol: str, name: str, limit: int = 8) -> list[dict[str, Any]]:
    safe_symbol = normalize_symbol(symbol)
    bar_names = [f"{name}吧", f"{safe_symbol}吧"]
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for bar_name in bar_names:
        if len(items) >= limit:
            break
        params = {"kw": bar_name.replace("吧", ""), "ie": "utf-8", "pn": 0}
        url = f"{TIEBA_FORUM_URL}?{parse.urlencode(params)}"
        req = request.Request(url, headers={"User-Agent": USER_AGENT, "Referer": "https://tieba.baidu.com/"})
        try:
            with request.urlopen(req, timeout=12) as response:
                html = response.read().decode("utf-8", errors="ignore")
        except url_error.HTTPError as exc:
            raise RuntimeError(f"百度贴吧请求失败：HTTP {exc.code}") from exc
        except (url_error.URLError, TimeoutError) as exc:
            raise RuntimeError(f"百度贴吧请求失败：{exc}") from exc
        matches = re.findall(
            r'<a[^>]+href="/p/(\d+)"[^>]*title="([^"]+)"',
            html,
            flags=re.I,
        )
        for thread_id, title in matches:
            if thread_id in seen:
                continue
            seen.add(thread_id)
            clean_title = compact_text(title, 160)
            if not clean_title or "广告" in clean_title:
                continue
            thread_url = f"https://tieba.baidu.com/p/{thread_id}"
            items.append(
                build_intel_item(
                    symbol=safe_symbol,
                    name=name,
                    title=clean_title,
                    summary="百度贴吧公开帖子标题，仅作为社区情绪观察，不作为事实依据。",
                    source_type="tieba",
                    source_name="百度贴吧",
                    source_url=thread_url,
                    published_at="",
                    event_type="community_signal",
                    entities=extract_entities(clean_title),
                    raw={"thread_id": thread_id, "bar_name": bar_name},
                )
            )
            if len(items) >= limit:
                break
        time.sleep(0.35)
    return items


def build_hermes_intel_task(symbols: list[dict[str, str]], items: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        grouped.setdefault(item["symbol"], []).append(
            {
                "title": item["title"],
                "credibility": item["credibility"],
                "source_type": item["source_type"],
                "source_url": item["source_url"],
                "entities": item["entities"],
            }
        )
    return {
        "agent": "NousResearch/hermes-agent",
        "mode": mode,
        "goal": "对自选股新增情报做上涨/下跌归因，区分公司事实、市场解读、交易验证和社区情绪。",
        "symbols": symbols,
        "evidence": grouped,
        "output_schema": {
            "symbol": "股票代码",
            "main_cause": "主因",
            "confidence": "A/B/C/D 或组合",
            "needed_backfill": "是否需要历史回溯",
            "risk_checks": "需要反证的风险点",
        },
    }


def collect_watchlist_intel(symbols: list[dict[str, str]], mode: str = "manual") -> dict[str, Any]:
    collected: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for item in symbols:
        symbol = normalize_symbol(item.get("symbol") or "")
        name = str(item.get("name") or symbol)
        if not symbol:
            continue
        for collector in (
            collect_announcements,
            collect_market_moves,
            collect_billboard,
            collect_guba_media,
            collect_guba_community,
            collect_tieba,
        ):
            try:
                collected.extend(collector(symbol, name))
            except Exception as exc:
                errors.append({"symbol": symbol, "collector": collector.__name__, "error": str(exc)})
    return {
        "items": collected,
        "errors": errors,
        "hermes_task": build_hermes_intel_task(symbols, collected, mode),
    }
