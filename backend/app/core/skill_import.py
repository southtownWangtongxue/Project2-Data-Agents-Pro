"""Skill 新建 / 导入 / 删除（2026-10-22）

四种来源（用户明确要求）：
1. 在线新建：表单 → 生成 `app/skills/skills/<id>/SKILL.md`
2. 上传 zip：解压 → 找到所有含 SKILL.md 的目录 → 复制进技能目录
3. Git 仓库：支持 GitHub 仓库 / tree 子目录地址，浅克隆后复制
4. 社区 Registry：由 `skill_sources` 提供索引，下载 zip 后走 (2) 的流程

安全边界（全部在这里收口）：
- 技能 id 仅 `[a-z0-9-]`，禁止 `.. / 绝对路径`
- zip 解压拒绝路径穿越、绝对路径、符号链接；限制总大小/文件数
- Git 只接受 http(s)，浅克隆 + 超时，临时目录用完即删
"""
from __future__ import annotations

import re
import shutil
import stat
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

from app.utils.log_utils import log

SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills" / "skills"

_SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
MAX_ZIP_BYTES = 10 * 1024 * 1024
MAX_ZIP_FILES = 500
MAX_UNPACKED_BYTES = 40 * 1024 * 1024
GIT_TIMEOUT = 60


class SkillImportError(ValueError):
    """导入失败（消息可直接展示给用户）。"""


def validate_skill_id(skill_id: str) -> str:
    sid = (skill_id or "").strip().lower()
    if not _SKILL_ID_RE.match(sid):
        raise SkillImportError("技能 id 只能是小写字母/数字/连字符，长度 2-64")
    return sid


def _safe_target(skill_id: str) -> Path:
    sid = validate_skill_id(skill_id)
    target = (SKILLS_DIR / sid).resolve()
    root = SKILLS_DIR.resolve()
    if root not in target.parents and target != root:
        raise SkillImportError("非法技能路径")
    return target


def _frontmatter(name: str, description: str, version: str, extra: str = "") -> str:
    lines = ["---", f"name: {name}", f"description: {description}"]
    if version:
        lines.append(f"version: {version}")
    if extra:
        lines.append(extra)
    lines.append("---")
    return "\n".join(lines)


def create_skill(
    skill_id: str,
    name: str,
    description: str,
    body: str,
    version: str = "0.1.0",
    overwrite: bool = False,
) -> dict[str, Any]:
    """在线新建：写 `<id>/SKILL.md`（已存在时默认拒绝，避免覆盖手工资产）。"""
    target = _safe_target(skill_id)
    if target.exists() and not overwrite:
        raise SkillImportError(f"技能 {skill_id} 已存在（如需覆盖请显式确认）")
    target.mkdir(parents=True, exist_ok=True)
    md = _frontmatter(name or skill_id, description or "", version)
    content = f"{md}\n\n{(body or '').strip()}\n"
    (target / "SKILL.md").write_text(content, encoding="utf-8")
    log.info("[SkillImport] 新建技能 %s", skill_id)
    return {"id": validate_skill_id(skill_id), "path": str(target)}


def _zip_member_ok(info: zipfile.ZipInfo) -> None:
    name = info.filename.replace("\\", "/")
    if name.startswith("/") or ".." in Path(name).parts or re.match(r"^[a-zA-Z]:", name):
        raise SkillImportError(f"zip 含非法路径：{info.filename}")
    # 符号链接（unix external_attr 高位）
    mode = info.external_attr >> 16
    if mode and stat.S_ISLNK(mode):
        raise SkillImportError(f"zip 含符号链接：{info.filename}")


def _copy_skill_dirs(src_root: Path) -> list[str]:
    """把 src_root 下所有含 SKILL.md 的目录复制进技能目录，返回 id 列表。"""
    installed: list[str] = []
    candidates = [src_root] + [p for p in src_root.rglob("*") if p.is_dir()]
    seen: set[str] = set()
    for d in candidates:
        md = d / "SKILL.md"
        if not md.is_file():
            continue
        sid = d.name.lower()
        if sid in seen or not _SKILL_ID_RE.match(sid):
            continue
        seen.add(sid)
        target = _safe_target(sid)
        if target.exists():
            log.warning("[SkillImport] 已存在，跳过：%s", sid)
            continue
        shutil.copytree(d, target, symlinks=False)
        installed.append(sid)
    if not installed:
        raise SkillImportError("未找到包含 SKILL.md 的技能目录")
    return installed


