#!/usr/bin/env python3
"""Validate a 3-question viral peel and compile a standardized remix_brief.json for viral-remix."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROUTE_MAP: dict[str, dict[str, str]] = {
    "cards_layout": {
        "route": "cards_code",
        "next_skill": "viral-remix",
        "recommendation": "走 viral-remix 路线 A（多页图文 HTML 模板 + JSON 数据 + check_cards.py 2x 渲染自检）。",
    },
    "ui_motion": {
        "route": "motion_code",
        "next_skill": "viral-remix",
        "recommendation": "走 viral-remix 路线 B（probe_video.py 拆轴 + window.renderAt(t) 逐帧渲染 + 看片自检返工）。",
    },
    "live_action": {
        "route": "video_model",
        "next_skill": "none_use_video_model",
        "recommendation": "该样板依赖真人实拍、微表情或真实物理光影，不建议硬写纯代码，请改用视频生成模型出片。",
    },
    "hybrid_overlay": {
        "route": "hybrid_code_overlay",
        "next_skill": "viral-remix",
        "recommendation": "先用实拍或视频生成模型出底片，再用 viral-remix 代码层叠加不可出错的文字、价签与标注框。",
    },
}

PLACEHOLDER_RE = re.compile(
    r"^(?:(?:tbd|todo|n/?a|placeholder|xxx+)(?![A-Za-z0-9])|(?:请填写|请填|待补充|待定|待填|填写|暂无|示例)|无$)",
    re.IGNORECASE,
)
SAFE_QUERY_KEYS: frozenset[str] = frozenset({"lang", "v", "t", "page", "tab"})
ASCII_BRAND_RE = re.compile(r"^[A-Za-z0-9_.\- ]+$")


def _require_str_field(val: Any, field_name: str, errors: list[str], *, allow_none: bool = True) -> str:
    if val is None:
        return "" if allow_none else ""
    if not isinstance(val, str):
        errors.append(f"invalid_type_{field_name}: '{field_name}' 必须是字符串，收到 {type(val).__name__}。")
        return ""
    return re.sub(r"\s+", " ", val).strip()


def _require_str_list(val: Any, field_name: str, errors: list[str]) -> list[str]:
    if val is None:
        return []
    if not isinstance(val, list):
        errors.append(f"invalid_type_{field_name}: '{field_name}' 必须是字符串数组。")
        return []
    cleaned: list[str] = []
    for idx, item in enumerate(val):
        if not isinstance(item, str):
            errors.append(f"invalid_item_{field_name}_{idx}: '{field_name}[{idx}]' 必须是字符串，收到 {type(item).__name__}。")
            continue
        text = re.sub(r"\s+", " ", item).strip()
        if text:
            cleaned.append(text)
    return cleaned


def _extract_basename(raw: str) -> str:
    """Extract only the final filename segment across POSIX, Windows, UNC, and file:// paths."""
    trimmed = raw.strip().rstrip("/\\")
    if not trimmed:
        return ""
    segments = [seg for seg in re.split(r"[\\/]+", trimmed) if seg]
    if not segments:
        return ""
    last = segments[-1].split("#", 1)[0].split("?", 1)[0].strip()
    return last


def _sanitize_source_ref(raw: str) -> str:
    text = raw.strip()
    if not text:
        return ""
    # Any backslash indicates a Windows/UNC/mixed-slash local path -> extract basename only
    if "\\" in text:
        return _extract_basename(text)
    # Always strip file:// URIs down to pure basename (never keep local host directories)
    if re.match(r"^file://", text, re.IGNORECASE):
        return _extract_basename(urlsplit(text).path)
    is_http = bool(re.match(r"^https?://", text, re.IGNORECASE))
    is_proto_rel = text.startswith("//") and len(text) > 2 and text[2] != "/"
    if is_http or is_proto_rel:
        parts = urlsplit(f"https:{text}" if is_proto_rel else text)
        host = parts.hostname or ""
        # Treat //host without a dot (e.g. POSIX UNC //fileserver/share/demo.mp4) as a local network path -> basename
        if is_proto_rel and "." not in host and ":" not in host:
            return _extract_basename(text)
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        netloc = f"{host}:{parts.port}" if parts.port else host
        kept_params = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False) if k.lower() in SAFE_QUERY_KEYS]
        clean_query = urlencode(kept_params, doseq=True)
        scheme = "" if is_proto_rel else parts.scheme.lower()
        return urlunsplit((scheme, netloc, parts.path, clean_query, ""))
    return _extract_basename(text)


