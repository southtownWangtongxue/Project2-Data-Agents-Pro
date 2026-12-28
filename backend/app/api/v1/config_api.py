"""
配置管理 API (V2.0) — LLM / Skill / MCP 增删改查 + 热更新。

所有接口需要 admin 权限（user_type == "00"）。
"""
import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException
from pathlib import Path
from pydantic import BaseModel, Field

from app.api.v1.auth import get_current_user
from app.core.config_bootstrap import get_setup_status
from app.core.config_manager import get_config_manager
from app.utils.log_utils import log

router = APIRouter(prefix="/config", tags=["config"])


# ── 权限检查 ──

async def require_admin(user: dict = Depends(get_current_user)):
    if user.get("user_type") != "00":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user


# ── R19 配置分层：生效 dump + 补丁重载 ──

@router.get("/effective", summary="全量生效特性开关（R19 审计）")
async def dump_effective_config(user: dict = Depends(require_admin)):
    """dump 白名单内全部特性开关的生效值与来源（default / patch）。"""
    from app.core.config_layer import dump_effective
    return {"flags": dump_effective()}


@router.post("/patch/reload", summary="重载运维补丁层（R19）")
async def reload_config_patch(user: dict = Depends(require_admin)):
    """手动重载 configs/patch.json 并重新应用覆盖（watchdog 亦会自动监听）。"""
    from app.core.config_layer import reload_patch
    applied = reload_patch()
    return {"ok": True, "applied": applied}


# ── 首次配置状态 ──

@router.get("/setup-status", summary="首次配置状态")
async def setup_status(_admin=Depends(require_admin)):
    mgr = get_config_manager()
    return get_setup_status(providers=mgr.llm_providers)


# ── LLM Providers ──

@router.get("/llm")
async def list_llm(_admin=Depends(require_admin)):
    """模型列表。

    读取时做一次 `normalize_provider`（不落盘）：旧配置缺 `vendor /
    max_context_window / context_window / thinking_mode` 时按厂商预设或
    `context_window` 兜底，避免前端出现「上限 —」「深度思考不支持」这类
    由缺字段导致的误判（2026-10-20）。
    """
    from app.core.vendors import normalize_provider

    mgr = get_config_manager()
    providers = [normalize_provider(p) for p in mgr.llm_providers]
    return {"providers": providers, "mode_defaults": mgr.mode_defaults}


class LLMCapabilities(BaseModel):
    """全模态能力声明(配置中心高级配置复选框组)。"""

    tools: bool = True          # 工具调用
    image_input: bool = False   # 图片输入(多模态)
    thinking: bool = False      # 推理/思考内容输出


class LLMParams(BaseModel):
    """采样与推理参数(对齐 OpenAI SDK ChatCompletion.create)。"""

    top_p: float = 1.0
    presence_penalty: float = 0.0
    frequency_penalty: float = 0.0
    # 思考强度: minimal / low / medium / high(空=不指定,按提供方默认)
    reasoning_effort: str = ""
    seed: int | None = None


class LLMProvider(BaseModel):
    id: str = ""  # 新增时可不传，由 create_llm 按模型名生成；编辑时由路径参数覆盖
    name: str
    api_base: str
    api_key_env: str = ""
    api_key: str = ""
    key_mode: str = "env"  # "env" = 从环境变量读取 / "direct" = 直接使用 api_key
    model: str
    temperature: float = 0.3
    max_tokens: int = 4096
    # 上下文窗口(tokens):读数条「上下文已用」的分母,三弹窗联动(2026-10-18)
    context_window: int = 1_000_000
    # 模型硬上限（tokens）：管理端只读展示，聊天侧实际窗口不得超过它
    max_context_window: int = 1_000_000
    # 供应商预设 id（custom / tencent-tokenhub-sg / zhipu / kimi / minimax / deepseek）
    vendor: str = "custom"
    # 协议：openai = SDK 自动补全 /chat/completions；raw = 允许直接填完整地址
    protocol: str = "openai"
    is_default: bool = False
    enabled: bool = True
    # 全模态与思考能力
    capabilities: LLMCapabilities = Field(default_factory=LLMCapabilities)
    # 思考模式（单一事实来源；capabilities.thinking 仅为旧配置只读兼容）
    thinking_mode: bool = True
    params: LLMParams = Field(default_factory=LLMParams)


