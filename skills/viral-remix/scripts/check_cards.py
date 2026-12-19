#!/usr/bin/env python3
"""Render data-driven HTML knowledge cards at 2x supersampling and enforce strict DOM/SVG geometry & font checks."""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from pathlib import Path
from typing import Any

DOM_CHECK_JS = """
() => {
  const errors = [];
  const warnings = [];
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const root = document.getElementById('root') || document.querySelector('.card') || document.body;
  const rootRect = root.getBoundingClientRect();

  // 1. Check viewport, body, and root card container scroll overflow unconditionally
  for (const [label, el] of [['documentElement', document.documentElement], ['body', document.body], ['root', root]]) {
    if (!el) continue;
    const maxW = label === 'root' ? el.clientWidth : vw;
    const maxH = label === 'root' ? el.clientHeight : vh;
    if (el.scrollHeight > maxH + 1) {
      errors.push(`${label}_vertical_overflow: ${Math.ceil(el.scrollHeight)} > ${Math.ceil(maxH)}`);
    }
    if (el.scrollWidth > maxW + 1) {
      errors.push(`${label}_horizontal_overflow: ${Math.ceil(el.scrollWidth)} > ${Math.ceil(maxW)}`);
    }
  }

  // 2. Check ALL visible non-SVG descendants inside root for bounds clipping and internal overflow
  const checkedNodes = root.querySelectorAll('*');
  for (const el of checkedNodes) {
    if (el.closest('svg') || el.tagName === 'SCRIPT' || el.tagName === 'STYLE') continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    const snippet = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ').slice(0, 22);
    if (r.right > rootRect.right + 1.5 || r.left < rootRect.left - 1.5) {
      errors.push(`bounds_horizontal_${el.tagName}: "${snippet}" (${Math.round(r.left)}..${Math.round(r.right)} vs ${Math.round(rootRect.left)}..${Math.round(rootRect.right)})`);
    }
    if (r.bottom > rootRect.bottom + 1.5 || r.top < rootRect.top - 1.5) {
      errors.push(`bounds_vertical_${el.tagName}: "${snippet}" (${Math.round(r.top)}..${Math.round(r.bottom)} vs ${Math.round(rootRect.top)}..${Math.round(rootRect.bottom)})`);
    }
    if (el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 2) {
      errors.push(`text_h_overflow_${el.tagName}: "${snippet}" (${Math.ceil(el.scrollWidth)}>${Math.ceil(el.clientWidth)})`);
    }
    if (el.clientHeight > 0 && el.scrollHeight > el.clientHeight + 2) {
      errors.push(`text_v_overflow_${el.tagName}: "${snippet}" (${Math.ceil(el.scrollHeight)}>${Math.ceil(el.clientHeight)})`);
    }
  }

  // 3. Check SVG text clipping against SVG canvas, parent node <rect>, and pairwise text collisions
  for (const svg of document.querySelectorAll('svg')) {
    const sb = svg.getBoundingClientRect();
    const textBoxes = [];
    for (const t of svg.querySelectorAll('text')) {
      const tb = t.getBoundingClientRect();
      const txt = (t.textContent || '').trim();
      textBoxes.push({ txt, tb });
      if (tb.left < sb.left - 1 || tb.right > sb.right + 1 || tb.top < sb.top - 1 || tb.bottom > sb.bottom + 1) {
        errors.push(`svg_canvas_clip: "${txt}"`);
      }
      const group = t.closest('g');
      if (group) {
        const rect = group.querySelector('rect');
        if (rect) {
          const rb = rect.getBoundingClientRect();
          if (tb.left < rb.left + 2 || tb.right > rb.right - 2 || tb.top < rb.top + 1 || tb.bottom > rb.bottom - 1) {
            errors.push(`svg_node_overflow: "${txt}" (text=${Math.round(tb.width)}x${Math.round(tb.height)} vs box=${Math.round(rb.width)}x${Math.round(rb.height)})`);
          }
        }
      }
    }
    for (let i = 0; i < textBoxes.length; i++) {
      for (let j = i + 1; j < textBoxes.length; j++) {
        const a = textBoxes[i].tb;
        const b = textBoxes[j].tb;
        const overlap = !(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top);
        if (overlap) {
          errors.push(`svg_text_overlap: "${textBoxes[i].txt}" <-> "${textBoxes[j].txt}"`);
        }
      }
    }
  }

  // 4. Report declared computed fonts and loaded font faces
  const h1 = root.querySelector('h1');
  const computedFonts = {
    body: getComputedStyle(document.body).fontFamily,
    h1: h1 ? getComputedStyle(h1).fontFamily : '',
  };
  const loadedFonts = [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family);
  const cjkRe = /(PingFang|Songti|Hiragino|Source Han|Noto Sans CJK|Noto Serif CJK|Microsoft YaHei|SimHei|SimSun|Heiti)/i;
  if (!cjkRe.test(computedFonts.body) && !cjkRe.test(computedFonts.h1)) {
    warnings.push(`no_preferred_cjk_font_declared: body="${computedFonts.body}"`);
  }
  return { errors, warnings, computedFonts, loadedFonts: [...new Set(loadedFonts)] };
}
"""