def extract_zip_safely(data: bytes, dest: Path) -> None:
    """校验并解压 zip（技能与插件安装共用）。"""
    if not data:
        raise SkillImportError("文件为空")
    if len(data) > MAX_ZIP_BYTES:
        raise SkillImportError(f"zip 超过 {MAX_ZIP_BYTES // 1024 // 1024}MB 限制")
    with zipfile.ZipFile(__import__("io").BytesIO(data)) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_FILES:
            raise SkillImportError(f"zip 文件数超过 {MAX_ZIP_FILES}")
        total = 0
        for info in infos:
            _zip_member_ok(info)
            total += max(0, int(info.file_size))
        if total > MAX_UNPACKED_BYTES:
            raise SkillImportError("zip 解压后体积超过限制")
        zf.extractall(dest)


def install_from_zip(data: bytes) -> dict[str, Any]:
    """上传 zip 安装。"""
    tmp = Path(tempfile.mkdtemp(prefix="skillzip-"))
    try:
        extract_zip_safely(data, tmp)
        installed = _copy_skill_dirs(tmp)
        from app.core.skills_registry import invalidate

        invalidate()
        return {"installed": installed}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _parse_git_url(url: str) -> tuple[str, str | None]:
    """GitHub tree URL → (clone_url, subdir)。"""
    u = (url or "").strip().rstrip("/")
    if not u.startswith(("http://", "https://")):
        raise SkillImportError("Git 地址必须是 http(s)")
    m = re.match(r"^(https://[^/]+/[^/]+/[^/]+?)(?:\.git)?/tree/[^/]+/(.+)$", u)
    if m:
        return m.group(1) + ".git", m.group(2)
    if u.endswith(".git"):
        return u, None
    return u + ".git", None


def install_from_git(url: str, subdir: str | None = None) -> dict[str, Any]:
    """Git 浅克隆安装（支持 tree 子目录地址）。"""
    clone_url, parsed_sub = _parse_git_url(url)
    tmp = Path(tempfile.mkdtemp(prefix="skillgit-"))
    try:
        cmd = ["git", "clone", "--depth", "1", clone_url, str(tmp / "repo")]
        t0 = time.monotonic()
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=GIT_TIMEOUT, check=False)
        except FileNotFoundError as exc:
            raise SkillImportError("服务器未安装 git，无法从仓库导入") from exc
        except subprocess.TimeoutExpired as exc:
            raise SkillImportError(f"git clone 超时（{GIT_TIMEOUT}s）") from exc
        if proc.returncode != 0:
            raise SkillImportError(f"git clone 失败：{(proc.stderr or '')[:160]}")
        src = tmp / "repo"
        rel = subdir or parsed_sub
        if rel:
            src = (src / rel).resolve()
            if not str(src).startswith(str((tmp / "repo").resolve())):
                raise SkillImportError("子目录路径非法")
            if not src.is_dir():
                raise SkillImportError(f"仓库中不存在子目录：{rel}")
        installed = _copy_skill_dirs(src)
        from app.core.skills_registry import invalidate

        invalidate()
        log.info("[SkillImport] git 安装完成 %s (%.1fs) -> %s", clone_url, time.monotonic() - t0, installed)
        return {"installed": installed}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def delete_skill(skill_id: str) -> bool:
    """彻底删除磁盘技能；内置（无目录）技能拒绝删除。"""
    target = _safe_target(skill_id)
    if not target.exists():
        raise SkillImportError("该技能是内置能力，没有可删除的目录")
    shutil.rmtree(target)
    from app.core.skills_registry import invalidate

    invalidate()
    log.info("[SkillImport] 删除技能 %s", skill_id)
    return True