def _slugify(text: str) -> str:
    """模型名 → provider id（界面已不展示 id，由后端自动生成）。"""
    import re as _re

    slug = _re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (slug or "model")[:48]


@router.get("/llm/vendors", summary="供应商预设（模型配置下拉数据源）")
async def list_llm_vendors(_admin=Depends(require_admin)):
    from app.core.vendors import list_vendors

    return {"vendors": list_vendors()}


class LLMTestRequest(BaseModel):
    """「测试连接」入参：保存前验证 Key / 地址 / 模型是否可用。"""

    api_base: str
    api_key: str = ""
    api_key_env: str = ""
    key_mode: str = "direct"
    model: str
    protocol: str = "openai"


@router.post("/llm/test", summary="测试模型连通性（不落库）")
async def test_llm(body: LLMTestRequest, _admin=Depends(require_admin)):
    """最小化探测：先 `/models`，不可用时发一次 1-token 对话。

    只返回可执行结论（DNS / TLS / 401 / 404 / 超时），不记录明文 key。
    """
    import os as _os
    import time as _time

    import httpx as _httpx

    from app.core.llm import normalize_api_base

    base = normalize_api_base(body.api_base, body.protocol)
    if not base:
        raise HTTPException(400, "接口地址不能为空")

    key = (body.api_key or "").strip()
    if not key and body.key_mode == "env" and body.api_key_env:
        key = (_os.getenv(body.api_key_env) or "").strip()
    if not key:
        return {"ok": False, "latency_ms": 0, "status": 0, "method": "none",
                "detail": "缺少 API Key（环境变量未读取到，或未填写）"}

    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    started = _time.monotonic()

    def _ms() -> int:
        return int((_time.monotonic() - started) * 1000)

    try:
        async with _httpx.AsyncClient(timeout=12.0) as client:
            # 1) 优先列模型：轻量且能验证鉴权
            try:
                r = await client.get(f"{base}/models", headers=headers)
                if r.status_code == 200:
                    models = []
                    try:
                        models = [m.get("id") for m in (r.json().get("data") or [])][:200]
                    except Exception:  # noqa: BLE001
                        models = []
                    return {"ok": True, "latency_ms": _ms(), "status": 200,
                            "method": "models", "detail": "连接成功", "models": models}
                if r.status_code in (401, 403):
                    return {"ok": False, "latency_ms": _ms(), "status": r.status_code,
                            "method": "models", "detail": "鉴权失败：API Key 无效或无权限"}
                if r.status_code not in (404, 405):
                    detail = (r.text or "")[:180]
                    return {"ok": False, "latency_ms": _ms(), "status": r.status_code,
                            "method": "models", "detail": f"接口返回 {r.status_code}：{detail}"}
            except _httpx.TimeoutException:
                return {"ok": False, "latency_ms": _ms(), "status": 0,
                        "method": "models", "detail": "连接超时（12s），检查网络或代理"}
            except _httpx.ConnectError as exc:
                return {"ok": False, "latency_ms": _ms(), "status": 0,
                        "method": "models", "detail": f"无法连接（DNS/TLS/网络）：{exc}"}

            # 2) 回退：1-token 对话（部分网关不实现 /models）
            r2 = await client.post(
                f"{base}/chat/completions",
                headers=headers,
                json={
                    "model": body.model,
                    "messages": [{"role": "user", "content": "ping"}],
                    "max_tokens": 1,
                    "stream": False,
                },
            )
            if r2.status_code == 200:
                return {"ok": True, "latency_ms": _ms(), "status": 200,
                        "method": "chat", "detail": "连接成功（对话探测）"}
            if r2.status_code in (401, 403):
                detail = "鉴权失败：API Key 无效或无权限"
            elif r2.status_code == 404:
                detail = "模型不存在或路径不正确（检查接口地址 / 模型名）"
            else:
                detail = f"接口返回 {r2.status_code}：{(r2.text or '')[:180]}"
            return {"ok": False, "latency_ms": _ms(), "status": r2.status_code,
                    "method": "chat", "detail": detail}
    except _httpx.TimeoutException:
        return {"ok": False, "latency_ms": _ms(), "status": 0, "method": "chat",
                "detail": "连接超时（12s），检查网络或代理"}
    except Exception as exc:  # noqa: BLE001 —— 探测失败不影响保存
        return {"ok": False, "latency_ms": _ms(), "status": 0, "method": "chat",
                "detail": f"连接失败：{exc}"}