def _import_deps():
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("Missing dependency 'Pillow'. Install with: pip install pillow") from exc
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency 'playwright'. Install with: pip install playwright && playwright install chromium"
        ) from exc
    return Image, sync_playwright


def launch_browser(p):
    try:
        return p.chromium.launch()
    except Exception:
        for channel in ("chrome", "msedge"):
            try:
                return p.chromium.launch(channel=channel)
            except Exception:
                continue
        raise


def render_cards(
    template_path: Path,
    data_path: Path,
    out_dir: Path,
    width: int,
    height: int,
    scale: int = 2,
    strict: bool = True,
) -> dict[str, Any]:
    if width < 64 or height < 64:
        raise ValueError(f"Invalid canvas size: {width}x{height}")
    if scale < 1 or scale > 4:
        raise ValueError(f"scale must be between 1 and 4, got {scale}")

    Image, sync_playwright = _import_deps()

    t0 = time.perf_counter()
    payload = json.loads(data_path.read_text(encoding="utf-8"))
    cards = payload.get("cards", [])
    if not isinstance(cards, list) or not cards:
        raise ValueError("cards_data.json must contain a non-empty 'cards' array")

    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    has_errors = False

    with tempfile.TemporaryDirectory(prefix="viral_remix_raw_") as tmp_name:
        tmp_dir = Path(tmp_name)
        with sync_playwright() as p:
            browser = launch_browser(p)
            try:
                page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=scale)
                # Block non-local network requests during offline card rendering
                page.route(
                    "**/*",
                    lambda route: route.continue_()
                    if route.request.url.startswith(("file://", "data:", "blob:"))
                    else route.abort(),
                )
                page.goto(template_path.resolve().as_uri(), wait_until="load")

                for idx, card in enumerate(cards, 1):
                    card_ctx = {
                        "meta": {k: v for k, v in payload.items() if k != "cards"},
                        "card": card,
                        "index": idx,
                        "total": len(cards),
                    }
                    page.evaluate("(ctx) => window.renderCard(ctx)", card_ctx)
                    page.evaluate("() => document.fonts.ready")
                    check = page.evaluate(DOM_CHECK_JS)
                    if check["errors"]:
                        has_errors = True

                    raw_png = tmp_dir / f"card_{idx:02d}.png"
                    final_png = out_dir / f"card_{idx:02d}.png"
                    page.screenshot(path=str(raw_png))
                    with Image.open(raw_png) as im_raw:
                        im_raw.convert("RGB").resize((width, height), Image.Resampling.LANCZOS).save(
                            final_png, optimize=True
                        )
                    results.append(
                        {
                            "page": idx,
                            "file": final_png.name,
                            "errors": check["errors"],
                            "warnings": check["warnings"],
                            "computed_fonts": check["computedFonts"],
                            "loaded_fonts": check["loadedFonts"],
                        }
                    )
            finally:
                browser.close()

    elapsed = round(time.perf_counter() - t0, 2)
    summary = {"elapsed_s": elapsed, "count": len(results), "size": [width, height], "pages": results}
    (out_dir / "render_report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Rendered {len(results)} cards ({width}x{height}) in {elapsed}s")
    for r in results:
        status = "PASS" if not r["errors"] else f"FAIL ({len(r['errors'])})"
        print(f"  {r['file']}: {status}")
        for err in r["errors"]:
            print(f"    - [ERR] {err}")
        for warn in r["warnings"]:
            print(f"    - [WARN] {warn}")

    if strict and has_errors:
        raise SystemExit(1)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Render HTML knowledge cards at 2x and check DOM/SVG geometry.")
    parser.add_argument("--template", required=True, help="HTML template exposing window.renderCard(ctx)")
    parser.add_argument("--data", required=True, help="JSON file containing meta + cards[]")
    parser.add_argument("--out-dir", required=True, help="Output directory for PNG cards")
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--scale", type=int, default=2)
    parser.add_argument("--no-strict", action="store_true", help="Do not exit non-zero on geometry errors")
    args = parser.parse_args()

    render_cards(
        template_path=Path(args.template),
        data_path=Path(args.data),
        out_dir=Path(args.out_dir),
        width=args.width,
        height=args.height,
        scale=args.scale,
        strict=not args.no_strict,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
