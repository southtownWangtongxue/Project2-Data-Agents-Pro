"""
DeepAgent 固定工具集。

包含不通过 Skill 机制动态加载、直接注册到 DeepAgent 的固定工具，
如百度联网搜索。
"""
from __future__ import annotations

import asyncio
import os
from typing import Any

import httpx

from app.utils.log_utils import log


# ── 百度联网搜索 ──────────────────────────────────────────────

_DEFAULT_SEARCH_URL = "https://qianfan.baidubce.com/v2/ai_search/web_search"


def _baidu_config() -> tuple[str, str]:
    """调用时解析百度搜索配置 → (url, api_key)。

    ⚠️ 不能在模块导入期用 os.getenv 读取:项目没有 load_dotenv(),
    pydantic Settings 只把 .env 灌进 Settings 实例、不写入 os.environ,
    导入期读到的 key 恒为空 → 每次搜索都是 401(2026-10-19 实测根因)。
    因此优先读 settings(自动加载 .env),再回退 os.environ(容器/CI 注入)。
    """
    url, key = "", ""
    try:
        from app.core.config import settings

        url = (getattr(settings, "BAIDU_WEB_SEARCH_URL", "") or "").strip()
        key = (getattr(settings, "BAIDU_API_KEY", "") or "").strip()
    except Exception:  # noqa: BLE001 —— 配置模块异常不阻断工具
        pass
    url = url or os.getenv("BAIDU_WEB_SEARCH_URL", "") or _DEFAULT_SEARCH_URL
    key = key or os.getenv("BAIDU_API_KEY", "")
    return url, key


def _do_baidu_search(keyword: str) -> str:
    """同步执行百度搜索（在线程池中运行）。"""
    url, api_key = _baidu_config()
    if not api_key:
        return "联网搜索未配置（缺少 BAIDU_API_KEY），请管理员在 .env 中配置后重启后端。"
    json_data = {
        "messages": [{"content": keyword, "role": "user"}],
        "search_source": "baidu_search_v2",
        "resource_type_filter": [{"type": "web", "top_k": 3}],
    }
    response = httpx.post(
        url,
        json=json_data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        timeout=15.0,
    )
    response.raise_for_status()
    data = response.json()
    references = data.get("references")
    if references:
        return "\n\n".join(ref.get("content", "") for ref in references)
    return "没有搜索到任何结果"


async def web_search_tool(keyword: str) -> str:
    """百度联网搜索工具——获取实时公开信息。

    使用百度搜索 API 检索互联网上的公开网页信息，适合需要最新数据的问题：
    天气预报、新闻、股价、最新资讯等。

    Args:
        keyword: 搜索关键词（建议用自然语言短语，如"长沙今天天气"）

    Returns:
        str: 搜索结果摘要文本
    """
    log.info("[WebSearch] 百度搜索: %s", keyword[:100])
    try:
        return await asyncio.to_thread(_do_baidu_search, keyword)
    except httpx.HTTPStatusError as exc:
        log.warning("[WebSearch] HTTP %d: %s", exc.response.status_code, exc)
        return f"搜索请求失败（HTTP {exc.response.status_code}），请稍后重试。"
    except Exception as exc:
        log.warning("[WebSearch] 搜索异常: %s", exc)
        return f"搜索服务暂时不可用: {exc}"


# ── 固定工具注册 ──────────────────────────────────────────────

_FIXED_TOOLS: list[Any] = []


def _register_search_seam() -> None:
    """注册 search seam：百度搜索作为默认 provider（Phase 3 能力接缝）。

    未来接入其他搜索后端（如 bing/tavily）时，只需 register + select，
    无需改动 consumer（get_fixed_tools）。
    """
    from app.core.seam import get_seam

    seam = get_seam()
    if not seam.providers("search"):
        seam.define("search", "联网搜索后端", default="baidu")
        seam.register("search", "baidu", lambda: web_search_tool, "百度搜索 (baidu_search_v2)")


def get_fixed_tools() -> list[Any]:
    """返回 DeepAgent 固定工具列表（可追加）。

    Phase 3：SEAM_ENABLED=true 时经能力接缝解析搜索后端。
    """
    from app.core.seam import get_seam, seam_enabled

    # 延迟注册，确保只在模块导入后执行一次
    if not _FIXED_TOOLS:
        if seam_enabled():
            _register_search_seam()
            search_tool = get_seam().resolve("search")
            _FIXED_TOOLS.append(search_tool)
            log.info("[DeepAgent] 固定工具注册: search (经 seam: %s)", get_seam().selected("search"))
        else:
            _FIXED_TOOLS.append(web_search_tool)
            log.info("[DeepAgent] 固定工具注册: web_search_tool (百度)")

        # R23：执行层工具（默认关闭；开启后经 R9 流水线 + R11 档位管控）
        from app.deepagent.tools_exec import get_exec_tools
        _FIXED_TOOLS.extend(get_exec_tools())
    return _FIXED_TOOLS