@router.post("/llm")
async def create_llm(provider: LLMProvider, _admin=Depends(require_admin)):
    from app.core.vendors import normalize_provider

    mgr = get_config_manager()
    data = mgr.get("llm_providers.json")
    providers = data.get("providers", [])

    payload = normalize_provider(provider.model_dump())
    # id 界面已隐藏：未提供时按模型名自动生成，冲突时追加序号
    base_id = _slugify(payload.get("id") or payload.get("model") or "model")
    pid = base_id
    n = 1
    existing = {p.get("id") for p in providers}
    while pid in existing:
        n += 1
        pid = f"{base_id}-{n}"
    payload["id"] = pid
    payload["name"] = payload.get("name") or payload.get("model") or pid

    if payload.get("is_default"):
        for p in providers:
            p["is_default"] = False
    providers.append(payload)
    data["providers"] = providers
    err = mgr.save("llm_providers.json", data)
    if err:
        raise HTTPException(500, f"保存失败: {err}")
    return {"ok": True, "id": pid}


# 注意：静态路径 /llm/mode-defaults 必须先于 /llm/{provider_id} 注册，
# 否则会被路径参数路由抢先匹配（FastAPI 按注册顺序匹配），导致该接口永远不可达。
class ProviderRuntime(BaseModel):
    """运行时参数(模型选择器内联配置):上下文窗口 + 思考强度。

    只更新这两项,避免前端为改一个数值回传整个 provider(含 api_key)。
    """

    context_window: int | None = Field(None, ge=1_000, le=8_000_000, description="上下文窗口 tokens")
    reasoning_effort: str | None = Field(None, description="思考强度: '' | minimal | low | medium | high | max")


@router.patch("/llm/{provider_id}/runtime", summary="更新模型运行时参数(上下文窗口/思考强度)")
async def update_provider_runtime(
    provider_id: str,
    body: ProviderRuntime,
    _admin=Depends(require_admin),
):
    """供模型选择器内联配置:上下文窗口写入 provider，思考强度写入 params。

    上下文窗口同时是读数条「上下文已用」的分母（usage.context.window），
    修改后下一次对话即生效。
    """
    mgr = get_config_manager()
    data = mgr.get("llm_providers.json")
    providers = data.get("providers", [])
    target = next((p for p in providers if p.get("id") == provider_id), None)
    if target is None:
        raise HTTPException(404, f"Provider {provider_id} 不存在")
    if body.context_window is not None:
        # 聊天侧实际窗口不得超过模型硬上限（只读字段，管理端不可改）
        limit = int(target.get("max_context_window") or target.get("context_window") or 0)
        if limit > 0:
            body.context_window = min(int(body.context_window), limit)
    if body.context_window is not None:
        target["context_window"] = int(body.context_window)
    if body.reasoning_effort is not None:
        params = target.get("params") or {}
        params["reasoning_effort"] = body.reasoning_effort
        target["params"] = params
    err = mgr.save("llm_providers.json", data)
    if err:
        raise HTTPException(500, f"保存失败: {err}")
    return {
        "ok": True,
        "id": provider_id,
        "context_window": target.get("context_window", 1_000_000),
        "reasoning_effort": (target.get("params") or {}).get("reasoning_effort", ""),
    }


