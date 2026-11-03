import pytest

from app.core.config import settings
from app.knowledge.access import SpaceAccess
from app.knowledge.citations import build_citation, hit_to_dict
from app.knowledge.publish import resolve_space_root
from app.models.knowledge import KbSpace


def _space(type_="team"):
    return KbSpace(id="s1", name="测试空间", slug="test", type=type_, owner_user="alice")


def test_role_capabilities():
    assert SpaceAccess(_space(), "viewer").can_edit is False
    assert SpaceAccess(_space(), "editor").can_edit is True
    assert SpaceAccess(_space(), "publisher").can_publish is True
    assert SpaceAccess(_space(), "owner").can_manage_members is True


def test_citations():
    assert build_citation(source_type="wiki", page="metrics.md", section="活跃客户") == "wiki:metrics.md#活跃客户"
    assert build_citation(source_type="upload", filename="合同.pdf", chunk_index=3) == "doc:合同.pdf#chunk-3"


def test_hit_to_dict_keeps_source_metadata():
    hit = hit_to_dict(
        content="正文",
        score=0.8,
        metadata={"source_type": "wiki", "page": "metrics.md", "section": "口径", "space_id": "s1"},
        space_name="数据平台",
    )
    assert hit["citation"] == "wiki:metrics.md#口径"
    assert hit["space_name"] == "数据平台"
    assert hit["source_label"] == "口径"


def test_resolve_space_root_rejects_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "KNOWLEDGE_WIKI_ROOT", str(tmp_path))
    with pytest.raises(ValueError):
        resolve_space_root(KbSpace(id="x", name="x", slug="../outside", type="team"))
    root = resolve_space_root(KbSpace(id="x", name="x", slug="safe", type="team"))
    assert root == (tmp_path / "safe").resolve()
