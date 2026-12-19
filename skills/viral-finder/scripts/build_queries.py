#!/usr/bin/env python3
"""Generate cross-pool X advanced search queries and an empty candidate template for viral-finder."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DEFAULT_TECH_ACCOUNTS: tuple[str, ...] = (
    "OpenAIDevs",
    "AnthropicAI",
    "linear",
    "vercel",
    "raycastapp",
    "cursor_ai",
    "figma",
)

CARD_KEYWORDS_EN = "(guide OR framework OR workflow OR checklist OR cheat sheet OR architecture OR roadmap)"
CARD_KEYWORDS_ZH = "(教程 OR 指南 OR 清单 OR 框架 OR 对比 OR 拆解 OR 速查)"
MOTION_KEYWORDS_EN = "(launch OR introducing OR demo OR preview OR release OR shipping)"
MOTION_KEYWORDS_ZH = "(演示 OR 发布 OR 实测 OR 动效 OR 工作流)"

MAX_MIN_FAVES = 10_000_000
SEARCH_OPERATOR_RE = re.compile(
    r"(?:^|\s)(?:-?(?:from|to|filter|lang|since|until|min_faves|min_retweets|min_replies|url|list):|-(?=\S)|\b(?:OR|AND|NOT)\b)",
    re.IGNORECASE,
)


def _sanitize_term(raw: str) -> str:
    cleaned = re.sub(r'[\r\n\t"()]+', " ", str(raw)).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        raise ValueError("Topic keyword cannot be empty after sanitization")
    if SEARCH_OPERATOR_RE.search(cleaned):
        raise ValueError(
            f"Topic {raw!r} contains reserved X search operators or boolean keywords (from:/filter:/lang:/since:/OR/-); pass plain topic words only."
        )
    return f'"{cleaned}"' if " " in cleaned else cleaned


def _format_topic_clause(topics: list[str]) -> str:
    sanitized = [_sanitize_term(t) for t in topics if str(t).strip()]
    if not sanitized:
        raise ValueError("At least one non-empty --topic is required")
    return sanitized[0] if len(sanitized) == 1 else "(" + " OR ".join(sanitized) + ")"


def build_search_queries(
    topics: list[str],
    fmt: str = "all",
    lang: str = "en",
    min_faves: int = 1000,
    days: int | None = 90,
    accounts: list[str] | None = None,
) -> dict[str, Any]:
    if fmt not in ("cards", "motion", "all"):
        raise ValueError(f"--format must be one of cards, motion, all; got {fmt!r}")
    if lang not in ("en", "zh", "any"):
        raise ValueError(f"--lang must be one of en, zh, any; got {lang!r}")
    if not isinstance(min_faves, int) or isinstance(min_faves, bool) or min_faves < 0 or min_faves > MAX_MIN_FAVES:
        raise ValueError(f"--min-faves must be an integer between 0 and {MAX_MIN_FAVES}, got {min_faves!r}")
    if days is not None and (not isinstance(days, int) or isinstance(days, bool) or days < 1 or days > 3650):
        raise ValueError(f"--days must be between 1 and 3650, got {days!r}")

    topic_clause = _format_topic_clause(topics)
    since_clause = ""
    since_date = None
    if days is not None:
        since_date = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
        since_clause = f" since:{since_date}"

    lang_clause = f" lang:{lang}" if lang != "any" else ""
    faves_clause = f" min_faves:{min_faves}" if min_faves > 0 else ""
    breakout_faves_clause = f" min_faves:{max(100, min_faves // 4)}" if min_faves > 0 else ""
    launch_faves_clause = f" min_faves:{max(300, min_faves // 2)}" if min_faves > 0 else ""

    queries: list[dict[str, str]] = []

    if fmt in ("cards", "all"):
        kw = CARD_KEYWORDS_ZH if lang == "zh" else CARD_KEYWORDS_EN
        queries.append(
            {
                "channel": "high_save_cards",
                "target": "多页知识卡 / 框架图 / 对比速查图",
                "query": f"{topic_clause} {kw} filter:images -filter:replies{faves_clause}{lang_clause}{since_clause}",
                "tip": "优先挑多图且评论区大量回复 bookmark/save 的帖子，再按 R≥5 和藏赞比≥1.5 过滤。",
            }
        )
        queries.append(
            {
                "channel": "low_noise_breakout_cards",
                "target": "低门槛黑马图文（适合发现小号爆款结构）",
                "query": f"{topic_clause} {kw} filter:images -filter:replies{breakout_faves_clause}{lang_clause}{since_clause}",
                "tip": "降低绝对点赞阈值，专门捞粉丝基数小但相对中位数翻 5 倍以上的结构黑马。",
            }
        )

    if fmt in ("motion", "all"):
        kw = MOTION_KEYWORDS_ZH if lang == "zh" else MOTION_KEYWORDS_EN
        queries.append(
            {
                "channel": "ui_motion_demos",
                "target": "15–30 秒极简 UI / 产品演示动效片",
                "query": f"{topic_clause} {kw} filter:native_video -filter:replies{faves_clause}{lang_clause}{since_clause}",
                "tip": "专挑零实拍人脸、纯界面交互、镜头推拉与文字节奏干脆的短片。",
            }
        )
        acct_list = [a.lstrip("@").strip() for a in (accounts or list(DEFAULT_TECH_ACCOUNTS)) if a.strip()]
        valid_accts = [a for a in acct_list if re.fullmatch(r"[A-Za-z0-9_]{1,15}", a)]
        if valid_accts:
            from_clause = "(" + " OR ".join(f"from:{a}" for a in valid_accts) + ")"
            queries.append(
                {
                    "channel": "top_tech_launch_films",
                    "target": "头部科技产品官号发布短片（顶级动效节拍库）",
                    "query": f"{from_clause} filter:native_video -filter:replies{launch_faves_clause}{since_clause}",
                    "tip": "重点借用它的切镜节奏、鼠标交互与弹窗缓动，用纯代码换成自己的产品或教程演示。",
                }
            )

    return {
        "topics": [t.strip() for t in topics if t.strip()],
        "format": fmt,
        "lang": lang,
        "min_faves": min_faves,
        "since": since_date,
        "queries": queries,
    }


def make_candidates_template() -> dict[str, Any]:
    return {
        "notes": "每个作者请尽量附带发布于候选帖之前的 10–20 条同类历史帖，以便 score_virals.py 计算无未来泄露的滚动中位数 R 值。",
        "posts": [
            {
                "id": "example_history_01",
                "url": "https://x.com/example_creator/status/1000000001",
                "author": "@example_creator",
                "created_at": "2026-10-01T12:00:00Z",
                "content_type": "cards",
                "followers": 3200,
                "views": 1800,
                "likes": 25,
                "bookmarks": 18,
                "title": "历史基线帖示例（替换成真实采集数据）",
            },
            {
                "id": "example_candidate_01",
                "url": "https://x.com/example_creator/status/1000000099",
                "author": "@example_creator",
                "created_at": "2026-11-15T12:00:00Z",
                "content_type": "cards",
                "followers": 3200,
                "views": 42000,
                "likes": 620,
                "bookmarks": 1480,
                "baseline_median": 1800,
                "title": "高倍率高收藏候选帖示例（已有外部中位数时可填 baseline_median）",
            },
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build cross-pool viral discovery search queries.")
    parser.add_argument(
        "--topic",
        action="append",
        required=True,
        help="Target topic keyword (pass multiple --topic flags for OR matching; plain words only)",
    )
    parser.add_argument("--format", dest="fmt", default="all", choices=("cards", "motion", "all"))
    parser.add_argument("--lang", default="en", choices=("en", "zh", "any"))
    parser.add_argument("--min-faves", type=int, default=1000)
    parser.add_argument("--days", type=int, default=90, help="Lookback window in days (0 disables since:)")
    parser.add_argument("--out", default=None, help="Optional path to save generated queries JSON")
    parser.add_argument("--init-template", default=None, help="Optional path to write candidates_template.json")
    args = parser.parse_args()

    try:
        if args.out and args.init_template and Path(args.out).resolve() == Path(args.init_template).resolve():
            raise ValueError("--out and --init-template cannot point to the same file path")
        days = None if args.days == 0 else args.days
        result = build_search_queries(
            topics=args.topic,
            fmt=args.fmt,
            lang=args.lang,
            min_faves=args.min_faves,
            days=days,
        )
        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.init_template:
            tpl_path = Path(args.init_template)
            tpl_path.parent.mkdir(parents=True, exist_ok=True)
            tpl_path.write_text(json.dumps(make_candidates_template(), ensure_ascii=False, indent=2), encoding="utf-8")
    except (ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    print(f"Generated {len(result['queries'])} search queries (format={args.fmt}, lang={args.lang}):")
    for idx, q in enumerate(result["queries"], 1):
        print(f"\n[{idx}] {q['channel']} — {q['target']}")
        print(f"    {q['query']}")
        print(f"    提示：{q['tip']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
