"""Embedding 配置：DashScope key 复用与默认模型。"""
from app.core.config import Settings


def test_embedding_defaults_use_dashscope_key():
    cfg = Settings(_env_file=None, DASHSCOPE_API_KEY="sk-test")
    assert cfg.EMBEDDING_MODEL == "qwen3.7-text-embedding-flash"
    assert cfg.EMBEDDING_BASE_URL == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert cfg.EMBEDDING_API_KEY == "sk-test"
    assert cfg.EMBEDDING_BATCH_SIZE == 10


def test_explicit_embedding_key_wins():
    cfg = Settings(
        _env_file=None,
        DASHSCOPE_API_KEY="sk-dashscope",
        EMBEDDING_API_KEY="sk-embedding",
    )
    assert cfg.EMBEDDING_API_KEY == "sk-embedding"