def _hook_contains_brand(hook_text: str, raw_brand: str) -> bool:
    brand = raw_brand.strip().lstrip("@").strip()
    if not brand:
        return False
    if ASCII_BRAND_RE.fullmatch(brand):
        pattern = re.compile(rf"(?<![A-Za-z0-9_])@?{re.escape(brand)}(?![A-Za-z0-9_])", re.IGNORECASE)
        return bool(pattern.search(hook_text))
    return brand.lower() in hook_text.lower()


def validate_and_compile_brief(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Peel input must be a JSON object")

    errors: list[str] = []
    warnings: list[str] = []

    hook_3s = _require_str_field(payload.get("hook_3s"), "hook_3s", errors)
    production_type = _require_str_field(payload.get("production_type"), "production_type", errors)
    target_topic = _require_str_field(payload.get("target_topic"), "target_topic", errors)
    target_platform = _require_str_field(payload.get("target_platform"), "target_platform", errors) or "X"
    raw_source = payload.get("source_ref") if payload.get("source_ref") is not None else payload.get("source_url")
    source_ref = _sanitize_source_ref(_require_str_field(raw_source, "source_ref", errors))

    original_brands = _require_str_list(payload.get("original_brands"), "original_brands", errors)
    original_assets = _require_str_list(payload.get("original_assets"), "original_assets", errors)
    keep_skeleton = _require_str_list(payload.get("keep_skeleton"), "keep_skeleton", errors)

    # Question 1: De-branded 3-second stop-scroll mechanism
    if len(re.sub(r"\s+", "", hook_3s)) < 10 or PLACEHOLDER_RE.match(hook_3s):
        errors.append("q1_hook_3s_too_short: 前 3 秒让人停下来看的原因描述过短或仍是占位符，必须用一句完整大白话说清。")
    else:
        for brand in original_brands:
            if _hook_contains_brand(hook_3s, brand):
                errors.append(
                    f"q1_brand_not_peeled: 前 3 秒钩子仍包含原品牌/账号名 '{brand}'，请脱掉原壳子只保留抽象结构机关。"
                )

    # Question 2: Production controllability & route split
    if production_type not in ROUTE_MAP:
        allowed = ", ".join(ROUTE_MAP.keys())
        errors.append(f"q2_invalid_production_type: 'production_type' 必须为 [{allowed}] 之一，收到 {production_type!r}。")
        route_info = {"route": "blocked", "next_skill": "none", "recommendation": ""}
    else:
        route_info = ROUTE_MAP[production_type]
        if route_info["route"] == "video_model":
            warnings.append("route_video_model_only: 该样板属于实拍/写实表演类，不适合进入纯代码复刻，请改用视频生成模型。")

    # Question 3: Real first-hand user assets (anti-empty-shell check)
    valid_assets = [a for a in original_assets if not PLACEHOLDER_RE.match(a) and len(a) >= 4]
    if not valid_assets:
        errors.append("q3_missing_original_assets: 缺少真实一手素材/数据/步骤；没有真料填进去时不要开工复刻。")
    elif len(valid_assets) < len(original_assets):
        warnings.append("q3_some_placeholder_assets_dropped: 已忽略部分占位符或过短素材项，请确认剩余一手料足够支撑成片。")

    if not target_topic or PLACEHOLDER_RE.match(target_topic):
        errors.append("missing_target_topic: 请填清要替换成的原创主题 'target_topic'。")

    valid_skeleton = [x for x in keep_skeleton if not PLACEHOLDER_RE.match(x)]
    if not valid_skeleton:
        warnings.append("empty_keep_skeleton: 建议列出 2–4 条需要保留的骨架元素（如边距层级、镜头曲线、卡片区块顺序）。")

    metrics = payload.get("source_metrics")
    if metrics is not None and not isinstance(metrics, dict):
        errors.append("invalid_type_source_metrics: 'source_metrics' 必须是 JSON 对象。")
        metrics = {}

    passed = len(errors) == 0
    return {
        "status": "READY" if passed else "BLOCKED",
        "passed": passed,
        "route": route_info["route"] if passed else "blocked",
        "next_skill": route_info["next_skill"] if passed else "none",
        "recommendation": route_info["recommendation"] if passed else "请先补齐上方报错项再重新校验。",
        "errors": errors,
        "warnings": warnings,
        "brief": {
            "source_ref": source_ref,
            "source_metrics": metrics or {},
            "hook_3s": hook_3s,
            "production_type": production_type,
            "keep_skeleton": valid_skeleton,
            "target_platform": target_platform,
            "target_topic": target_topic,
            "original_assets": valid_assets,
        },
    }


def make_peel_template() -> dict[str, Any]:
    """Generate a blank starter template that remains BLOCKED until filled with real answers."""
    return {
        "source_ref": "",
        "source_metrics": {"R": None, "save_to_like_ratio": None, "likes": None, "bookmarks": None},
        "original_brands": [],
        "hook_3s": "请填写：脱掉原品牌和作者后，前 3 秒靠什么让人停下来看？",
        "production_type": "cards_layout",
        "keep_skeleton": ["请填写需要保留的 2-4 条结构或镜头骨架"],
        "target_platform": "X",
        "target_topic": "请填写要替换成的原创主题名称",
        "original_assets": ["待补充：填入你手里真实的一手实测数据、踩坑记录或可跑步骤"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a 3-question viral peel and emit remix_brief.json.")
    parser.add_argument("--input", help="Path to peel input JSON")
    parser.add_argument("--out", default=None, help="Output path for compiled remix_brief.json")
    parser.add_argument("--init-template", default=None, help="Write a blank peel_input.json template and exit")
    args = parser.parse_args()

    try:
        if args.init_template and args.input:
            raise ValueError("--init-template cannot be combined with --input")

        if args.init_template:
            tpl_path = Path(args.init_template)
            tpl_path.parent.mkdir(parents=True, exist_ok=True)
            tpl_path.write_text(json.dumps(make_peel_template(), ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"Wrote blank starter peel template: {tpl_path.name} (fill in all 3 questions before compiling)")
            return 0

        if not args.input:
            raise ValueError("Provide either --input <peel_input.json> or --init-template <path>")

        in_path = Path(args.input)
        if args.out and in_path.resolve() == Path(args.out).resolve():
            raise ValueError("--out cannot overwrite --input; choose a separate output path")

        raw = json.loads(in_path.read_text(encoding="utf-8"))
        compiled = validate_and_compile_brief(raw)

        if args.out:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(compiled, ensure_ascii=False, indent=2), encoding="utf-8")
    except FileNotFoundError as exc:
        name = _extract_basename(str(exc.filename)) if exc.filename else "input"
        print(f"Error: file not found ({name})", file=sys.stderr)
        return 2
    except (json.JSONDecodeError, ValueError, OSError) as exc:
        msg = f"{type(exc).__name__}: {exc.strerror}" if isinstance(exc, OSError) and exc.strerror else str(exc)
        print(f"Error: {msg}", file=sys.stderr)
        return 2

    print(f"Peel status: {compiled['status']} | route={compiled['route']} | next_skill={compiled['next_skill']}")
    for err in compiled["errors"]:
        print(f"  [ERR] {err}")
    for warn in compiled["warnings"]:
        print(f"  [WARN] {warn}")
    if compiled["passed"]:
        print(f"  Next: {compiled['recommendation']}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
