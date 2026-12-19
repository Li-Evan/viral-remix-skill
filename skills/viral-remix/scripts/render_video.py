#!/usr/bin/env python3
"""Deterministically render a window.renderAt(t) HTML motion scene to H.264 MP4 or build a side-by-side compare MP4."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import tempfile
import time
from fractions import Fraction
from pathlib import Path
from typing import Any


def _require_binary(name: str) -> str:
    resolved = shutil.which(name)
    if not resolved:
        raise RuntimeError(f"Required binary '{name}' not found in PATH. Install FFmpeg first (e.g. `brew install ffmpeg`).")
    return resolved


def _parse_fps(raw: str | int | float) -> tuple[Fraction, str]:
    text = str(raw).strip()
    try:
        frac = Fraction(text)
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"Invalid --fps value: {raw!r}") from exc
    if frac <= 0 or frac > 120:
        raise ValueError(f"--fps must be > 0 and <= 120, got {raw!r}")
    fps_str = f"{frac.numerator}/{frac.denominator}" if frac.denominator != 1 else str(frac.numerator)
    return frac, fps_str


def _validate_dimensions(width: int, height: int) -> None:
    if width < 16 or height < 16 or width % 2 != 0 or height % 2 != 0:
        raise ValueError(f"Width and height must be even integers >= 16 (required for yuv420p), got {width}x{height}")


def _validate_duration(duration: float) -> float:
    if not math.isfinite(duration) or duration <= 0 or duration > 600:
        raise ValueError(f"--duration must be a finite number in (0, 600], got {duration!r}")
    return float(duration)


def _probe_video_stats(video: Path, timeout: float = 30.0) -> dict[str, Any]:
    _require_binary("ffprobe")
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type,width,height,nb_frames,duration,avg_frame_rate",
        "-of",
        "json",
        str(video),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=timeout)
    data = json.loads(res.stdout)
    streams = data.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    dur_raw = (v_stream or {}).get("duration") or data.get("format", {}).get("duration")
    dur = float(dur_raw) if dur_raw not in (None, "N/A", "") else 0.0
    nb_frames_raw = (v_stream or {}).get("nb_frames")
    nb_frames = int(nb_frames_raw) if nb_frames_raw not in (None, "N/A", "") else None
    return {
        "duration": dur,
        "nb_frames": nb_frames,
        "has_audio": has_audio,
        "width": int((v_stream or {}).get("width") or 0),
        "height": int((v_stream or {}).get("height") or 0),
    }


def _launch_browser(p):
    try:
        return p.chromium.launch()
    except Exception:
        for channel in ("chrome", "msedge"):
            try:
                return p.chromium.launch(channel=channel)
            except Exception:
                continue
        raise


def render_scene(
    html_path: Path,
    out_mp4: Path,
    duration: float,
    fps: str | int | float = 30,
    width: int = 1920,
    height: int = 1080,
    audio_path: Path | None = None,
    timeout: float = 300.0,
) -> float:
    _require_binary("ffmpeg")
    _require_binary("ffprobe")
    dur = _validate_duration(duration)
    fps_frac, fps_str = _parse_fps(fps)
    _validate_dimensions(width, height)
    if not html_path.exists():
        raise FileNotFoundError(f"HTML scene file not found: {html_path}")
    if audio_path is not None and not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Missing dependency 'playwright'. Install with: pip install playwright && playwright install chromium"
        ) from exc

    t0 = time.perf_counter()
    fps_float = float(fps_frac)
    total_frames = max(1, int(round(dur * fps_float)))
    exact_dur = total_frames / fps_float
    gop = max(2, int(round(fps_float * 2)))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "image2pipe",
        "-framerate",
        fps_str,
        "-vcodec",
        "png",
        "-i",
        "pipe:0",
    ]
    if audio_path is not None:
        cmd += [
            "-i",
            str(audio_path),
            "-filter_complex",
            f"[1:a]apad,atrim=0:{exact_dur:.6f},asetpts=PTS-STARTPTS[aout]",
            "-map",
            "0:v:0",
            "-map",
            "[aout]",
        ]
    else:
        cmd += ["-map", "0:v:0"]

    cmd += [
        "-c:v",
        "libx264",
        "-crf",
        "16",
        "-preset",
        "fast",
        "-pix_fmt",
        "yuv420p",
        "-vf",
        "scale=out_color_matrix=bt709",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-g",
        str(gop),
    ]
    if audio_path is not None:
        cmd += ["-c:a", "aac", "-b:a", "192k"]
    cmd += ["-map_metadata", "-1", "-t", f"{exact_dur:.6f}", "-movflags", "+faststart", str(out_mp4)]

    with tempfile.TemporaryFile(mode="w+b") as stderr_file:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=stderr_file)
        assert proc.stdin is not None
        pipe_err: BaseException | None = None
        try:
            with sync_playwright() as p:
                browser = _launch_browser(p)
                try:
                    page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                    page.set_default_timeout(min(max(1000, int(timeout * 1000)), 30000))
                    page.route(
                        "**/*",
                        lambda route: route.continue_()
                        if route.request.url.startswith(("file://", "data:", "blob:"))
                        else route.abort(),
                    )
                    page.goto(html_path.resolve().as_uri(), wait_until="load")
                    page.evaluate("() => document.fonts.ready")
                    deadline = time.monotonic() + timeout
                    for idx in range(total_frames):
                        remaining_s = deadline - time.monotonic()
                        if remaining_s <= 0:
                            raise TimeoutError(f"Scene rendering exceeded timeout ({timeout}s)")
                        frame_ms = max(250, min(30000, int(remaining_s * 1000)))
                        t_sec = idx / fps_float
                        page.evaluate(
                            """([t, ms]) => Promise.race([
                                Promise.resolve().then(() => window.renderAt(t)),
                                new Promise((_, reject) => setTimeout(() => reject(new Error('renderAt_timeout')), ms))
                            ])""",
                            [t_sec, frame_ms],
                        )
                        png_bytes = page.screenshot(type="png", timeout=frame_ms)
                        try:
                            proc.stdin.write(png_bytes)
                        except BrokenPipeError as bp:
                            pipe_err = bp
                            break
                finally:
                    browser.close()
        except BaseException:
            try:
                proc.stdin.close()
            except Exception:
                pass
            proc.kill()
            proc.wait()
            raise
        else:
            try:
                proc.stdin.close()
            except Exception:
                pass
            remaining = max(5.0, timeout - (time.perf_counter() - t0))
            try:
                ret = proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise TimeoutError(f"FFmpeg finalization exceeded timeout ({timeout}s)")

        stderr_file.seek(0)
        stderr_text = stderr_file.read().decode("utf-8", errors="replace").strip()
        if ret != 0 or pipe_err is not None:
            raise RuntimeError(f"FFmpeg exited with code {ret}: {stderr_text or pipe_err}")

    stats = _probe_video_stats(out_mp4)
    if stats["width"] <= 0 or stats["height"] <= 0 or not stats["nb_frames"]:
        raise RuntimeError(f"Output video has no valid frames or video stream: {stats}")
    if abs(stats["nb_frames"] - total_frames) > 1:
        raise RuntimeError(f"Output frame count mismatch: expected {total_frames}, got {stats['nb_frames']}")

    elapsed = round(time.perf_counter() - t0, 2)
    print(
        f"Rendered {out_mp4.name}: {width}x{height} @ {fps_str}fps "
        f"({stats['nb_frames'] or total_frames} frames, {stats['duration']:.2f}s) in {elapsed}s"
    )
    return elapsed


def _build_header_strip(left_label: str, right_label: str, out_png: Path) -> None:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError("Rendering --left-label/--right-label requires Pillow (`pip install pillow`).") from exc

    img = Image.new("RGB", (1920, 64), (242, 244, 248))
    draw = ImageDraw.Draw(img)
    draw.line([(960, 12), (960, 52)], fill=(212, 218, 226), width=2)
    draw.line([(0, 63), (1920, 63)], fill=(218, 222, 228), width=1)

    font = None
    for candidate in (
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "C:/Windows/Fonts/msyh.ttc",
    ):
        if Path(candidate).exists():
            try:
                font = ImageFont.truetype(candidate, 26)
                break
            except Exception:
                continue
    if font is None:
        font = ImageFont.load_default()

    for label, center_x in ((left_label, 480), (right_label, 1440)):
        bbox = draw.textbbox((0, 0), label, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        draw.text((center_x - tw / 2, (64 - th) / 2 - bbox[1]), label, fill=(28, 35, 45), font=font)

    img.save(out_png, format="PNG")


def render_side_by_side(
    left_mp4: Path,
    right_mp4: Path,
    out_mp4: Path,
    duration: float | None = None,
    fps: str | int | float = 30,
    left_label: str | None = None,
    right_label: str | None = None,
    timeout: float = 300.0,
) -> float:
    _require_binary("ffmpeg")
    _require_binary("ffprobe")
    fps_frac, fps_str = _parse_fps(fps)
    fps_float = float(fps_frac)

    if not left_mp4.exists():
        raise FileNotFoundError(f"Left video not found: {left_mp4}")
    if not right_mp4.exists():
        raise FileNotFoundError(f"Right video not found: {right_mp4}")

    t0 = time.perf_counter()
    left_stats = _probe_video_stats(left_mp4)
    right_stats = _probe_video_stats(right_mp4)
    raw_target = _validate_duration(duration if duration is not None else max(left_stats["duration"], right_stats["duration"]))
    # Guarantee at least 1 output frame duration so ultra-short clips (e.g. 0.2s @ 2fps) always render >= 1 frame
    target_dur = max(raw_target, 1.0 / fps_float)

    pad_left = max(0.5, target_dur - left_stats["duration"] + (1.0 / fps_float) + 0.5)
    pad_right = max(0.5, target_dur - right_stats["duration"] + (1.0 / fps_float) + 0.5)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    use_labels = bool((left_label and left_label.strip()) or (right_label and right_label.strip()))

    with tempfile.TemporaryDirectory(prefix="viral_remix_cmp_") as tmp_dir:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(left_mp4), "-i", str(right_mp4)]
        panel_h = 540
        # Pad BEFORE fps conversion so ultra-short clips (e.g. 0.2s at 2fps) never get emptied before cloning
        l_filter = (
            f"[0:v]tpad=stop_mode=clone:stop_duration={pad_left:.3f},fps={fps_str},"
            f"trim=0:{target_dur:.6f},setpts=PTS-STARTPTS,"
            f"scale=960:{panel_h}:force_original_aspect_ratio=decrease:flags=lanczos:out_color_matrix=bt709,"
            f"pad=960:{panel_h}:(ow-iw)/2:(oh-ih)/2:color=0xFFFFFF,setsar=1[l]"
        )
        r_filter = (
            f"[1:v]tpad=stop_mode=clone:stop_duration={pad_right:.3f},fps={fps_str},"
            f"trim=0:{target_dur:.6f},setpts=PTS-STARTPTS,"
            f"scale=960:{panel_h}:force_original_aspect_ratio=decrease:flags=lanczos:out_color_matrix=bt709,"
            f"pad=960:{panel_h}:(ow-iw)/2:(oh-ih)/2:color=0xFFFFFF,setsar=1[r]"
        )

        filter_parts = [l_filter, r_filter]
        if use_labels:
            header_png = Path(tmp_dir) / "header.png"
            _build_header_strip(left_label or "Original", right_label or "Replicated", header_png)
            cmd += ["-loop", "1", "-t", f"{target_dur:.6f}", "-i", str(header_png)]
            filter_parts.append("[l][r]hstack=inputs=2,drawbox=x=959:y=0:w=2:h=540:color=0xDADCE0:t=fill[panels]")
            filter_parts.append(
                f"[2:v]fps={fps_str},trim=0:{target_dur:.6f},setpts=PTS-STARTPTS,format=yuv420p[hdr]"
            )
            filter_parts.append("[hdr][panels]vstack=inputs=2,pad=1920:1080:0:238:color=0xF7F8FA[out]")
        else:
            filter_parts.append(
                "[l][r]hstack=inputs=2,pad=1920:1080:0:270:color=0xF7F8FA,"
                "drawbox=x=959:y=270:w=2:h=540:color=0xDADCE0:t=fill[out]"
            )

        if right_stats["has_audio"]:
            filter_parts.append(f"[1:a]apad,atrim=0:{target_dur:.6f},asetpts=PTS-STARTPTS[aout]")

        cmd += ["-filter_complex", ";".join(filter_parts), "-map", "[out]"]
        if right_stats["has_audio"]:
            cmd += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"]

        cmd += [
            "-c:v",
            "libx264",
            "-crf",
            "16",
            "-preset",
            "fast",
            "-pix_fmt",
            "yuv420p",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-map_metadata",
            "-1",
            "-t",
            f"{target_dur:.6f}",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg compare exited with code {res.returncode}: {res.stderr.strip()}")

    out_stats = _probe_video_stats(out_mp4)
    expected_frames = max(1, int(round(target_dur * fps_float)))
    if out_stats["width"] <= 0 or out_stats["height"] <= 0 or not out_stats["nb_frames"]:
        raise RuntimeError(f"Compare output has no valid video stream or frames: {out_stats}")
    if abs(out_stats["nb_frames"] - expected_frames) > 2:
        raise RuntimeError(
            f"Compare output frame count mismatch: expected ~{expected_frames}, got {out_stats['nb_frames']}"
        )

    elapsed = round(time.perf_counter() - t0, 2)
    print(
        f"Built side-by-side compare {out_mp4.name} "
        f"({out_stats['duration']:.2f}s, {out_stats['nb_frames']} frames @ {fps_str}fps) in {elapsed}s"
    )
    return elapsed


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic HTML motion renderer & side-by-side builder.")
    parser.add_argument("--html", help="HTML file exposing window.renderAt(t)")
    parser.add_argument("--compare-left", help="Left MP4 for side-by-side compare mode")
    parser.add_argument("--compare-right", help="Right MP4 for side-by-side compare mode")
    parser.add_argument("--left-label", default=None, help="Optional header label for left compare video")
    parser.add_argument("--right-label", default=None, help="Optional header label for right compare video")
    parser.add_argument("--out", required=True, help="Output MP4 path")
    parser.add_argument("--duration", type=float, default=None, help="Duration in seconds (required for --html)")
    parser.add_argument("--fps", default="30", help="Frame rate integer, float, or rational (e.g. 30 or 30000/1001)")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--audio", default=None, help="Optional WAV/AAC audio file")
    parser.add_argument("--timeout", type=float, default=300.0, help="FFmpeg/render timeout in seconds")
    args = parser.parse_args()

    if args.compare_left and args.compare_right:
        render_side_by_side(
            Path(args.compare_left),
            Path(args.compare_right),
            Path(args.out),
            duration=args.duration,
            fps=args.fps,
            left_label=args.left_label,
            right_label=args.right_label,
            timeout=args.timeout,
        )
        return 0

    if not args.html:
        raise SystemExit("Provide either --html or both --compare-left and --compare-right")
    if args.duration is None:
        raise SystemExit("--duration is required when rendering --html")

    render_scene(
        html_path=Path(args.html),
        out_mp4=Path(args.out),
        duration=args.duration,
        fps=args.fps,
        width=args.width,
        height=args.height,
        audio_path=Path(args.audio) if args.audio else None,
        timeout=args.timeout,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
