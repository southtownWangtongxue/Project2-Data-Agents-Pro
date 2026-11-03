"""供应商预设（Vendor Presets）—— 减少模型配置步骤。

仅收录 **OpenAI 兼容协议** 的厂商接入点；「自定义」用于任意兼容端点。
数据源：`configs/llm_vendors.json`（缺失时回退 `.example.json`）。

设计要点：
- `api_base` 是接入点根地址（写到 /v1 层级），路径由 OpenAI SDK 补全；
- `default_models` 只是下拉建议，最终以用户填写的上游真实 model id 为准；
- `default_capabilities` / `default_max_context` 在选中厂商时预填，
  用户仍可改（但 `max_context_window` 在管理端只读展示，见 config_api）。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.config_manager import get_config_manager

_FILE = "llm_vendors.json"
_CONFIGS_DIR = Path(__file__).resolve().parent.parent.parent / "configs"


def _load_raw() -> dict[str, Any]:
    try:
        data = get_config_manager().get(_FILE)
        if data and data.get("vendors"):
            return data
    except Exception:  # noqa: BLE001 —— 配置异常时回退示例文件
        pass
    for name in (_FILE, "llm_vendors.example.json"):
        path = _CONFIGS_DIR / name
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
    return {"vendors": []}


def list_vendors() -> list[dict[str, Any]]:
    """全部供应商预设（自定义排第一）。"""
    vendors = list(_load_raw().get("vendors") or [])
    vendors.sort(key=lambda v: 0 if v.get("id") == "custom" else 1)
    return vendors


def get_vendor(vendor_id: str | None) -> dict[str, Any] | None:
    if not vendor_id:
        return None
    return next((v for v in list_vendors() if v.get("id") == vendor_id), None)


def normalize_provider(provider: dict[str, Any]) -> dict[str, Any]:
    """补齐新字段（兼容旧配置），并按厂商预设合并默认值。

    规则：
    - 缺 `vendor` → custom；缺 `protocol` → openai
    - 缺 `max_context_window` → 厂商默认 → 旧 `context_window` → 192K
    - `context_window`（聊天侧实际使用窗口）clamp 到 `max_context_window`
    - 显式缺 `thinking_mode` 时取厂商默认（老配置不会有该键时按厂商补）
    """
    out = dict(provider or {})
    vendor_id = str(out.get("vendor") or "custom")
    vendor = get_vendor(vendor_id) or {}
    out["vendor"] = vendor_id
    out["protocol"] = str(out.get("protocol") or vendor.get("protocol") or "openai")

    max_ctx = 0
    try:
        max_ctx = int(out.get("max_context_window") or 0)
    except (TypeError, ValueError):
        max_ctx = 0
    if max_ctx <= 0:
        try:
            max_ctx = int(vendor.get("default_max_context") or 0)
        except (TypeError, ValueError):
            max_ctx = 0
    if max_ctx <= 0:
        try:
            max_ctx = int(out.get("context_window") or 0)
        except (TypeError, ValueError):
            max_ctx = 0
    out["max_context_window"] = max_ctx or 1_000_000

    try:
        used = int(out.get("context_window") or 0)
    except (TypeError, ValueError):
        used = 0
    if used <= 0:
        used = out["max_context_window"]
    out["context_window"] = min(used, out["max_context_window"])

    if "thinking_mode" not in out:
        caps = vendor.get("default_capabilities") or {}
        out["thinking_mode"] = bool(caps.get("thinking"))

    # 新增 provider 未显式传 name 时用 model 兜底（界面已不展示显示名称）
    if not str(out.get("name") or "").strip():
        out["name"] = str(out.get("model") or out.get("id") or "model")
    return out
