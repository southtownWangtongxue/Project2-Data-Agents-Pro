/**
 * sdk/provider.ts —— 模型能力的纯函数派生（可单测）
 *
 * 背景（2026-10-20）：思考能力曾有两个来源（`thinking_mode` 与
 * `capabilities.thinking`），配置中心去掉「推理输出」后仍可能出现
 * 「修改配置文件 → 深度思考显示不支持」。这里统一成单一入口：
 * - 显式 `thinking_mode` 为准（false 才禁用）
 * - 旧配置只有 `capabilities.thinking` 时只读兼容
 * - 都没有 → 视为支持（未知模型不误判禁用）
 */
import type { LlmProvider } from '@/stores/config'

/**
 * 归一化后端返回的 provider（兼容旧配置 / 后端未热更新）。
 *
 * 旧 `llm_providers.json` 可能缺 `vendor / max_context_window / context_window`，
 * 直接读会出现「上限 —」「深度思考不支持」的误判。这里在前端兜底：
 * - max 上限：max_context_window → context_window → 1M（2026-10-22 起默认 1M）
 * - 实际窗口：clamp(context_window, max)
 * - vendor：缺省 custom
 */
export function normalizeProvider(p: LlmProvider): LlmProvider {
  const max = Number(p.max_context_window) > 0
    ? Number(p.max_context_window)
    : Number(p.context_window) > 0
      ? Number(p.context_window)
      : 1_000_000
  return {
    ...p,
    vendor: p.vendor || 'custom',
    protocol: p.protocol || 'openai',
    max_context_window: max,
    context_window: clampContextWindow(p.context_window, max),
  }
}

/** 当前模型是否支持深度思考（前端开关可用性） */
export function deriveThinkingCapable(provider?: LlmProvider | null): boolean {
  if (!provider) return true
  if (typeof provider.thinking_mode === 'boolean') {
    return provider.thinking_mode || !!provider.capabilities?.thinking
  }
  if (provider.capabilities?.thinking) return true
  return true
}

/** 聊天侧实际使用窗口：不得超过模型硬上限，也不得小于 1K */
export function clampContextWindow(used?: number | null, max?: number | null): number {
  const limit = Number(max) > 0 ? Number(max) : 1_000_000
  const value = Number(used) > 0 ? Number(used) : limit
  return Math.max(1_000, Math.min(value, limit))
}

/** 上下文用量占比（0-100 的整数） */
export function contextUsedPct(used: number, window: number): number {
  if (!window || window <= 0) return 0
  return Math.min(100, Math.round((used / window) * 100))
}
