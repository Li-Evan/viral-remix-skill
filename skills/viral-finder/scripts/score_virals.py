#!/usr/bin/env python3
"""Filter high-leverage viral candidates using leak-free prior rolling median R-multiple and save-to-like ratio."""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _to_non_negative_float(val: Any, field_name: str) -> float | None:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        raise ValueError(f"Field '{field_name}' must be numeric, got bool")
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Field '{field_name}' is not a valid number: {val!r}") from exc
    if not math.isfinite(num):
        raise ValueError(f"Field '{field_name}' must be finite, got {val!r}")
    if num < 0:
        raise ValueError(f"Field '{field_name}' must be >= 0, got {num}")
    return num


def _parse_timestamp(raw: Any) -> float | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        if math.isfinite(raw):
            return float(raw)
        return None
    text = str(raw).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d"):
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def load_records(path: Path) -> list[dict[str, Any]]:
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "posts" in data:
            posts = data["posts"]
        elif isinstance(data, list):
            posts = data
        else:
            raise ValueError("JSON input must be a list of posts or {'posts': [...]}")
        if not isinstance(posts, list):
            raise ValueError("JSON 'posts' field must be a list")
        for idx, item in enumerate(posts):
            if not isinstance(item, dict):
                raise ValueError(f"Post at index {idx} must be a JSON object, got {type(item).__name__}")
        return posts
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    raise ValueError(f"Unsupported input format: {path.suffix}")


