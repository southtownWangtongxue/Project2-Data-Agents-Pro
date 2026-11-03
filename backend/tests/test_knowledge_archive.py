"""CI 归档发布：zip 安全解压校验。"""
import io
import zipfile

import pytest

from app.api.v1.knowledge_api import _extract_wiki_archive


def _zip_bytes(entries: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


def test_extract_prefers_openwiki_dir(tmp_path):
    data = _zip_bytes({
        "openwiki/index.md": "# index",
        "openwiki/concepts/metrics.md": "# metrics",
        "openwiki/.claims/concepts/metrics.json": "{}",
    })
    root = _extract_wiki_archive(data, tmp_path / "work")
    assert root.name == "openwiki"
    assert (root / "concepts" / "metrics.md").exists()


def test_extract_accepts_flat_markdown(tmp_path):
    data = _zip_bytes({"metrics.md": "# metrics"})
    root = _extract_wiki_archive(data, tmp_path / "work")
    assert (root / "metrics.md").exists()


def test_extract_rejects_path_traversal(tmp_path):
    data = _zip_bytes({"../evil.md": "# evil"})
    with pytest.raises(ValueError):
        _extract_wiki_archive(data, tmp_path / "work")


def test_extract_rejects_archive_without_markdown(tmp_path):
    data = _zip_bytes({"openwiki/readme.txt": "no pages"})
    with pytest.raises(ValueError):
        _extract_wiki_archive(data, tmp_path / "work")


def test_extract_rejects_empty_archive(tmp_path):
    with pytest.raises(ValueError):
        _extract_wiki_archive(b"", tmp_path / "work")