@router.put("/llm/mode-defaults")
async def update_mode_defaults(body: dict, _admin=Depends(require_admin)):
    mgr = get_config_manager()
    data = mgr.get("llm_providers.json")
    data["mode_defaults"] = body
    mgr.save("llm_providers.json", data)
    return {"ok": True}


@router.put("/llm/{provider_id}")
async def update_llm(provider_id: str, provider: LLMProvider, _admin=Depends(require_admin)):
    from app.core.vendors import normalize_provider

    mgr = get_config_manager()
    data = mgr.get("llm_providers.json")
    providers = data.get("providers", [])
    idx = next((i for i, p in enumerate(providers) if p["id"] == provider_id), None)
    if idx is None:
        raise HTTPException(404, f"Provider {provider_id} 不存在")
    if provider.is_default:
        for p in providers:
            p["is_default"] = False
    payload = normalize_provider(provider.model_dump())
    payload["id"] = provider_id  # 编辑时 id 不可变
    providers[idx] = payload
    data["providers"] = providers
    mgr.save("llm_providers.json", data)
    return {"ok": True, "id": provider_id}


@router.delete("/llm/{provider_id}")
async def delete_llm(provider_id: str, _admin=Depends(require_admin)):
    mgr = get_config_manager()
    data = mgr.get("llm_providers.json")
    providers = [p for p in data.get("providers", []) if p["id"] != provider_id]
    if len(providers) == len(data.get("providers", [])):
        raise HTTPException(404, f"Provider {provider_id} 不存在")
    data["providers"] = providers
    mgr.save("llm_providers.json", data)
    return {"ok": True}


# ── Skills ──

# 技能实体目录（已安装 skill 实际落盘位置）与目录库（安装模板来源）
_SKILLS_DIR = Path(__file__).resolve().parent.parent.parent / "skills" / "skills"
_CATALOG_DIR = Path(__file__).resolve().parent.parent.parent / "skills" / "catalog"


def _skill_installed(skill_id: str) -> bool:
    """判断 folder 类型技能是否已安装（文件夹存在）"""
    return (_SKILLS_DIR / skill_id).is_dir()


@router.get("/capabilities", summary="能力目录（输入框与配置中心共用）")
async def get_capabilities(mode: str | None = None, user: dict = Depends(get_current_user)):
    """Skill / MCP / 输入模板 / 引用源的统一清单。

    与配置中心同源（`configs/*.json`），供输入框「功能应用」「@ 选择器」
    读取；普通用户可调用（只返回可用能力，不含密钥）。
    """
    from app.core.capabilities import list_capabilities
    from app.core.preferences import overlay_user_enabled

    data = list_capabilities(mode)
    # 叠加个人启用态：输入框只展示「全局启用 ∩ 个人启用」的能力
    user_name = str(user.get("user_name") or "")
    data["skills"] = await overlay_user_enabled(data.get("skills") or [], user_name, "skill")
    data["mcp_servers"] = await overlay_user_enabled(data.get("mcp_servers") or [], user_name, "mcp")
    # 插件子代理与斜杠命令：输入框 `@Agent` / `/` 面板的数据源
    try:
        from app.core.plugins import enabled_agent_specs, list_commands

        agents = [
            {"kind": "agent", "id": a["id"], "name": a.get("name") or a["id"],
             "description": a.get("description") or "", "plugin": a.get("plugin")}
            for a in enabled_agent_specs()
        ]
        data["agents"] = await overlay_user_enabled(agents, user_name, "agent")
        data["commands"] = list_commands()
    except Exception as exc:  # noqa: BLE001 —— 插件异常不影响能力目录
        log.warning("[config] 插件能力读取失败: %s", exc)
        data.setdefault("agents", [])
        data.setdefault("commands", [])
    data["user"] = {"user_name": user.get("user_name"), "user_type": user.get("user_type")}
    return data