def score_posts(
    posts: list[dict[str, Any]],
    metric: str = "views",
    min_r: float = 5.0,
    min_save_ratio: float = 1.5,
    max_followers: int | None = None,
    min_likes: int = 50,
    window: int = 20,
    min_history: int = 10,
    allow_missing_bookmarks: bool = False,
) -> dict[str, Any]:
    if not math.isfinite(min_r) or min_r <= 0:
        raise ValueError("min_r must be a positive finite number")
    if not math.isfinite(min_save_ratio) or min_save_ratio < 0:
        raise ValueError("min_save_ratio must be a non-negative finite number")
    if window < 1:
        raise ValueError("window must be >= 1")
    if min_history < 1:
        raise ValueError("min_history must be >= 1")

    # Normalize & validate rows, preserving original index
    normalized: list[dict[str, Any]] = []
    by_author: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for idx, post in enumerate(posts):
        if not isinstance(post, dict):
            raise ValueError(f"Post at index {idx} must be a dict")
        author_raw = post.get("author") if post.get("author") not in (None, "") else post.get("handle")
        author = author_raw.strip() if isinstance(author_raw, str) else ""
        created_ts = _parse_timestamp(post.get("created_at"))
        followers = _to_non_negative_float(post.get("followers"), "followers")
        likes = _to_non_negative_float(post.get("likes"), "likes")
        bookmarks = _to_non_negative_float(post.get("bookmarks"), "bookmarks")
        primary_val = _to_non_negative_float(post.get(metric), metric)
        explicit_baseline = _to_non_negative_float(
            post.get(f"author_median_{metric}") if f"author_median_{metric}" in post else post.get("baseline_median"),
            "baseline_median",
        )
        content_type = str(post.get("content_type") or "").strip().lower()

        row = {
            "_idx": idx,
            "raw": post,
            "author": author,
            "created_ts": created_ts,
            "content_type": content_type,
            "followers": followers,
            "likes": likes,
            "bookmarks": bookmarks,
            "primary_val": primary_val,
            "explicit_baseline": explicit_baseline,
        }
        normalized.append(row)
        if author and created_ts is not None:
            by_author[author].append(row)

    # Compute leak-free prior rolling median per (author, content_type) strictly before each post's timestamp
    computed_baselines: dict[int, tuple[float | None, int, str | None]] = {}
    for author, rows in by_author.items():
        rows.sort(key=lambda r: (r["created_ts"], r["_idx"]))
        for pos, row in enumerate(rows):
            prior_vals: list[float] = []
            # Scan backwards strictly prior in time (exclude same-timestamp or future items)
            for j in range(pos - 1, -1, -1):
                prev = rows[j]
                if prev["created_ts"] >= row["created_ts"]:
                    continue
                if row["content_type"] and prev["content_type"] != row["content_type"]:
                    continue
                pv = prev["primary_val"]
                if pv is not None and pv > 0:
                    prior_vals.append(pv)
                    if len(prior_vals) >= window:
                        break
            if len(prior_vals) >= min_history:
                computed_baselines[row["_idx"]] = (statistics.median(prior_vals), len(prior_vals), None)
            else:
                computed_baselines[row["_idx"]] = (None, len(prior_vals), f"insufficient_history({len(prior_vals)}<{min_history})")

    evaluated: list[dict[str, Any]] = []
    for row in normalized:
        post = row["raw"]
        idx = row["_idx"]
        author = row["author"]
        followers = row["followers"]
        likes = row["likes"]
        bookmarks = row["bookmarks"]
        primary_val = row["primary_val"]

        baseline: float | None = None
        baseline_samples = 0
        baseline_issue: str | None = None

        if row["explicit_baseline"] is not None and row["explicit_baseline"] > 0:
            baseline = row["explicit_baseline"]
            baseline_samples = -1
        elif not author or row["created_ts"] is None:
            baseline_issue = "missing_author_or_created_at"
        else:
            baseline, baseline_samples, baseline_issue = computed_baselines[idx]

        reasons_skip: list[str] = []
        if not author:
            reasons_skip.append("missing_author")
        if max_followers is not None:
            if followers is None:
                reasons_skip.append("missing_followers")
            elif followers > max_followers:
                reasons_skip.append(f"followers>{max_followers}")

        if likes is None:
            reasons_skip.append("missing_likes")
        elif likes < min_likes:
            reasons_skip.append(f"likes<{min_likes}")

        r_raw: float | None = (primary_val / baseline) if (primary_val is not None and baseline and baseline > 0) else None
        save_ratio_raw: float | None = (bookmarks / likes) if (bookmarks is not None and likes is not None and likes > 0) else None

        if baseline_issue and baseline is None:
            reasons_skip.append(baseline_issue)
        elif primary_val is None:
            reasons_skip.append(f"missing_{metric}")
        elif r_raw is None:
            reasons_skip.append("missing_baseline_or_metric")
        elif r_raw < min_r:
            reasons_skip.append(f"R<{min_r}")

        if min_save_ratio > 0:
            if save_ratio_raw is None:
                if not allow_missing_bookmarks:
                    reasons_skip.append("missing_bookmarks_or_likes")
            elif save_ratio_raw < min_save_ratio:
                reasons_skip.append(f"save_ratio<{min_save_ratio}")

        # Compare strictly on unrounded floats
        tier = "skip"
        if not reasons_skip:
            if (r_raw or 0.0) >= max(min_r * 2.0, 10.0) and (
                allow_missing_bookmarks or (save_ratio_raw is not None and save_ratio_raw >= min_save_ratio)
            ):
                tier = "S_priority"
            else:
                tier = "A_candidate"
        elif (
            author
            and save_ratio_raw is not None
            and likes is not None
            and save_ratio_raw >= max(min_save_ratio * 1.5, 2.0)
            and likes >= min_likes * 5
        ):
            tier = "B_structure_template"

        evaluated.append(
            {
                "id": post.get("id") or post.get("url") or "",
                "author": author or None,
                "created_at": post.get("created_at") or None,
                "title": post.get("title") or "",
                "followers": int(followers) if followers is not None else None,
                metric: int(primary_val) if primary_val is not None else None,
                "baseline_median": round(baseline, 1) if baseline is not None else None,
                "baseline_samples": baseline_samples if baseline_samples >= 0 else "explicit",
                "R": round(r_raw, 2) if r_raw is not None else None,
                "likes": int(likes) if likes is not None else None,
                "bookmarks": int(bookmarks) if bookmarks is not None else None,
                "save_to_like_ratio": round(save_ratio_raw, 2) if save_ratio_raw is not None else None,
                "tier": tier,
                "skip_reasons": reasons_skip,
                "_sort_r": r_raw or 0.0,
                "_sort_sr": save_ratio_raw or 0.0,
            }
        )

    tier_order = {"S_priority": 0, "A_candidate": 1, "B_structure_template": 2, "skip": 3}
    evaluated.sort(key=lambda x: (tier_order.get(x["tier"], 9), -x["_sort_sr"], -x["_sort_r"]))
    for item in evaluated:
        item.pop("_sort_r", None)
        item.pop("_sort_sr", None)

    selected_items = [x for x in evaluated if x["tier"] in ("S_priority", "A_candidate")]
    reference_templates = [x for x in evaluated if x["tier"] == "B_structure_template"]
    return {
        "total": len(evaluated),
        "selected": len(selected_items),
        "reference_template_count": len(reference_templates),
        "thresholds": {
            "metric": metric,
            "min_r": min_r,
            "min_save_ratio": min_save_ratio,
            "max_followers": max_followers,
            "min_likes": min_likes,
            "window": window,
            "min_history": min_history,
            "allow_missing_bookmarks": allow_missing_bookmarks,
        },
        "selected_items": selected_items,
        "reference_templates": reference_templates,
        "items": evaluated,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Score and filter viral content candidates without future leakage.")
    parser.add_argument("--input", required=True, help="Path to JSON or CSV file of posts")
    parser.add_argument("--metric", default="views", help="Primary metric for R baseline (default: views)")
    parser.add_argument("--min-r", type=float, default=5.0, help="Minimum R multiple vs author prior rolling median")
    parser.add_argument("--min-save-ratio", type=float, default=1.5, help="Minimum bookmarks/likes ratio")
    parser.add_argument("--max-followers", type=int, default=None, help="Optional max follower filter")
    parser.add_argument("--min-likes", type=int, default=50, help="Minimum likes noise floor")
    parser.add_argument("--window", type=int, default=20, help="Prior rolling history window size (default: 20)")
    parser.add_argument("--min-history", type=int, default=10, help="Minimum prior posts required for rolling median (default: 10)")
    parser.add_argument(
        "--allow-missing-bookmarks",
        action="store_true",
        help="Allow posts missing bookmark counts to qualify on R alone",
    )
    parser.add_argument("--out", default=None, help="Optional JSON output path")
    args = parser.parse_args()

    posts = load_records(Path(args.input))
    report = score_posts(
        posts,
        metric=args.metric,
        min_r=args.min_r,
        min_save_ratio=args.min_save_ratio,
        max_followers=args.max_followers,
        min_likes=args.min_likes,
        window=args.window,
        min_history=args.min_history,
        allow_missing_bookmarks=args.allow_missing_bookmarks,
    )

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"Scanned {report['total']} posts -> selected {report['selected']} threshold-passing candidates "
        f"(+ {report['reference_template_count']} B_structure_template references):"
    )
    for item in report["selected_items"]:
        print(
            f"  [{item['tier']}] {item['author']} | R={item['R']} | save/like={item['save_to_like_ratio']} "
            f"| likes={item['likes']} | {item['title'][:50]}"
        )
    if report["reference_templates"]:
        print("Reference structural templates (excluded from selected count):")
        for item in report["reference_templates"]:
            print(
                f"  [{item['tier']}] {item['author']} | R={item['R']} | save/like={item['save_to_like_ratio']} "
                f"| likes={item['likes']} | {item['title'][:50]}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
