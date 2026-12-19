#!/usr/bin/env python3
"""Inspect a reference video with ffprobe, extract timestamped frames safely, and detect local audio energy peaks."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import statistics
import struct
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Any


def _require_binary(name: str) -> str:
    resolved = shutil.which(name)
    if not resolved:
        raise RuntimeError(f"Required binary '{name}' not found in PATH. Install FFmpeg first (e.g. `brew install ffmpeg`).")
    return resolved


def probe_metadata(video: Path, timeout: float = 60.0) -> dict[str, Any]:
    _require_binary("ffprobe")
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,duration,nb_frames,pix_fmt",
        "-of",
        "json",
        str(video),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=timeout)
    return json.loads(res.stdout)


def extract_audio_energy(
    video: Path,
    wav_path: Path,
    has_audio_stream: bool,
    bin_seconds: float = 0.05,
    min_peak_spacing_s: float = 0.15,
    timeout: float = 60.0,
) -> dict[str, Any]:
    if not has_audio_stream:
        return {"has_audio": False, "audio_status": "no_audio_stream", "active_peaks": [], "bins": []}

    _require_binary("ffmpeg")
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(video),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0 or not wav_path.exists():
        return {
            "has_audio": False,
            "audio_status": "decode_error",
            "error_code": f"ffmpeg_exit_{proc.returncode}",
            "active_peaks": [],
            "bins": [],
        }

    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        n_frames = w.getnframes()
        raw = w.readframes(n_frames)
        samples = struct.unpack(f"<{n_frames}h", raw)

    step = max(1, int(round(sr * bin_seconds)))
    bins: list[dict[str, float]] = []
    for i in range(0, len(samples), step):
        chunk = samples[i : i + step]
        if not chunk:
            continue
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk))
        db = 20.0 * math.log10(max(rms, 1.0) / 32768.0)
        bins.append({"t": round(i / sr, 3), "db": round(db, 1)})

    if not bins:
        return {"has_audio": True, "audio_status": "ok", "duration_s": 0.0, "active_peaks": [], "bins": []}

    dbs = [b["db"] for b in bins]
    noise_floor = statistics.median(dbs)
    threshold_db = max(-45.0, noise_floor + 6.0)

    # Detect local maxima separated by at least min_peak_spacing_s
    peaks: list[dict[str, float]] = []
    last_peak_t = -1e9
    for idx, b in enumerate(bins):
        val = b["db"]
        if val < threshold_db:
            continue
        left_val = bins[idx - 1]["db"] if idx > 0 else -120.0
        right_val = bins[idx + 1]["db"] if idx + 1 < len(bins) else -120.0
        if val >= left_val and val >= right_val and (val > left_val or val > right_val or len(bins) == 1):
            if (b["t"] - last_peak_t) >= min_peak_spacing_s:
                peaks.append(b)
                last_peak_t = b["t"]
            elif peaks and val > peaks[-1]["db"]:
                peaks[-1] = b
                last_peak_t = b["t"]

    return {
        "has_audio": True,
        "audio_status": "ok",
        "duration_s": round(n_frames / sr, 3),
        "bin_seconds": bin_seconds,
        "noise_floor_db": round(noise_floor, 1),
        "peak_threshold_db": round(threshold_db, 1),
        "peak_db": max(dbs, default=-96.0),
        "active_peaks": peaks,
        "bins": bins,
    }


def _fresh_frames_dir(out_dir: Path) -> Path:
    base = out_dir / "frames"
    if not base.exists() or not any(base.iterdir()):
        base.mkdir(parents=True, exist_ok=True)
        return base
    stamp = time.strftime("%Y%m%d_%H%M%S")
    idx = 0
    while True:
        suffix = f"_{idx}" if idx else ""
        candidate = out_dir / f"frames_{stamp}{suffix}"
        if not candidate.exists():
            candidate.mkdir(parents=True, exist_ok=False)
            return candidate
        idx += 1


def probe_video_file(
    video: Path,
    out_dir: Path,
    fps: float = 2.0,
    scale_width: int = 960,
    timeout: float = 60.0,
) -> dict[str, Any]:
    _require_binary("ffmpeg")
    _require_binary("ffprobe")
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError(f"--fps must be a positive finite number, got {fps}")
    if scale_width < 16 or scale_width % 2 != 0:
        raise ValueError(f"--scale-width must be an even integer >= 16, got {scale_width}")
    if not video.exists():
        raise FileNotFoundError(f"Video not found: {video}")

    out_dir.mkdir(parents=True, exist_ok=True)
    meta = probe_metadata(video, timeout=timeout)
    streams = meta.get("streams", [])
    v_streams = [s for s in streams if s.get("codec_type") == "video" and int(s.get("width") or 0) > 0 and int(s.get("height") or 0) > 0]
    if not v_streams:
        raise RuntimeError(f"Input file has no valid video stream: {video.name}")
    has_audio_stream = any(s.get("codec_type") == "audio" for s in streams)

    frames_dir = _fresh_frames_dir(out_dir)
    with tempfile.TemporaryDirectory(prefix="viral_remix_probe_", dir=out_dir) as stage_tmp:
        stage_path = Path(stage_tmp)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(video),
                "-vf",
                f"fps={fps},scale={scale_width}:-2",
                str(stage_path / "frame_%03d.png"),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        extracted = sorted(stage_path.glob("frame_*.png"))
        # Short clips (< 1/fps) can produce 0 frames under fps filter; guarantee at least the first frame
        if not extracted:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(video),
                    "-frames:v",
                    "1",
                    "-vf",
                    f"scale={scale_width}:-2",
                    str(stage_path / "frame_001.png"),
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            extracted = sorted(stage_path.glob("frame_*.png"))

        if not extracted:
            raise RuntimeError(f"FFmpeg extracted 0 frames from {video.name}")

        saved_names: list[str] = []
        for src in extracted:
            dest = frames_dir / src.name
            shutil.move(str(src), str(dest))
            saved_names.append(dest.name)

    audio_info = extract_audio_energy(
        video,
        out_dir / "audio_16k.wav",
        has_audio_stream=has_audio_stream,
        timeout=timeout,
    )

    report = {
        "video_name": video.name,
        "frames_subdir": frames_dir.name,
        "metadata": meta,
        "extracted_fps": fps,
        "frame_count": len(saved_names),
        "frames": saved_names,
        "audio": audio_info,
    }
    (out_dir / "probe_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "audio_energy.json").write_text(json.dumps(audio_info, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract video metadata, frames, and local audio energy peaks.")
    parser.add_argument("--video", required=True, help="Input MP4 video path")
    parser.add_argument("--out-dir", required=True, help="Directory for extracted frames and JSON reports")
    parser.add_argument("--fps", type=float, default=2.0, help="Frame extraction rate (default: 2.0)")
    parser.add_argument("--scale-width", type=int, default=960, help="Even frame width (default: 960)")
    parser.add_argument("--timeout", type=float, default=60.0, help="Per-command FFmpeg timeout in seconds")
    args = parser.parse_args()

    video = Path(args.video).resolve()
    out_dir = Path(args.out_dir).resolve()
    report = probe_video_file(video, out_dir, fps=args.fps, scale_width=args.scale_width, timeout=args.timeout)

    v = next((s for s in report["metadata"].get("streams", []) if s.get("codec_type") == "video"), {})
    print(
        f"Probed {report['video_name']}: {v.get('width')}x{v.get('height')} @ {v.get('avg_frame_rate')} | "
        f"duration={report['metadata'].get('format', {}).get('duration')}s | frames={report['frame_count']} ({report['frames_subdir']}) | "
        f"audio={report['audio'].get('audio_status')} (peaks={len(report['audio'].get('active_peaks', []))})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
