"""技能注册表（三源合并）与导入安全回归（2026-10-22）。"""
import io
import zipfile

import pytest

from app.core.skill_import import SkillImportError, create_skill, delete_skill, install_from_zip
from app.core.skills_registry import list_skills


def test_disk_skill_is_visible():
    """磁盘上的 SKILL.md 必须出现在列表里（旧实现只看 configs/skills.json）。"""
    rows = list_skills(force=True)
    ids = {r["id"] for r in rows}
    assert "wechat-notify" in ids
    rec = next(r for r in rows if r["id"] == "wechat-notify")
    assert rec["source"] == "disk"
    assert rec["installed"] is True


def test_config_builtin_still_present():
    """纯提示型内置技能（没有目录）不能被三源合并丢掉。"""
    ids = {r["id"] for r in list_skills(force=True)}
    assert {"sql_generation", "chart_generation"} <= ids


def test_create_and_delete_roundtrip():
    sid = "pytest-temp-skill"
    try:
        create_skill(sid, "临时技能", "单测用", "# 指令\n返回 ok")
        assert sid in {r["id"] for r in list_skills(force=True)}
    finally:
        delete_skill(sid)
    assert sid not in {r["id"] for r in list_skills(force=True)}


def test_zip_path_traversal_blocked():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../evil.txt", "x")
    with pytest.raises(SkillImportError):
        install_from_zip(buf.getvalue())


def test_zip_install_valid_skill():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("pytest-zip-skill/SKILL.md",
                    "---\nname: pytest-zip\ndescription: from zip\n---\n\n# hi")
    try:
        result = install_from_zip(buf.getvalue())
        assert "pytest-zip-skill" in result["installed"]
    finally:
        delete_skill("pytest-zip-skill")