@router.get("/skills")
async def list_skills(user: dict = Depends(get_current_user)):
    """技能列表（2026-10-22：三源合并，普通用户也可读）。

    来源：`configs/skills.json` + `app/skills/skills/*/SKILL.md` +
    `app/skills/catalog/*`。此前只读 configs，导致磁盘技能（如 wechat-notify）
    完全不可见。写操作仍要求管理员（见下方接口）。
    """
    from app.core.skills_registry import list_skills as _registry_skills
    from app.core.preferences import overlay_user_enabled

    rows = await overlay_user_enabled(
        _registry_skills(),
        user_name=str(user.get("user_name") or ""),
        kind="skill",
    )
    return {"skills": rows}


class SkillAction(BaseModel):
    id: str


@router.post("/skills/install")
async def install_skill(body: SkillAction, _admin=Depends(require_admin)):
    """安装技能：从目录库复制 SKILL.md + 执行脚本到 skills 实体目录"""
    import shutil

    mgr = get_config_manager()
    data = mgr.get("skills.json")
    skills = data.get("skills", [])
    skill = next((s for s in skills if s["id"] == body.id), None)
    if skill is None:
        raise HTTPException(404, f"未找到技能 {body.id}")
    if skill.get("type") != "folder":
        raise HTTPException(400, "该技能为内置能力，不支持安装/卸载")

    src = _CATALOG_DIR / body.id
    if not src.is_dir():
        raise HTTPException(404, f"目录库缺少模板: {body.id}")

    dst = _SKILLS_DIR / body.id
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)

    skill["installed"] = True
    skill["enabled"] = True
    mgr.save("skills.json", data)
    return {"ok": True, "installed": True}


@router.post("/skills/uninstall")
async def uninstall_skill(body: SkillAction, _admin=Depends(require_admin)):
    """卸载技能：删除 skills 实体目录（保留目录库模板，可再次安装）"""
    import shutil

    mgr = get_config_manager()
    data = mgr.get("skills.json")
    skills = data.get("skills", [])
    skill = next((s for s in skills if s["id"] == body.id), None)
    if skill is None:
        raise HTTPException(404, f"未找到技能 {body.id}")
    if skill.get("type") != "folder":
        raise HTTPException(400, "该技能为内置能力，不支持安装/卸载")

    dst = _SKILLS_DIR / body.id
    if dst.is_dir():
        shutil.rmtree(dst)

    skill["installed"] = False
    skill["enabled"] = False
    mgr.save("skills.json", data)
    return {"ok": True, "installed": False}


@router.put("/skills/{skill_id}")
async def update_skill(skill_id: str, body: dict, _admin=Depends(require_admin)):
    mgr = get_config_manager()
    data = mgr.get("skills.json")
    skills = data.get("skills", [])
    idx = next((i for i, s in enumerate(skills) if s["id"] == skill_id), None)
    if idx is None:
        raise HTTPException(404)
    skills[idx].update(body)
    data["skills"] = skills
    mgr.save("skills.json", data)
    return {"ok": True}


# ── MCP Servers ──

@router.get("/mcp")
async def list_mcp(_admin=Depends(require_admin)):
    return {"servers": get_config_manager().mcp_servers}


@router.post("/mcp")
async def create_mcp(body: dict, _admin=Depends(require_admin)):
    mgr = get_config_manager()
    data = mgr.get("mcp_servers.json")
    servers = data.get("servers", [])
    servers.append(body)
    data["servers"] = servers
    mgr.save("mcp_servers.json", data)
    return {"ok": True}


