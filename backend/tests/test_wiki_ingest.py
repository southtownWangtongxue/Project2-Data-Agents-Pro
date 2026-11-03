from pathlib import Path

from app.rag.wiki_ingest import build_wiki_chunks, split_frontmatter, wiki_source_hash

ROOT = Path(__file__).parent / "fixtures" / "knowledge_wiki"


def test_frontmatter_and_crlf():
    meta, body = split_frontmatter("---\r\ntitle: 测试\r\n---\r\n正文")
    assert meta["title"] == "测试"
    assert body == "正文"


def test_build_chunks_keeps_section_and_claims():
    chunks, pages = build_wiki_chunks(ROOT, space_id="space-demo", version="v1")
    assert len(pages) == 1
    page = pages[0]
    assert page.path == "concepts/metrics.md"
    assert page.title == "活跃客户"
    assert page.metadata["claims"] == ["claim_active_customer"]
    assert len(chunks) >= 2
    assert any("活跃客户" in c["content"] for c in chunks)
    assert all(c["space_id"] == "space-demo" for c in chunks)
    assert all(c["version"] == "v1" for c in chunks)
    assert all(c["status"] == "published" for c in chunks)


def test_source_hash_stable():
    assert wiki_source_hash(ROOT) == wiki_source_hash(ROOT)
