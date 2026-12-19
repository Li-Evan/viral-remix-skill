#!/usr/bin/env python3
"""End-to-end & regression tests for viral-remix-skill scripts and templates."""

from __future__ import annotations

import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FINDER_DIR = ROOT / "skills" / "viral-finder"
FINDER_SCRIPTS_DIR = FINDER_DIR / "scripts"
FINDER_REFS_DIR = FINDER_DIR / "references"
SKILL_DIR = ROOT / "skills" / "viral-remix"
SCRIPTS_DIR = SKILL_DIR / "scripts"
REFS_DIR = SKILL_DIR / "references"

sys.path.insert(0, str(FINDER_SCRIPTS_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))
import build_queries  # noqa: E402
import check_cards  # noqa: E402
import peel_brief  # noqa: E402
import probe_video  # noqa: E402
import render_video  # noqa: E402
import score_virals  # noqa: E402


def _make_wav(path: Path, duration_s: float, sr: int = 16000) -> None:
    n = max(1, int(sr * duration_s))
    frames = bytearray()
    for i in range(n):
        t = i / sr
        amp = 12000 if (0.15 <= t <= 0.20) else 200
        val = int(amp * math.sin(2.0 * math.pi * 880.0 * t))
        frames.extend(struct.pack("<h", val))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(bytes(frames))