@router.put("/mcp/{server_id}")
async def update_mcp(server_id: str, body: dict, _admin=Depends(require_admin)):
    mgr = get_config_manager()
    data = mgr.get("mcp_servers.json")
    servers = data.get("servers", [])
    idx = next((i for i, s in enumerate(servers) if s["id"] == server_id), None)
    if idx is None:
        raise HTTPException(404)
    servers[idx].update(body)
    data["servers"] = servers
    mgr.save("mcp_servers.json", data)
    return {"ok": True}


@router.delete("/mcp/{server_id}")
async def delete_mcp(server_id: str, _admin=Depends(require_admin)):
    mgr = get_config_manager()
    data = mgr.get("mcp_servers.json")
    servers = [s for s in data.get("servers", []) if s["id"] != server_id]
    data["servers"] = servers
    mgr.save("mcp_servers.json", data)
    return {"ok": True}


# ── MCP 连接测试（原生 stdio JSON-RPC 握手，无需 mcp SDK）──

@router.post("/mcp/test")
async def test_mcp(body: dict, _admin=Depends(require_admin)):
    """
    在保存前验证 MCP 服务端点的连通性。

    通过子进程以 stdio 方式启动 server，发送 MCP `initialize` 请求，
    并等待其 JSON-RPC 响应，据此判断服务是否可用。
    """
    command = (body.get("command") or "").strip()
    args = body.get("args") or []
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            args = [a for a in args.split() if a]
    if not isinstance(args, list):
        args = []

    if not command:
        return {"ok": False, "success": False, "message": "启动命令不能为空"}

    def _probe():
        """在线程中通过 stdio 启动 MCP server 并完成 initialize 握手。

        不使用 asyncio.create_subprocess_exec：在 Windows 的某些事件循环策略下
        该方法会抛 NotImplementedError。改用标准库 subprocess + 线程读取（带超时），
        跨平台更稳健。
        """
        import subprocess
        import threading

        init_req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "dataagent-probe", "version": "1.0"},
            },
        }
        payload = json.dumps(init_req) + "\n"

        try:
            proc = subprocess.Popen(
                [command, *args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except FileNotFoundError:
            return {"ok": False, "success": False, "message": f"命令未找到: {command}（请确认已安装并在 PATH 中）"}
        except Exception as exc:
            return {"ok": False, "success": False, "message": f"启动失败: {type(exc).__name__}: {exc}"}

        try:
            proc.stdin.write(payload)
            proc.stdin.flush()

            # 读取首行响应（部分 server 会先输出日志行），带 10s 超时
            box: dict = {}

            def _read_line():
                try:
                    box["line"] = proc.stdout.readline()
                except Exception:
                    box["line"] = ""

            th = threading.Thread(target=_read_line)
            th.start()
            th.join(timeout=10)
            if th.is_alive():
                proc.kill()
                return {"ok": False, "success": False, "message": "连接超时（>10s），服务未返回 initialize 响应"}

            raw = (box.get("line") or "").strip()
            if not raw:
                return {"ok": False, "success": False, "message": "服务未返回任何响应"}

            try:
                resp = json.loads(raw)
            except json.JSONDecodeError:
                return {"ok": False, "success": False, "message": f"未收到有效 JSON-RPC 响应: {raw[:160]}"}

            if resp.get("jsonrpc") == "2.0" and "id" in resp:
                proto = resp.get("result", {}).get("protocolVersion", "未知")
                return {"ok": True, "success": True, "message": f"连接成功（MCP 协议版本: {proto}）"}
            return {"ok": False, "success": False, "message": f"响应格式异常: {raw[:160]}"}
        except Exception as exc:
            return {"ok": False, "success": False, "message": f"握手失败: {type(exc).__name__}: {exc}"}
        finally:
            try:
                proc.kill()
            except Exception:
                pass

    return await asyncio.to_thread(_probe)
