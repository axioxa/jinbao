from __future__ import annotations

from datetime import datetime
from typing import Any


HERMES_AGENT_NAME = "NousResearch/hermes-agent"
HERMES_AGENT_REPO_URL = "https://github.com/NousResearch/hermes-agent"
HERMES_AGENT_DOCS_URL = "https://hermes-agent.nousresearch.com/docs/"


def build_research_brief(
    signals: list[dict[str, Any]],
    indices: list[dict[str, Any]],
    config: dict[str, Any],
    mode: str = "daily",
) -> dict[str, Any]:
    ranked = sorted(signals, key=lambda item: item.get("score", 0), reverse=True)
    average_score = round(sum(item.get("score", 0) for item in ranked) / max(1, len(ranked)), 1)
    strong = [item for item in ranked if item.get("score", 0) >= 62]
    weak = [item for item in ranked if item.get("score", 0) < 45]
    market_average = round(
        sum(float(item.get("change_percent") or 0) for item in indices) / max(1, len(indices)),
        2,
    )
    market_tone = "偏强" if market_average >= 0 else "偏弱"

    highlights = []
    for item in ranked[:5]:
        lead_signal = item.get("signals", [{}])[0]
        highlights.append(
            {
                "symbol": item.get("symbol"),
                "name": item.get("name"),
                "score": item.get("score"),
                "stance": item.get("stance"),
                "reason": lead_signal.get("detail") or lead_signal.get("title") or "技术信号待确认",
            }
        )

    risk_items = []
    for item in weak[:4]:
        risk_items.append(
            {
                "symbol": item.get("symbol"),
                "name": item.get("name"),
                "reason": item.get("signals", [{}])[0].get("detail", "技术评分偏低"),
            }
        )

    next_steps = []
    for item in ranked[:4]:
        conditions = item.get("watch_conditions") or []
        if not conditions:
            continue
        next_steps.append(
            {
                "symbol": item.get("symbol"),
                "name": item.get("name"),
                "condition": conditions[0],
            }
        )

    summary = (
        f"当前观察池覆盖 {len(ranked)} 只股票，指数均值 {market_average:+.2f}%，市场状态{market_tone}。"
        f" 结构偏强 {len(strong)} 只，明显承压 {len(weak)} 只。"
    )
    if config.get("ai", {}).get("risk_disclaimer", True):
        summary += " 本简报只作为技术研究辅助，不构成投资建议。"

    return {
        "mode": mode,
        "title": "进宝 AI 盘面观察简报",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "summary": summary,
        "market": {
            "tone": market_tone,
            "average_change_percent": market_average,
            "indices": indices,
        },
        "stats": {
            "average_score": average_score,
            "strong_count": len(strong),
            "weak_count": len(weak),
            "symbol_count": len(ranked),
        },
        "highlights": highlights,
        "risks": risk_items,
        "next_steps": next_steps,
    }


def build_hermes_tasks(config: dict[str, Any]) -> list[dict[str, Any]]:
    hermes = config.get("hermes", {})
    agent = hermes.get("agent", {})
    agent_name = str(agent.get("source") or agent.get("name") or HERMES_AGENT_NAME)
    agent_repo = str(agent.get("repo_url") or HERMES_AGENT_REPO_URL)
    agent_docs = str(agent.get("docs_url") or HERMES_AGENT_DOCS_URL)
    system_role = str(agent.get("system_role") or "进宝股票研究助理，负责结构化技术简报。")
    tasks = []
    for task in hermes.get("tasks", []):
        if not task.get("enabled"):
            continue
        task_id = task.get("id")
        mode = "weekly" if task_id == "weekly_review" else "daily"
        tasks.append(
            {
                **task,
                "agent": agent_name,
                "agent_repo": agent_repo,
                "agent_docs": agent_docs,
                "endpoint": "/api/research/brief",
                "method": "POST",
                "payload": {"mode": mode},
                "prompt": (
                    f"使用 {agent_name} 作为{system_role}"
                    "调用进宝研究 API 生成结构化技术简报，保留数据依据、风险点、观察条件，"
                    "并通过配置渠道推送给用户。"
                ),
                "channels": hermes.get("channels", ["browser"]),
            }
        )
    return tasks
