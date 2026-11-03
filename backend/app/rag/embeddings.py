"""
文档切片与向量化
将知识库文档转换为向量存入 Milvus
"""
import re
import logging
from typing import Optional
from openai import AsyncOpenAI

from app.core.config import settings

logger = logging.getLogger(__name__)

# ── Milvus 相关导入（优雅降级：pymilvus 未安装时功能不可用但不阻塞主流程）──
try:
    from pymilvus import (  # type: ignore[import-untyped]
        connections as milvus_connections,
        Collection,
        FieldSchema,
        CollectionSchema,
        DataType,
        utility,
        MilvusException,
    )

    _MILVUS_AVAILABLE = True
except ImportError:
    _MILVUS_AVAILABLE = False
    logger.warning("pymilvus 未安装，向量存储功能不可用")


# ── 文本切分 ────────────────────────────────────────────────────────────


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
    """
    将长文本按句子边界切分成 chunk，每个 chunk 不超过 chunk_size 字符。

    切分策略：
    1. 先按段落（双换行 \\n\\n）切分，保留文档的自然段落结构
    2. 对超过 chunk_size 的段落，按句子边界（。！？.!? 换行等）进一步切分
    3. 相邻 chunk 之间保留 overlap 字符的重叠，确保上下文语义连贯
    4. 尽可能不在句子中间切断；单句超长时退化为按固定长度切分

    参数:
        text: 待切分的原始文本
        chunk_size: 每个 chunk 的最大字符数，默认 500
        overlap: 相邻 chunk 之间的重叠字符数，默认 50

    返回:
        切分后的文本片段列表。输入为空时返回空列表。
    """
    if not text or not text.strip():
        return []

    # 第 1 步：按段落切分
    paragraphs = text.split("\n\n")
    chunks: list[str] = []

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        # 短段落直接作为 chunk
        if len(para) <= chunk_size:
            chunks.append(para)
            continue

        # 第 2 步：段落过长，按句子边界切分
        # 匹配中文和英文句子的结束标记
        sentences = re.split(r"(?<=[。！？.!?\n])\s*", para)
        current_chunk = ""

        for sentence in sentences:
            sentence_clean = sentence.strip()
            if not sentence_clean:
                continue

            # 特殊情况：单个句子仍然超过 chunk_size，强制按字符切
            if len(sentence_clean) > chunk_size:
                # 先保存当前积累的 chunk
                if current_chunk.strip():
                    chunks.append(current_chunk.strip())
                    # 新 chunk 以 overlap 开头
                    overlap_text = (
                        current_chunk[-overlap:]
                        if len(current_chunk) > overlap
                        else current_chunk
                    )
                else:
                    overlap_text = ""

                # 按固定步长切分超长句子
                step = chunk_size - overlap
                for i in range(0, len(sentence_clean), step):
                    sub = sentence_clean[i: i + chunk_size]
                    if sub.strip():
                        chunks.append(sub.strip())
                current_chunk = ""
                continue

            # 判断加入当前句子后是否超出 chunk_size
            if len(current_chunk) + len(sentence) <= chunk_size:
                current_chunk += sentence
            else:
                # 当前 chunk 已满，保存并开启新 chunk（含 overlap）
                if current_chunk.strip():
                    chunks.append(current_chunk.strip())
                overlap_text = (
                    current_chunk[-overlap:]
                    if len(current_chunk) > overlap
                    else current_chunk
                )
                current_chunk = overlap_text + sentence

        # 收尾：保存最后一个 chunk
        if current_chunk.strip():
            chunks.append(current_chunk.strip())

    # 过滤掉空白 chunk
    return [c for c in chunks if c.strip()]