class ScoreViralsRegressionTests(unittest.TestCase):
    def test_no_future_leakage_and_prior_only_median(self) -> None:
        # 5 prior baseline posts at 1000 views, then candidate at 8000 views (R=8.0)
        base_posts = [
            {
                "id": f"p{i}",
                "author": "@creator",
                "created_at": f"2026-01-0{i}T00:00:00Z",
                "followers": 2000,
                "views": 1000,
                "likes": 60,
                "bookmarks": 100,
            }
            for i in range(1, 6)
        ]
        candidate = {
            "id": "cand",
            "author": "@creator",
            "created_at": "2026-01-10T00:00:00Z",
            "followers": 2000,
            "views": 8000,
            "likes": 200,
            "bookmarks": 400,
        }
        rep_before = score_virals.score_posts(base_posts + [candidate], min_r=5.0, min_save_ratio=1.5, min_history=5)
        cand_before = next(x for x in rep_before["items"] if x["id"] == "cand")
        self.assertEqual(cand_before["R"], 8.0)
        self.assertEqual(cand_before["tier"], "A_candidate")

        # Add 20 future viral posts at 10000 views; candidate's R MUST stay 8.0 (zero future leakage)
        future_posts = [
            {
                "id": f"f{i}",
                "author": "@creator",
                "created_at": f"2026-02-{i:02d}T00:00:00Z",
                "followers": 2000,
                "views": 10000,
                "likes": 200,
                "bookmarks": 100,
            }
            for i in range(1, 21)
        ]
        rep_after = score_virals.score_posts(
            base_posts + [candidate] + future_posts, min_r=5.0, min_save_ratio=1.5, min_history=5
        )
        cand_after = next(x for x in rep_after["items"] if x["id"] == "cand")
        self.assertEqual(cand_after["R"], 8.0)
        self.assertEqual(cand_after["tier"], "A_candidate")

    def test_unrounded_thresholds_missing_bookmarks_and_b_tier_separation(self) -> None:
        posts = [
            # R=10 but bookmarks missing -> must NOT enter S_priority
            {
                "id": "no_bm",
                "author": "@a",
                "created_at": "2026-01-10T00:00:00Z",
                "followers": 1000,
                "views": 10000,
                "baseline_median": 1000,
                "likes": 200,
                "bookmarks": None,
            },
            # R=4.996 (< 5.0) & save_ratio=1.496 (< 1.5) -> must NOT round up to pass!
            {
                "id": "round_edge",
                "author": "@b",
                "created_at": "2026-01-10T00:00:00Z",
                "followers": 1000,
                "views": 4996,
                "baseline_median": 1000,
                "likes": 1000,
                "bookmarks": 1496,
            },
            # Large account high bookmark template -> B_structure_template, excluded from selected
            {
                "id": "big_tpl",
                "author": "@big",
                "created_at": "2026-01-10T00:00:00Z",
                "followers": 100000,
                "views": 50000,
                "baseline_median": 50000,
                "likes": 1000,
                "bookmarks": 3000,
            },
        ]
        rep = score_virals.score_posts(posts, min_r=5.0, min_save_ratio=1.5, max_followers=5000, min_likes=50)
        by_id = {x["id"]: x for x in rep["items"]}
        self.assertEqual(by_id["no_bm"]["tier"], "skip")
        self.assertIn("missing_bookmarks_or_likes", by_id["no_bm"]["skip_reasons"])
        self.assertEqual(by_id["round_edge"]["tier"], "skip")
        self.assertIn("R<5.0", by_id["round_edge"]["skip_reasons"])
        self.assertIn("save_ratio<1.5", by_id["round_edge"]["skip_reasons"])
        self.assertEqual(by_id["big_tpl"]["tier"], "B_structure_template")
        self.assertEqual(rep["selected"], 0)
        self.assertEqual(rep["reference_template_count"], 1)

    def test_rejects_nan_infinity_and_missing_author(self) -> None:
        with self.assertRaises(ValueError):
            score_virals.score_posts([{"author": "@a", "views": float("nan"), "likes": 100}])
        with self.assertRaises(ValueError):
            score_virals.score_posts([{"author": "@a", "views": float("inf"), "likes": 100}])
        rep = score_virals.score_posts([{"id": "anon", "views": 9000, "likes": 100, "bookmarks": 200}])
        self.assertIn("missing_author_or_created_at", rep["items"][0]["skip_reasons"])
        # Non-string authors (False, [], {}) MUST NOT enter S_priority, A_candidate, or B_structure_template (even with baseline_median)
        for bad_author in (False, [], {}):
            rep_bad = score_virals.score_posts(
                [{"id": "bad_a", "author": bad_author, "baseline_median": 1000, "views": 90000, "likes": 1000, "bookmarks": 3000}]
            )
            self.assertEqual(rep_bad["items"][0]["tier"], "skip")
            self.assertIn("missing_author", rep_bad["items"][0]["skip_reasons"])

    def test_typed_candidate_ignores_untyped_history(self) -> None:
        # 10 untyped low-view posts must NOT pollute a typed "video" candidate's baseline
        untyped = [
            {
                "id": f"u{i}",
                "author": "@mix",
                "created_at": f"2026-01-{i:02d}T00:00:00Z",
                "followers": 2000,
                "views": 100,
                "likes": 20,
                "bookmarks": 20,
            }
            for i in range(1, 11)
        ]
        typed_cand = {
            "id": "v_cand",
            "author": "@mix",
            "created_at": "2026-01-20T00:00:00Z",
            "content_type": "video",
            "followers": 2000,
            "views": 1000,
            "likes": 200,
            "bookmarks": 400,
        }
        rep = score_virals.score_posts(untyped + [typed_cand], min_r=5.0, min_save_ratio=1.5)
        cand = next(x for x in rep["items"] if x["id"] == "v_cand")
        self.assertEqual(cand["tier"], "skip")
        self.assertTrue(any("insufficient_history" in r for r in cand["skip_reasons"]), cand["skip_reasons"])

    def test_bundled_sample_candidates_scores_cleanly(self) -> None:
        posts = score_virals.load_records(FINDER_REFS_DIR / "sample-candidates.json")
        rep = score_virals.score_posts(posts, min_r=5.0, min_save_ratio=1.5, min_history=10)
        self.assertEqual(rep["selected"], 1)
        self.assertEqual(rep["selected_items"][0]["id"], "breakout_s")
        self.assertEqual(rep["selected_items"][0]["tier"], "S_priority")
        self.assertEqual(rep["reference_template_count"], 1)
        self.assertEqual(rep["reference_templates"][0]["id"], "big_account_template")


