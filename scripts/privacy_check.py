#!/usr/bin/env python3
"""Scan the working tree and Git commit metadata for host paths, personal emails, or bytecode artifacts."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {".git", ".pytest_cache", "dist", "build"}
BINARY_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".wav", ".ico", ".pdf", ".zip"}

# Test-only synthetic fixture tokens allowed inside tests/test_viral_remix.py
SYNTHETIC_TEST_TOKENS = (
    "/" + "Users/private/secret_dir",
    "/" + "Users/private/secret/ref.mp4",
    "/" + "Users/private",
    "C:\\Users\\Alice\\Desktop\\demo.mp4",
    "C:\\Users\\Alice\\#private\\demo.mp4",
    "\\\\fileserver\\share\\team\\demo.mp4",
)
ALLOWED_EMAIL_DOMAINS = {"users.noreply.github.com", "example.com", "example.org"}

EMAIL_RE = re.compile(r"(?<!/)\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
BADGE_URL_RE = re.compile(r"https?://img\.shields\.io/\S+", re.IGNORECASE)
CHECKS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("host_macos_path", re.compile(r"/Users/[A-Za-z0-9._-]+/")),
    ("host_linux_path", re.compile(r"/home/[A-Za-z0-9._-]+/")),
    ("host_windows_path", re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+\\")),
    ("host_unc_path", re.compile(r"\\\\[A-Za-z0-9._-]+\\[A-Za-z0-9._-]+\\")),
    ("cn_mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
)


def _check_text_line(rel_str: str, lineno: int, line: str) -> list[str]:
    hits: list[str] = []
    scrubbed = line
    if rel_str == "tests/test_viral_remix.py":
        for tok in SYNTHETIC_TEST_TOKENS:
            scrubbed = scrubbed.replace(tok, "")
    for label, pat in CHECKS:
        m = pat.search(scrubbed)
        if m:
            hits.append(f"{rel_str}:{lineno}: {label} -> {m.group(0)!r}")
    for m in EMAIL_RE.finditer(BADGE_URL_RE.sub("", scrubbed)):
        domain = m.group(1).lower()
        if domain not in ALLOWED_EMAIL_DOMAINS:
            hits.append(f"{rel_str}:{lineno}: personal_or_non_noreply_email -> {m.group(0)!r}")
    return hits


def scan_repo(root: Path = ROOT) -> list[str]:
    issues: list[str] = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.name == "__pycache__" or path.suffix in (".pyc", ".pyo"):
            issues.append(f"bytecode_artifact: {rel}")
            continue
        if not path.is_file() or path.suffix.lower() in BINARY_EXTS:
            continue
        rel_str = rel.as_posix()
        if rel_str == "scripts/privacy_check.py":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            issues.extend(_check_text_line(rel_str, lineno, line))

    if (root / ".git").exists():
        proc = subprocess.run(
            ["git", "-C", str(root), "log", "--all", "--format=%h %ae %ce"],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                parts = line.split()
                if len(parts) < 3:
                    continue
                commit_hash, author_email, committer_email = parts[0], parts[1], parts[2]
                for role, email in (("author_email", author_email), ("committer_email", committer_email)):
                    m = EMAIL_RE.fullmatch(email)
                    if not m or m.group(1).lower() not in ALLOWED_EMAIL_DOMAINS:
                        issues.append(f"git:{commit_hash}: disallowed_{role} -> {email!r}")
    return issues


def main() -> int:
    issues = scan_repo(ROOT)
    if issues:
        print(f"Privacy check FAILED ({len(issues)} issue(s)):")
        for item in issues:
            print(f"  - {item}")
        return 1
    print("Privacy check PASSED: 0 host paths, 0 personal emails, 0 bytecode artifacts, clean Git history.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
