"""附件存储（本地磁盘 + JSON 边车元数据）。

用于输入框的「附件上传 / 长文本自动转附件」：
- 文件落 `backend/uploads/{file_id}{ext}`，元数据落 `{file_id}.json`
- 文本类文件抽取前 N 字符作为预览（供请求装配时注入上下文）
- 二进制/表格类只记录类型与大小，交由运行时工具读取（避免把整表塞进提示词）

注意：这是**单机实现**，多副本部署时应换成对象存储（接口保持不变即可）。
"""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

UPLOAD_DIR = Path(__file__).resolve().parent.parent.parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# 可安全按文本读取的扩展名（预览用）
TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml",
    ".log", ".sql", ".py", ".js", ".ts", ".html", ".xml",
}
# 允许上传的扩展名（含二进制表格/文档，交由后续解析）
ALLOWED_EXTS = TEXT_EXTS | {
    ".xlsx", ".xls", ".pdf", ".doc", ".docx", ".png", ".jpg", ".jpeg", ".webp",
}
MAX_BYTES = 20 * 1024 * 1024
PREVIEW_CHARS = 1500

_SAFE_ID = re.compile(r"^[a-f0-9]{32}$")


def _safe(file_id: str) -> bool:
    return bool(_SAFE_ID.match(file_id or ""))


def _meta_path(file_id: str) -> Path:
    return UPLOAD_DIR / f"{file_id}.json"


def save_upload(filename: str, data: bytes, *, kind: str = "file") -> dict[str, Any]:
    """保存上传内容，返回元数据（file_id / name / size / ext / preview）。"""
    if len(data) > MAX_BYTES:
        raise ValueError(f"文件超过 {MAX_BYTES // 1024 // 1024}MB 上限")
    ext = Path(filename or "").suffix.lower()
    if ext and ext not in ALLOWED_EXTS:
        raise ValueError(f"不支持的文件类型: {ext}")

    file_id = uuid.uuid4().hex
    path = UPLOAD_DIR / f"{file_id}{ext}"
    path.write_bytes(data)

    preview = ""
    if ext in TEXT_EXTS:
        try:
            preview = data.decode("utf-8", errors="replace")[:PREVIEW_CHARS]
        except Exception:  # noqa: BLE001
            preview = ""

    meta = {
        "file_id": file_id,
        "name": filename or f"attachment{ext}",
        "size": len(data),
        "ext": ext,
        "kind": kind,  # file | longtext
        "preview": preview,
        "path": str(path),
    }
    _meta_path(file_id).write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return {k: v for k, v in meta.items() if k != "path"}


def load_meta(file_id: str) -> dict[str, Any] | None:
    if not _safe(file_id):
        return None
    p = _meta_path(file_id)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def delete_file(file_id: str) -> bool:
    meta = load_meta(file_id)
    if not meta:
        return False
    for p in (Path(meta["path"]), _meta_path(file_id)):
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass
    return True


def render_attachment_context(file_ids: list[str]) -> str:
    """把附件渲染成注入用的上下文块（预览 + 用法提示）。"""
    blocks: list[str] = []
    for fid in file_ids or []:
        meta = load_meta(fid)
        if not meta:
            continue
        header = f"- {meta['name']}（{meta['size']} bytes, 类型 {meta['ext'] or '未知'}）"
        if meta.get("preview"):
            blocks.append(f"{header}\n  预览（前 {PREVIEW_CHARS} 字符）：\n```\n{meta['preview']}\n```")
        else:
            blocks.append(f"{header}\n  （非文本文件：请用相应工具读取，不要臆测内容）")
    if not blocks:
        return ""
    return "[用户附加的文件]\n" + "\n".join(blocks)