class ViralFinderQueriesAndPeelTests(unittest.TestCase):
    def test_build_queries_sanitizes_and_validates(self) -> None:
        res = build_queries.build_search_queries(
            topics=['AI Agent\n"(test)"', "workflow"], fmt="all", lang="en", min_faves=1000, days=30
        )
        self.assertEqual(len(res["queries"]), 4)
        q0 = res["queries"][0]["query"]
        self.assertIn('"AI Agent test"', q0)
        self.assertIn("filter:images", q0)
        self.assertNotIn("\n", q0)
        self.assertIn("from:OpenAIDevs", res["queries"][3]["query"])

        # min_faves=0 must NOT force min_faves:100 or min_faves:300
        res_zero = build_queries.build_search_queries(topics=["AI"], fmt="all", lang="en", min_faves=0, days=None)
        for q in res_zero["queries"]:
            self.assertNotIn("min_faves:", q["query"])

        # Reserved search operators & extreme values MUST be rejected
        for bad_topic in ('""()', "from:dummy", "AI OR crypto", "-filter:images", "lang:fr", "since:2020-01-01"):
            with self.subTest(bad_topic=bad_topic):
                with self.assertRaises(ValueError):
                    build_queries.build_search_queries(topics=[bad_topic], fmt="all")
        with self.assertRaises(ValueError):
            build_queries.build_search_queries(topics=["AI"], fmt="bad")
        with self.assertRaises(ValueError):
            build_queries.build_search_queries(topics=["AI"], min_faves=-1)
        with self.assertRaises(ValueError):
            build_queries.build_search_queries(topics=["AI"], min_faves=10**20)

        # CLI path collision (--out == --init-template) MUST fail cleanly
        with tempfile.TemporaryDirectory() as tmp:
            same = str(Path(tmp) / "same.json")
            proc = subprocess.run(
                [sys.executable, str(FINDER_SCRIPTS_DIR / "build_queries.py"), "--topic", "AI", "--out", same, "--init-template", same],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)

    def test_peel_brief_enforces_three_questions_privacy_and_routing(self) -> None:
        # 0. Blank starter template (and partial Chinese placeholder edits) MUST stay BLOCKED
        blank = peel_brief.make_peel_template()
        res_blank = peel_brief.validate_and_compile_brief(blank)
        self.assertFalse(res_blank["passed"])
        self.assertEqual(res_blank["status"], "BLOCKED")
        self.assertEqual(res_blank["route"], "blocked")
        self.assertEqual(res_blank["next_skill"], "none")

        partial_placeholder = peel_brief.make_peel_template()
        partial_placeholder["original_assets"] = ["待补充实测数据"]
        res_partial = peel_brief.validate_and_compile_brief(partial_placeholder)
        self.assertFalse(res_partial["passed"])
        self.assertEqual(res_partial["status"], "BLOCKED")
        self.assertEqual(res_partial["route"], "blocked")
        self.assertGreaterEqual(len(res_partial["errors"]), 3)

        # 1. Credential URL (allowlist query params), Windows path, and UNC path sanitization + exact brand boundary matching
        cred_case = {
            "source_ref": "https://user:secretpass@example.com/demo/status/123?apiKey=1&apikey=2&accessToken=3&sessionid=4&authorization=5&lang=en#frag",
            "original_brands": ["@Example", "AI", "X"],
            "hook_3s": "Plain card layout shows workflow diagram and checklist cleanly.",
            "production_type": "cards_layout",
            "target_topic": "工作流速查卡",
            "original_assets": ["实测渲染 1.6 秒导出 6 张卡"],
        }
        res_cred = peel_brief.validate_and_compile_brief(cred_case)
        self.assertTrue(res_cred["passed"], res_cred["errors"])
        self.assertEqual(res_cred["brief"]["source_ref"], "https://example.com/demo/status/123?lang=en")

        # Protocol-relative URLs, file:// URIs, Windows & UNC paths MUST strip secrets and directory segments cleanly
        self.assertEqual(
            peel_brief._sanitize_source_ref("//user:pwd@example.org/path?apiKey=abc&lang=zh#sec"),
            "//example.org/path?lang=zh",
        )
        self.assertEqual(peel_brief._sanitize_source_ref("file:///Users/private/secret/ref.mp4"), "ref.mp4")
        self.assertEqual(peel_brief._sanitize_source_ref("//fileserver/share/team/demo.mp4"), "demo.mp4")
        self.assertEqual(peel_brief._sanitize_source_ref("//fileserver\\share\\team\\demo.mp4"), "demo.mp4")
        self.assertEqual(peel_brief._sanitize_source_ref("//fileserver/#private/demo.mp4"), "demo.mp4")
        self.assertEqual(peel_brief._sanitize_source_ref("C:\\Users\\Alice\\#private\\demo.mp4"), "demo.mp4")
        self.assertEqual(peel_brief._sanitize_source_ref("C:\\Users\\Alice\\Desktop\\demo.mp4"), "demo.mp4")
        self.assertEqual(peel_brief._sanitize_source_ref("\\\\fileserver\\share\\team\\demo.mp4"), "demo.mp4")
        self.assertEqual(peel_brief._sanitize_source_ref("/Users/private/secret/ref.mp4"), "ref.mp4")

        # Mixed EN+CN placeholders like TBD实测数据 / TODO实测数据 MUST be blocked
        for ph in ("TBD实测数据", "TODO实测数据"):
            mixed_ph = {
                "source_ref": "https://example.com/status/1",
                "original_brands": [],
                "hook_3s": "单页同时摊开矢量结构图和可复制命令让人直接收藏。",
                "production_type": "cards_layout",
                "target_topic": "排错速查卡",
                "original_assets": [ph],
            }
            res_ph = peel_brief.validate_and_compile_brief(mixed_ph)
            self.assertFalse(res_ph["passed"], f"Mixed placeholder should fail: {ph}")

        # Missing Windows/UNC/double-slash/hash-dir files on POSIX MUST NOT leak server or directory paths in CLI stderr
        for missing_path in (
            "C:\\Users\\Alice\\Desktop\\demo.mp4",
            "C:\\Users\\Alice\\#private\\demo.mp4",
            "//fileserver/share/team/demo.mp4",
            "//fileserver/#private/demo.mp4",
        ):
            proc_missing = subprocess.run(
                [sys.executable, str(FINDER_SCRIPTS_DIR / "peel_brief.py"), "--input", missing_path],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_missing.returncode, 2)
            self.assertNotIn("Alice", proc_missing.stderr)
            self.assertNotIn("fileserver", proc_missing.stderr)
            self.assertNotIn("#private", proc_missing.stderr)
            self.assertIn("demo.mp4", proc_missing.stderr)

        # Brand boundary: @Example catches Example, does NOT false-match @example2; single-char X caught cleanly
        self.assertTrue(peel_brief._hook_contains_brand("Example 零旁白 3 秒展开菜单", "@Example"))
        self.assertFalse(peel_brief._hook_contains_brand("@example2 零旁白 3 秒展开菜单", "@Example"))
        self.assertTrue(peel_brief._hook_contains_brand("发到 X 上 3 秒吸睛", "X"))
        self.assertFalse(peel_brief._hook_contains_brand("plain layout max width", "AI"))

        # 2. Non-string items & placeholder assets -> BLOCKED
        bad_types = {
            "original_brands": [],
            "hook_3s": "封面单页同时给出流程图和适用避坑双栏让人直接收藏。",
            "production_type": "cards_layout",
            "target_topic": "AI 避坑速查卡",
            "original_assets": [True, 1234, "TODO: fill later"],
        }
        res_types = peel_brief.validate_and_compile_brief(bad_types)
        self.assertFalse(res_types["passed"])
        self.assertEqual(res_types["route"], "blocked")

        # 3. Live action -> routes away from pure code to video_model with warning
        live_case = {
            "source_ref": "https://x.com/demo/status/123",
            "original_brands": [],
            "hook_3s": "真人近景微表情反差切镜配合强鼓点抓停留。",
            "production_type": "live_action",
            "target_topic": "新品开箱短片",
            "original_assets": ["实拍产品图 3 张"],
        }
        res_live = peel_brief.validate_and_compile_brief(live_case)
        self.assertTrue(res_live["passed"])
        self.assertEqual(res_live["route"], "video_model")
        self.assertEqual(res_live["next_skill"], "none_use_video_model")
        self.assertTrue(any("route_video_model_only" in w for w in res_live["warnings"]), res_live["warnings"])

        # 4. Valid filled brief -> READY & routes to viral-remix; CLI blocks input==output & --init-template+--input
        good = {
            "source_ref": "https://x.com/demo/status/999",
            "source_metrics": {"R": 8.5, "save_to_like_ratio": 2.4},
            "original_brands": ["OldTool"],
            "hook_3s": "单页同时摊开矢量结构图、适用避坑双栏和可复制命令让人立刻收藏。",
            "production_type": "cards_layout",
            "keep_skeleton": ["顶栏编号 + 宋体主标", "三节点流程图"],
            "target_platform": "X",
            "target_topic": "Agent 排错速查卡",
            "original_assets": ["实测 6 页 1.6 秒批量重导", "拦截行框溢出与 SVG 撞框"],
        }
        res_ok = peel_brief.validate_and_compile_brief(good)
        self.assertTrue(res_ok["passed"], res_ok["errors"])
        self.assertEqual(res_ok["status"], "READY")
        self.assertEqual(res_ok["route"], "cards_code")
        self.assertEqual(res_ok["next_skill"], "viral-remix")

        with tempfile.TemporaryDirectory() as tmp:
            p_in = Path(tmp) / "peel.json"
            p_in.write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
            proc_same = subprocess.run(
                [sys.executable, str(FINDER_SCRIPTS_DIR / "peel_brief.py"), "--input", str(p_in), "--out", str(p_in)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_same.returncode, 2)
            proc_both = subprocess.run(
                [sys.executable, str(FINDER_SCRIPTS_DIR / "peel_brief.py"), "--input", str(p_in), "--init-template", str(Path(tmp) / "t.json")],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_both.returncode, 2)


class CardRenderAndAuditRegressionTests(unittest.TestCase):
    def test_sample_passes_and_catches_xss_and_overflows(self) -> None:
        template = REFS_DIR / "card-template.html"
        sample_payload = json.loads((REFS_DIR / "sample-cards.json").read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # 1. Sample card passes cleanly AND preserves any existing PNGs outside temp dir
            out_ok = base / "ok"
            summary = check_cards.render_cards(template, REFS_DIR / "sample-cards.json", out_ok, 1080, 1920, strict=True)
            self.assertEqual(summary["pages"][0]["errors"], [])
            self.assertTrue(summary["pages"][0]["computed_fonts"]["body"])

            # 2. XSS injection in title must be treated as plain text, never creating <b> elements
            xss_payload = json.loads(json.dumps(sample_payload))
            xss_payload["cards"][0]["title"] = "<b>纯文本</b>"
            xss_json = base / "xss.json"
            xss_json.write_text(json.dumps(xss_payload, ensure_ascii=False), encoding="utf-8")
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = check_cards.launch_browser(p)
                try:
                    page = browser.new_page(viewport={"width": 1080, "height": 1920})
                    page.goto(template.resolve().as_uri(), wait_until="load")
                    page.evaluate(
                        "(ctx) => window.renderCard(ctx)",
                        {
                            "meta": {k: v for k, v in xss_payload.items() if k != "cards"},
                            "card": xss_payload["cards"][0],
                            "index": 1,
                            "total": 1,
                        },
                    )
                    self.assertEqual(page.locator("h1 b").count(), 0)
                    self.assertEqual(page.locator("h1").inner_text(), "<b>纯文本</b>")
                finally:
                    browser.close()

            # 3. 60 steps vertical overflow MUST fail audit
            v_over = json.loads(json.dumps(sample_payload))
            v_over["cards"][0]["steps"] = [f"第 {i} 步测试垂直溢出检测逻辑" for i in range(60)]
            v_json = base / "v_over.json"
            v_json.write_text(json.dumps(v_over, ensure_ascii=False), encoding="utf-8")
            rep_v = check_cards.render_cards(template, v_json, base / "out_v", 1080, 1920, strict=False)
            self.assertTrue(rep_v["pages"][0]["errors"], "Expected vertical overflow error")

            # 4. 110 unbroken ASCII letters horizontal overflow MUST fail audit
            h_over = json.loads(json.dumps(sample_payload))
            h_over["cards"][0]["title"] = "A" * 110
            h_json = base / "h_over.json"
            h_json.write_text(json.dumps(h_over, ensure_ascii=False), encoding="utf-8")
            rep_h = check_cards.render_cards(template, h_json, base / "out_h", 1080, 1920, strict=False)
            self.assertTrue(rep_h["pages"][0]["errors"], "Expected horizontal overflow error")

            # 5. SVG box overflow MUST fail audit
            svg_over = json.loads(json.dumps(sample_payload))
            svg_over["cards"][0]["flow"][1] = "这是一段故意超长会撑破中间矩形框的流程图文案测试"
            svg_json = base / "svg_over.json"
            svg_json.write_text(json.dumps(svg_over, ensure_ascii=False), encoding="utf-8")
            rep_svg = check_cards.render_cards(template, svg_json, base / "out_svg", 1080, 1920, strict=False)
            self.assertTrue(
                any("svg_node_overflow" in e for e in rep_svg["pages"][0]["errors"]),
                rep_svg["pages"][0]["errors"],
            )

            # 6. Plain <div> with overflow:hidden clipping text MUST fail audit
            plain_tpl = base / "plain_overflow.html"
            plain_tpl.write_text(
                "<!doctype html><html><body style='margin:0;width:400px;height:400px'>"
                "<div id='root' style='width:400px;height:400px'>"
                "<div style='width:40px;overflow:hidden;white-space:nowrap'>超长文本被普通div悄悄截断</div>"
                "</div><script>window.renderCard = () => {};</script></body></html>",
                encoding="utf-8",
            )
            rep_div = check_cards.render_cards(plain_tpl, REFS_DIR / "sample-cards.json", base / "out_div", 400, 400, strict=False)
            self.assertTrue(
                any("text_h_overflow_DIV" in e for e in rep_div["pages"][0]["errors"]),
                rep_div["pages"][0]["errors"],
            )


class VideoRenderAndProbeRegressionTests(unittest.TestCase):
    def test_short_audio_and_mismatched_compare_do_not_truncate_and_probe_is_clean(self) -> None:
        stage_html = REFS_DIR / "motion-stage-template.html"
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # 1. Invalid fps / duration rejected cleanly
            with self.assertRaises(ValueError):
                render_video.render_scene(stage_html, base / "bad.mp4", duration=1.0, fps=0)
            with self.assertRaises(ValueError):
                render_video.render_scene(stage_html, base / "bad2.mp4", duration=-1.0, fps=30)

            # 2. Short 0.4s audio on 1.5s video MUST produce full 1.5s (~45 frames @ 30fps)
            short_wav = base / "short.wav"
            _make_wav(short_wav, 0.4)
            v_long = base / "long.mp4"
            render_video.render_scene(
                stage_html, v_long, duration=1.5, fps=30, width=640, height=360, audio_path=short_wav
            )
            stats_long = render_video._probe_video_stats(v_long)
            self.assertGreaterEqual(stats_long["nb_frames"], 44)
            self.assertGreaterEqual(stats_long["duration"], 1.45)

            # 3. Short 0.2s video probed at 2fps MUST still yield >= 1 frame and store only basename
            v_short = base / "short.mp4"
            render_video.render_scene(stage_html, v_short, duration=0.2, fps=30, width=640, height=360)
            probe_out = base / "probe"
            rep1 = probe_video.probe_video_file(v_short, probe_out, fps=2.0, scale_width=320)
            self.assertGreaterEqual(rep1["frame_count"], 1)
            self.assertEqual(rep1["video_name"], "short.mp4")
            self.assertEqual(rep1["audio"]["audio_status"], "no_audio_stream")

            # Re-probing into same out_dir MUST NOT merge stale frames from first run
            rep2 = probe_video.probe_video_file(v_long, probe_out, fps=2.0, scale_width=320)
            self.assertNotEqual(rep2["frames_subdir"], rep1["frames_subdir"])
            self.assertEqual(rep2["audio"]["audio_status"], "ok")

            # 4. Side-by-side compare with 0.2s left + 1.5s right + labels MUST keep full 1.5s
            cmp_mp4 = base / "compare.mp4"
            render_video.render_side_by_side(
                v_short,
                v_long,
                cmp_mp4,
                duration=1.5,
                fps=30,
                left_label="原片",
                right_label="纯代码复刻",
            )
            stats_cmp = render_video._probe_video_stats(cmp_mp4)
            self.assertGreaterEqual(stats_cmp["nb_frames"], 44)
            self.assertGreaterEqual(stats_cmp["duration"], 1.45)

            # 5. Ultra-short 0.2s + 1.5s compare at low 2fps MUST NOT produce empty 0-frame video
            low_fps_cmp = base / "low_fps_cmp.mp4"
            render_video.render_side_by_side(v_short, v_long, low_fps_cmp, duration=1.5, fps=2)
            stats_low = render_video._probe_video_stats(low_fps_cmp)
            self.assertGreater(stats_low["width"], 0)
            self.assertGreaterEqual(stats_low["nb_frames"] or 0, 2)

            # 5b. Both sides 0.2s at 2fps (with and without labels) MUST render >= 1 frame
            both_short_nolabel = base / "both_short_nolabel.mp4"
            render_video.render_side_by_side(v_short, v_short, both_short_nolabel, duration=None, fps=2)
            self.assertGreaterEqual(render_video._probe_video_stats(both_short_nolabel)["nb_frames"] or 0, 1)
            both_short_label = base / "both_short_label.mp4"
            render_video.render_side_by_side(
                v_short, v_short, both_short_label, duration=None, fps=2, left_label="左", right_label="右"
            )
            self.assertGreaterEqual(render_video._probe_video_stats(both_short_label)["nb_frames"] or 0, 1)

            # 5c. Compare MP4 MUST strip inherited source metadata (artist/comment/location GPS)
            tagged_src = base / "tagged.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(v_short),
                    "-c",
                    "copy",
                    "-metadata",
                    "artist=PrivateCreator",
                    "-metadata",
                    "comment=/Users/private/secret_dir",
                    "-metadata",
                    "location=+0.0000+0.0000/",
                    str(tagged_src),
                ],
                check=True,
            )
            stripped_cmp = base / "stripped_cmp.mp4"
            render_video.render_side_by_side(tagged_src, v_short, stripped_cmp, duration=0.5, fps=10)
            tags_raw = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(stripped_cmp)],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            self.assertNotIn("PrivateCreator", tags_raw)
            self.assertNotIn("/Users/private", tags_raw)
            self.assertNotIn("+0.0000", tags_raw)

            # 5d. Hanging renderAt Promise MUST time out promptly via renderAt_timeout
            hang_html = base / "hang.html"
            hang_html.write_text(
                "<!doctype html><html><body><script>window.renderAt = () => new Promise(() => {});</script></body></html>",
                encoding="utf-8",
            )
            import time

            t_hang0 = time.monotonic()
            with self.assertRaises(Exception) as ctx:
                render_video.render_scene(hang_html, base / "hang.mp4", duration=0.5, fps=2, width=320, height=180, timeout=1.0)
            self.assertIn("renderAt_timeout", str(ctx.exception))
            self.assertLess(time.monotonic() - t_hang0, 8.0)

            # 6. Sanitized audio decode error MUST NOT leak host absolute path into JSON
            bad_out_wav = base / "nonexistent_dir" / "audio.wav"
            err_info = probe_video.extract_audio_energy(v_long, bad_out_wav, has_audio_stream=True)
            self.assertEqual(err_info["audio_status"], "decode_error")
            self.assertNotIn(str(base), json.dumps(err_info))

            # 7. CLI --left-label and --right-label work end-to-end
            cli_out = base / "cli_cmp.mp4"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "render_video.py"),
                    "--compare-left",
                    str(v_short),
                    "--compare-right",
                    str(v_long),
                    "--left-label",
                    "原片",
                    "--right-label",
                    "纯代码复刻",
                    "--out",
                    str(cli_out),
                    "--duration",
                    "1.0",
                    "--fps",
                    "30000/1001",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