# ── 向量化 ──────────────────────────────────────────────────────────────


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    调用远程 OpenAI 兼容 embeddings 接口将文本转为向量。

    使用 settings.EMBEDDING_MODEL 指定的模型名称，通过
    settings.EMBEDDING_BASE_URL 和 settings.EMBEDDING_API_KEY 进行认证。
    支持批量输入（一次请求多段文本）。任何异常（未配置、网络、服务端错误）
    都会被捕获并返回空列表，由上层决定是否降级，而不会抛出 500。

    参数:
        texts: 待向量化的文本列表

    返回:
        向量列表，每个向量为 float 列表；如果未配置或调用失败则返回空列表。
    """
    if not texts:
        return []

    if not settings.EMBEDDING_BASE_URL or not settings.EMBEDDING_API_KEY:
        logger.warning("未配置 EMBEDDING_BASE_URL / EMBEDDING_API_KEY，跳过向量化")
        return []

    try:
        # 构造放在 try 内：避免依赖缺失或配置错误时向上抛出 500
        client = AsyncOpenAI(
            api_key=settings.EMBEDDING_API_KEY,
            base_url=settings.EMBEDDING_BASE_URL,
        )
        # DashScope 对单请求文本数有上限；分批调用并保持原顺序。
        batch_size = max(1, int(settings.EMBEDDING_BATCH_SIZE or 10))
        embeddings: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            batch = texts[start:start + batch_size]
            response = await client.embeddings.create(
                model=settings.EMBEDDING_MODEL,
                input=batch,
            )
            items = sorted(response.data, key=lambda item: getattr(item, "index", 0))
            batch_embeddings = [item.embedding for item in items]
            if len(batch_embeddings) != len(batch):
                logger.warning(
                    "embedding 返回数量不一致: 请求=%s 返回=%s",
                    len(batch), len(batch_embeddings),
                )
                return []
            embeddings.extend(batch_embeddings)
        dim = len(embeddings[0]) if embeddings else 0
        logger.info(f"成功向量化 {len(embeddings)} 条文本，维度={dim}")
        return embeddings

    except Exception as e:
        logger.warning(f"调用 embeddings 失败（模型={settings.EMBEDDING_MODEL}）: {e}")
        return []


# ── Milvus 连接与 Collection 管理（模块内部使用） ─────────────────────


def _ensure_milvus_connection() -> bool:
    """确保已建立 Milvus 连接，返回连接是否成功。"""
    if not _MILVUS_AVAILABLE:
        return False
    try:
        if not milvus_connections.has_connection("default"):
            milvus_connections.connect(
                "default",
                host=settings.MILVUS_HOST,
                port=settings.MILVUS_PORT,
            )
            logger.info(f"已连接到 Milvus: {settings.MILVUS_HOST}:{settings.MILVUS_PORT}")
        return True
    except MilvusException as e:
        logger.warning(f"连接 Milvus 失败: {e}")
        return False


def _get_or_create_collection(collection_name: str, dim: int) -> Optional[Collection]:
    """
    获取或创建 Milvus collection，确保向量索引已建立。

    参数:
        collection_name: Milvus collection 名称
        dim: 向量维度（由 embedding 模型决定）

    返回:
        Collection 对象；连接或创建失败时返回 None。
    """
    if not _ensure_milvus_connection():
        return None

    try:
        if utility.has_collection(collection_name):
            collection = Collection(collection_name)
        else:
            # 定义 collection 字段结构
            fields = [
                FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
                FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=65535),
                FieldSchema(name="vector", dtype=DataType.FLOAT_VECTOR, dim=dim),
                FieldSchema(name="metadata", dtype=DataType.JSON),
            ]
            schema = CollectionSchema(fields, description="知识库文档向量存储")
            collection = Collection(collection_name, schema)
            logger.info("创建 Milvus collection '%s'，向量维度=%d", collection_name, dim)

            # 创建 IVF_FLAT 向量索引，使用余弦相似度
            index_params = {
                "metric_type": "COSINE",
                "index_type": "IVF_FLAT",
                "params": {"nlist": 128},
            }
            collection.create_index("vector", index_params)
            logger.info("为 collection '%s' 创建向量索引", collection_name)

        # 加载 collection 到内存
        collection.load()
        return collection

    except MilvusException as e:
        logger.warning(f"操作 Milvus collection 失败: {e}")
        return None


# ── 切分 → 向量化 → 入库 一体化流程 ───────────────────────────────────


def _get_or_create_kb_collection(collection_name: str, dim: int) -> Optional[Collection]:
    """v2 知识库 collection：增加权限/版本过滤所需的标量字段。"""
    if not _ensure_milvus_connection():
        return None
    try:
        if utility.has_collection(collection_name):
            collection = Collection(collection_name)
        else:
            fields = [
                FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
                FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=65535),
                FieldSchema(name="vector", dtype=DataType.FLOAT_VECTOR, dim=dim),
                FieldSchema(name="metadata", dtype=DataType.JSON),
                FieldSchema(name="space_id", dtype=DataType.VARCHAR, max_length=64),
                FieldSchema(name="doc_id", dtype=DataType.VARCHAR, max_length=64),
                FieldSchema(name="status", dtype=DataType.VARCHAR, max_length=16),
                FieldSchema(name="version", dtype=DataType.VARCHAR, max_length=64),
            ]
            schema = CollectionSchema(fields, description="知识库 v2（空间/版本隔离）")
            collection = Collection(collection_name, schema)
            collection.create_index("vector", {
                "metric_type": "COSINE",
                "index_type": "IVF_FLAT",
                "params": {"nlist": 128},
            })
            logger.info("创建 v2 collection '%s'，向量维度=%d", collection_name, dim)
        collection.load()
        return collection
    except MilvusException as e:
        logger.warning("v2 collection 操作失败: %s", e)
        return None


def _expr_quote(value: str) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def delete_document_chunks(
    space_id: str, doc_id: str, collection_name: str = "kb_chunks"
) -> int:
    """删除某文档旧向量（重新上传同一文件前清理）。"""
    if not _MILVUS_AVAILABLE or not _ensure_milvus_connection():
        return 0
    try:
        if not utility.has_collection(collection_name):
            return 0
        collection = Collection(collection_name)
        result = collection.delete(
            f"space_id == {_expr_quote(space_id)} and doc_id == {_expr_quote(doc_id)}"
        )
        collection.flush()
        return int(getattr(result, "delete_count", 0) or 0)
    except MilvusException as e:
        logger.warning("清理文档旧向量失败: %s", e)
        return 0


def delete_version_chunks(
    space_id: str, version: str, collection_name: str = "kb_chunks"
) -> int:
    """删除某空间/版本的旧向量（发布重试前清理）。失败返回 0。"""
    if not _MILVUS_AVAILABLE or not _ensure_milvus_connection():
        return 0
    try:
        if not utility.has_collection(collection_name):
            return 0
        collection = Collection(collection_name)
        expr = (
            f"space_id == {_expr_quote(space_id)} and version == {_expr_quote(version)}"
        )
        result = collection.delete(expr)
        collection.flush()
        count = int(getattr(result, "delete_count", 0) or 0)
        logger.info("清理旧向量 space=%s version=%s count=%d", space_id, version, count)
        return count
    except MilvusException as e:
        logger.warning("清理旧向量失败: %s", e)
        return 0


async def store_chunks(
    chunks: list[dict],
    collection_name: str = "kb_chunks",
) -> int:
    """把结构化 chunk 写入 v2 collection（含 space_id / doc_id / version）。

    每个 chunk 至少包含：
    - content: str
    - space_id: str
    - doc_id: str
    - status: str
    - version: str
    - metadata: dict（可选）
    """
    if not chunks:
        return 0
    contents = [str(c.get("content") or "") for c in chunks]
    valid = [(i, text) for i, text in enumerate(contents) if text.strip()]
    if not valid:
        return 0
    embeddings = await embed_texts([text for _, text in valid])
    if not embeddings or len(embeddings) != len(valid):
        logger.warning("v2 chunk 向量化失败或数量不一致")
        return 0

    dim = len(embeddings[0])
    collection = _get_or_create_kb_collection(collection_name, dim)
    if collection is None:
        return 0

    kept = [chunks[i] for i, _ in valid]
    data = [
        [str(c.get("content") or "") for c in kept],
        embeddings,
        [c.get("metadata") or {} for c in kept],
        [str(c.get("space_id") or "") for c in kept],
        [str(c.get("doc_id") or "") for c in kept],
        [str(c.get("status") or "published") for c in kept],
        [str(c.get("version") or "") for c in kept],
    ]
    try:
        insert_result = collection.insert(data)
        collection.flush()
        count = len(insert_result.primary_keys)
        logger.info("v2 写入 %d 条 chunk 到 '%s'", count, collection_name)
        return count
    except MilvusException as e:
        logger.warning("v2 写入 Milvus 失败: %s", e)
        return 0


async def embed_and_store(
        texts: list[str],
        collection_name: str = "knowledge_base",
        metadatas: list[dict] | None = None,
) -> int:
    """
    文本切片 + 向量化 + Milvus 入库的完整流水线。

    流程：
    1. 对每条文本调用 chunk_text 切分为小片段
    2. 调用 embed_texts 将所有片段向量化
    3. 将向量及原文存入 Milvus collection

    参数:
        texts: 待入库的文本列表，每条通常为一个文档的完整内容
        collection_name: 目标 Milvus collection 名称，默认使用 settings.MILVUS_COLLECTION_NAME

    返回:
        成功存入的向量/片段数量。任何环节失败均返回 0。
    """
    if not texts:
        return 0

    used_collection = collection_name or settings.MILVUS_COLLECTION_NAME

    # 1. 切分文本
    all_chunks: list[str] = []
    all_meta: list[dict] = []
    for idx, text in enumerate(texts):
        chunks = chunk_text(text)
        base = metadatas[idx] if metadatas and idx < len(metadatas) else {}
        for cidx, chunk in enumerate(chunks):
            all_chunks.append(chunk)
            all_meta.append({**base, "chunk_index": cidx})

    if not all_chunks:
        logger.warning("文本切分后无有效内容")
        return 0

    logger.info(f"文本切分完成: {len(all_chunks)} 个片段")

    # 2. 向量化
    embeddings = await embed_texts(all_chunks)
    if not embeddings:
        logger.warning("向量化失败，无法存入 Milvus")
        return 0

    if len(embeddings) != len(all_chunks):
        logger.warning(f"向量数量({len(embeddings)})与文本片段数量({len(all_chunks)})不一致")
        return 0

    # 3. 存入 Milvus
    dim = len(embeddings[0])
    collection = _get_or_create_collection(used_collection, dim)
    if collection is None:
        return 0

    try:
        data = [
            all_chunks,  # content 字段
            embeddings,  # vector 字段
            all_meta,  # metadata 字段（来源/文件名/片段序号）
        ]
        insert_result = collection.insert(data)
        collection.flush()
        count = len(insert_result.primary_keys)
        logger.info("成功存入 %d 条向量到 collection '%s'", count, used_collection)
        return count

    except MilvusException as e:
        logger.warning(f"写入 Milvus 失败: {e}")
        return 0
