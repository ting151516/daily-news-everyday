#!/usr/bin/env python3
"""晨報產生器：北屯區天氣、青山國小消息、社會局補助。

用法：
  python3 morning_brief.py              # 印在終端機
  DISCORD_WEBHOOK_URL=... python3 morning_brief.py --discord
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent / "示範來源"
CWA_PATH = BASE / "cwa" / "F-D0047-073.json"
SCHOOL_INDEX = BASE / "qingshan-es.example.edu.tw" / "news" / "index.html"
SOCIAL_INDEX = BASE / "social.example.gov.tw" / "news" / "index.html"

MAX_ITEMS = 5
CONFIG_PATH = Path.home() / ".config" / "morning-brief.env"


def load_config() -> dict:
    """讀取 ~/.config/morning-brief.env 的 KEY=VALUE 設定。"""
    cfg = {}
    if CONFIG_PATH.exists():
        for line in CONFIG_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            cfg[key.strip()] = value.strip().strip('"').strip("'")
    return cfg


def load_weather(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    loc = data["records"]["Locations"][0]["Location"][0]
    elements = {e["ElementName"]: e.get("Time", []) for e in loc["WeatherElement"]}

    temps = []
    for t in elements.get("溫度", []):
        for v in t.get("ElementValue", []):
            if "Temperature" in v:
                temps.append((t["DataTime"], int(v["Temperature"])))

    # 取資料中最早的一天作為「今日」
    day = temps[0][0][:10] if temps else ""
    todays = [v for dt, v in temps if dt[:10] == day]

    descs: list[str] = []
    max_pop = 0
    for t in elements.get("天氣現象", []):
        if t.get("StartTime", "")[:10] != day:
            continue
        for v in t.get("ElementValue", []):
            w = v.get("Weather")
            if w and w not in descs:
                descs.append(w)

    for t in elements.get("3小時降雨機率", []):
        if t.get("StartTime", "")[:10] != day:
            continue
        for v in t.get("ElementValue", []):
            if "ProbabilityOfPrecipitation" in v:
                max_pop = max(max_pop, int(v["ProbabilityOfPrecipitation"]))

    return {
        "location": loc["LocationName"],
        "day": day,
        "low": min(todays) if todays else None,
        "high": max(todays) if todays else None,
        "descriptions": descs,
        "pop": max_pop,
    }


def load_news(index_path: Path) -> list[dict]:
    html = index_path.read_text(encoding="utf-8")
    items = []
    for m in re.finditer(
        r'<li class="news-item">\s*<span class="date">([^<]+)</span>\s*'
        r'<a href="([^"]+)">([^<]+)</a>',
        html,
    ):
        items.append({"date": m.group(1).strip(), "href": m.group(2), "title": m.group(3).strip()})
    return items[:MAX_ITEMS]


def weekday_zh(day: str) -> str:
    try:
        return "一二三四五六日"[datetime.strptime(day, "%Y-%m-%d").weekday()]
    except ValueError:
        return ""


def build_brief() -> str:
    w = load_weather(CWA_PATH)
    school = load_news(SCHOOL_INDEX)
    social = load_news(SOCIAL_INDEX)

    lines = []
    if w["day"]:
        lines.append(f"☀️ 今日晨報 · {w['day']}（週{weekday_zh(w['day'])}）")
    else:
        lines.append("☀️ 今日晨報")
    lines.append("")

    lines.append(f"【{w['location']}天氣】")
    if w["low"] is not None:
        desc = "→".join(w["descriptions"]) if w["descriptions"] else "—"
        lines.append(f"今日 {w['low']}–{w['high']}°C，{desc}，降雨機率最高 {w['pop']}%")
    else:
        lines.append("今日暫無天氣資料")
    lines.append("")

    lines.append("【青山國小消息】")
    if school:
        for i, n in enumerate(school, 1):
            lines.append(f"{i}. {n['date']} {n['title']}")
    else:
        lines.append("暫無新消息")
    lines.append("")

    lines.append("【社會局補助】")
    if social:
        for i, n in enumerate(social, 1):
            lines.append(f"{i}. {n['date']} {n['title']}")
    else:
        lines.append("暫無新公告")

    return "\n".join(lines)


def send_discord(text: str, webhook: str) -> None:
    chunks, current = [], ""
    for line in text.splitlines(keepends=True):
        if len(current) + len(line) > 1900:
            chunks.append(current)
            current = ""
        current += line
    if current:
        chunks.append(current)

    for chunk in chunks:
        body = json.dumps({"content": chunk}).encode("utf-8")
        req = urllib.request.Request(
            webhook,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "morning-brief/1.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status not in (200, 204):
                raise RuntimeError(f"Discord 回應 {resp.status}")


def main() -> int:
    text = build_brief()
    if "--discord" in sys.argv:
        cfg = load_config()
        webhook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip() or cfg.get("DISCORD_WEBHOOK_URL", "").strip()
        if not webhook:
            print(f"錯誤：請在 {CONFIG_PATH} 設定 DISCORD_WEBHOOK_URL，或設定同名環境變數", file=sys.stderr)
            return 1
        send_discord(text, webhook)
        print("已發送到 Discord。")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
