"""本地一键发布 OpenWiki 产物：打包 openwiki/ 并调用 publish-wiki/archive。

用法（无需公网 KNOWLEDGE_API_URL，后端在本机运行即可）：
    backend/.venv/Scripts/python.exe scripts/publish_openwiki.py
    backend/.venv/Scripts/python.exe scripts/publish_openwiki.py --slug data-platform --url http://127.0.0.1:8001

token 优先级：环境变量 KNOWLEDGE_PUBLISH_TOKEN > 项目根 .env 同名项。
"""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
import zipfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]


def load_token() -> str:
    if os.environ.get("KNOWLEDGE_PUBLISH_TOKEN"):
        return os.environ["KNOWLEDGE_PUBLISH_TOKEN"].strip()
    env_file = ROOT / ".env"
    if not env_file.is_file():
        return ""
    raw = env_file.read_bytes()
    for enc in ("utf-8-sig", "utf-16"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        return ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("KNOWLEDGE_PUBLISH_TOKEN="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def build_zip(wiki_dir: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(wiki_dir.rglob("*")):
            if f.is_file():
                zf.write(f, Path("openwiki") / f.relative_to(wiki_dir))
    return buf.getvalue()


def build_multipart(fields: dict[str, str], filename: str, payload: bytes) -> tuple[bytes, str]:
    boundary = f"----openwiki{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode()
        )
    chunks.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"archive\"; filename=\"{filename}\"\r\n"
        f"Content-Type: application/zip\r\n\r\n".encode()
    )
    chunks.append(payload)
    chunks.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def main() -> int:
    parser = argparse.ArgumentParser(description="本地一键发布 OpenWiki 到后端")
    parser.add_argument("--slug", default="data-platform", help="知识空间 slug")
    parser.add_argument("--url", default=os.environ.get("KNOWLEDGE_API_URL", "http://127.0.0.1:8001"))
    parser.add_argument("--version", default="", help="版本号，默认 UTC 时间 + git 短哈希")
    args = parser.parse_args()

    wiki_dir = ROOT / "knowledge" / args.slug / "openwiki"
    if not (wiki_dir / "index.md").is_file():
        print(f"找不到产物入口: {wiki_dir / 'index.md'}", file=sys.stderr)
        return 1

    subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_openwiki.py"), "--root", str(wiki_dir)], check=True)

    token = load_token()
    if not token:
        print("未找到 KNOWLEDGE_PUBLISH_TOKEN（请设置环境变量或写入 .env）", file=sys.stderr)
        return 1

    commit_sha = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()
    version = args.version or f"{datetime.now(timezone.utc):%Y%m%d%H%M}-{commit_sha or 'local'}"

    body, content_type = build_multipart(
        {"version": version, "commit_sha": commit_sha}, f"openwiki-{args.slug}.zip", build_zip(wiki_dir)
    )
    url = f"{args.url.rstrip('/')}/api/v1/knowledge/spaces/by-slug/{args.slug}/publish-wiki/archive"
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"X-Publish-Token": token, "Content-Type": content_type},
    )
    print(f"正在发布 {wiki_dir} -> {url} (version={version})")
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            print(resp.read().decode("utf-8"))
            return 0
    except urllib.error.HTTPError as exc:
        print(f"发布失败 HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
