#!/usr/bin/env python3
"""Validate an OpenWiki output directory before publish.

Stdlib only so it can run in a minimal CI image.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# OpenWiki 自动生成的保留页（index/log/instructions），不进 grounded manifest，也无强制 type 字段
RESERVED_FILES = {"index.md", "log.md", "instructions.md"}

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]+PRIVATE KEY-----"),
    re.compile(r"(?i)\b(DASHSCOPE|OPENAI|OPENROUTER|ANTHROPIC)_API_KEY\s*="),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"(?i)\b(password|passwd|secret)\s*[:=]\s*\S+"),
]


def _frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    data: dict[str, str] = {}
    for line in text[3:end].splitlines():
        if ":" in line and not line.startswith((" ", "\t")):
            key, value = line.split(":", 1)
            data[key.strip()] = value.strip().strip('"')
    return data


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="knowledge/data-platform/openwiki")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    errors: list[str] = []

    if not root.is_dir():
        print(f"[openwiki] missing root: {root}", file=sys.stderr)
        return 1

    pages = sorted(p for p in root.rglob("*.md") if ".claims" not in p.parts)
    if not pages:
        errors.append("no Markdown pages")
    for page in pages:
        text = page.read_text(encoding="utf-8")
        meta = _frontmatter(text)
        if page.name.lower() not in RESERVED_FILES and not meta.get("type"):
            errors.append(f"{page.relative_to(root)}: missing frontmatter type")
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(f"{page.relative_to(root)}: suspected secret")

    claims_files = sorted((root / ".claims").rglob("*.json")) if (root / ".claims").is_dir() else []
    claims_count = 0
    for path in claims_files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{path.relative_to(root)}: invalid JSON: {exc}")
            continue
        claims = data.get("claims") or []
        if not claims:
            errors.append(f"{path.relative_to(root)}: no claims")
        for claim in claims:
            claims_count += 1
            if not claim.get("id") or not claim.get("statement"):
                errors.append(f"{path.relative_to(root)}: claim missing id/statement")
            for evidence in claim.get("evidence") or []:
                if not str(evidence.get("resource", "")).startswith("repo://"):
                    errors.append(f"{path.relative_to(root)}: evidence must use repo://")

    manifest = root / ".page-manifest.json"
    if manifest.exists():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            raw_pages = data.get("pages") or []
            items = list(raw_pages.keys()) if isinstance(raw_pages, dict) else raw_pages
            listed = set()
            for item in items:
                p = str(item.get("path") if isinstance(item, dict) else item).replace("\\", "/").lstrip("/")
                listed.add(p[len("openwiki/"):] if p.startswith("openwiki/") else p)
            actual = {str(p.relative_to(root)).replace("\\", "/") for p in pages if p.name.lower() not in RESERVED_FILES}
            for missing in sorted(actual - listed):
                errors.append(f"manifest missing page: {missing}")
        except json.JSONDecodeError as exc:
            errors.append(f"invalid manifest: {exc}")

    if errors:
        print("[openwiki] validation failed:", file=sys.stderr)
        for error in errors:
            print(f" - {error}", file=sys.stderr)
        return 1

    print(f"[openwiki] ok: {len(pages)} pages, {claims_count} claims, {len(claims_files)} claim files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
