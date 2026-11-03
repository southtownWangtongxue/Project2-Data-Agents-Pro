import { describe, expect, it } from 'vitest'
import { clampContextWindow, contextUsedPct, deriveThinkingCapable, normalizeProvider } from './provider'
import type { LlmProvider } from '@/stores/config'

const base: LlmProvider = {
  id: 'demo',
  name: 'demo',
  model: 'GLM-5.3',
  api_base: 'https://example.com/v1',
  enabled: true,
  is_default: false,
  key_mode: 'direct',
  temperature: 0.3,
  max_tokens: 4096,
}

describe('deriveThinkingCapable —— 思考能力单一派生', () => {
  it('thinking_mode=true → 支持', () => {
    expect(deriveThinkingCapable({ ...base, thinking_mode: true })).toBe(true)
  })

  it('thinking_mode=false 且无旧字段 → 不支持（显式关闭）', () => {
    expect(deriveThinkingCapable({ ...base, thinking_mode: false })).toBe(false)
  })

  it('旧配置只有 capabilities.thinking=true → 兼容为支持', () => {
    expect(deriveThinkingCapable({ ...base, capabilities: { thinking: true } })).toBe(true)
  })

  it('字段全缺省 → 视为支持（不误判禁用）', () => {
    expect(deriveThinkingCapable(base)).toBe(true)
    expect(deriveThinkingCapable(null)).toBe(true)
  })
})

describe('clampContextWindow —— 实际窗口不得超过模型上限', () => {
  it('超过上限时回落到上限', () => {
    expect(clampContextWindow(1_000_000, 200_000)).toBe(200_000)
  })

  it('未设置时使用上限', () => {
    expect(clampContextWindow(undefined, 128_000)).toBe(128_000)
  })

  it('低于下限时抬到 1K', () => {
    expect(clampContextWindow(10, 200_000)).toBe(1_000)
  })

  it('未配置上限与窗口时默认 1M（2026-10-22）', () => {
    expect(clampContextWindow(undefined, undefined)).toBe(1_000_000)
  })
})

describe('normalizeProvider —— 旧配置归一化', () => {
  it('缺 max_context_window 时用 context_window 兜底', () => {
    const p = normalizeProvider({ ...base, context_window: 300_000 })
    expect(p.max_context_window).toBe(300_000)
    expect(p.context_window).toBe(300_000)
    expect(p.vendor).toBe('custom')
  })

  it('全缺省时上限 1M', () => {
    const p = normalizeProvider({ ...base })
    expect(p.max_context_window).toBe(1_000_000)
    expect(p.context_window).toBe(1_000_000)
  })
})

describe('contextUsedPct', () => {
  it('按窗口计算百分比并封顶 100', () => {
    expect(contextUsedPct(50_000, 200_000)).toBe(25)
    expect(contextUsedPct(999_999, 1000)).toBe(100)
    expect(contextUsedPct(10, 0)).toBe(0)
  })
})
