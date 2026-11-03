/**
 * stores/config.ts —— 模型/配置中心状态(zustand)
 * LLM provider 列表(含 thinking_mode/capabilities/context_window)、模式默认映射
 */
import { create } from 'zustand'
import { api } from '@/api/client'
import { clampContextWindow, deriveThinkingCapable, normalizeProvider } from '@/sdk/provider'
import { useChatStore } from './chat'

export interface LlmProvider {
  id: string
  name: string
  model: string
  api_base: string
  api_key_env?: string
  api_key?: string
  enabled: boolean
  is_default: boolean
  key_mode: string
  temperature: number
  max_tokens: number
  /* 上下文窗口(tokens):聊天侧实际使用值（读数条分母），不得超过 max_context_window */
  context_window?: number
  /* 模型硬上限（管理端只读展示；压缩阈值参考它） */
  max_context_window?: number
  /* 供应商预设 id（custom / zhipu / kimi / minimax / deepseek / tencent-tokenhub-sg） */
  vendor?: string
  /* 协议：openai = 自动补全 /chat/completions；raw = 允许直接填完整地址 */
  protocol?: 'openai' | 'raw'
  /* 思考模式开关（单一事实来源） */
  thinking_mode?: boolean
  capabilities?: { tools?: boolean; image_input?: boolean; thinking?: boolean }
  params?: {
    top_p?: number
    presence_penalty?: number
    frequency_penalty?: number
    reasoning_effort?: string
    seed?: number | null
  }
}

/** 供应商预设（GET /config/llm/vendors） */
export interface LlmVendor {
  id: string
  name: string
  api_base: string
  protocol: 'openai' | 'raw'
  default_models: string[]
  default_capabilities: { tools?: boolean; image_input?: boolean; thinking?: boolean }
  default_max_context: number
  supports_model_discovery?: boolean
  note?: string
}

/** 测试连接结果 */
export interface LlmTestResult {
  ok: boolean
  latency_ms: number
  status: number
  method: string
  detail: string
  models?: string[]
}

/** 运行时参数补丁(模型选择器内联配置用) */
export interface ProviderRuntimePatch {
  context_window?: number
  reasoning_effort?: string
}

/** 能力目录（配置中心与输入框共用）：Skill / MCP / 模板 / 引用源 */
export interface SkillCapability {
  kind: 'skill'
  id: string
  name: string
  description: string
  icon?: string
  enabled: boolean
  modes: string[]
  runnable: boolean
  params?: Record<string, unknown>
}

export interface McpCapability {
  kind: 'mcp'
  id: string
  name: string
  description: string
  enabled: boolean
  transport: string
  modes: string[]
}

export interface InputTemplateSlot {
  key: string
  label: string
  placeholder?: string
  required?: boolean
  default?: string
  options?: string[]
  multiline?: boolean
}

export interface InputTemplate {
  id: string
  name: string
  icon?: string
  description?: string
  template: string
  slots: InputTemplateSlot[]
}

/** 插件子代理（@Agent 数据源） */
export interface AgentCapability {
  kind: 'agent'
  id: string
  name: string
  description: string
  plugin?: string
  user_enabled?: boolean
}

/** 斜杠命令（内置 + 插件） */
export interface CommandCapability {
  id: string
  name: string
  description: string
  plugin?: string
  template?: string
}

export interface Capabilities {
  skills: SkillCapability[]
  mcp_servers: McpCapability[]
  templates: InputTemplate[]
  reference_sources: { type: string; label: string; hint: string }[]
  agents?: AgentCapability[]
  commands?: CommandCapability[]
}

interface ConfigStore {
  providers: LlmProvider[]
  modeDefaults: Record<string, string>
  loaded: boolean
  capabilities: Capabilities | null
  /** 供应商预设（模型配置弹窗下拉） */
  vendors: LlmVendor[]
  loadCapabilities: (mode?: string) => Promise<void>
  loadVendors: () => Promise<void>
  /** 测试连接（保存前验证 Key/地址/模型） */
  testConnection: (payload: {
    api_base: string
    api_key?: string
    api_key_env?: string
    key_mode?: string
    model: string
    protocol?: string
  }) => Promise<LlmTestResult>
  loadProviders: () => Promise<void>
  /** 当前所选模型是否具备思考能力(供前端「思考模式」开关禁用判断) */
  syncThinkingMode: (modelId: string) => void
  /** 更新 provider 的上下文窗口 / 思考强度(写入 llm_providers.json) */
  updateProviderRuntime: (id: string, patch: ProviderRuntimePatch) => Promise<void>
}

export const useConfigStore = create<ConfigStore>((set, get) => ({
  providers: [],
  modeDefaults: {},
  loaded: false,
  capabilities: null,
  vendors: [],

  loadCapabilities: async (mode) => {
    try {
      const data = await api<Capabilities>(`/config/capabilities${mode ? `?mode=${encodeURIComponent(mode)}` : ''}`)
      set({ capabilities: data })
    } catch (e) {
      console.error('[config] 加载能力目录失败:', e)
    }
  },

  loadVendors: async () => {
    try {
      const data = await api<{ vendors: LlmVendor[] }>('/config/llm/vendors')
      set({ vendors: data.vendors || [] })
    } catch (e) {
      console.error('[config] 加载供应商预设失败:', e)
    }
  },

  testConnection: async (payload) => {
    return api<LlmTestResult>('/config/llm/test', {
      method: 'POST',
      body: {
        ...payload,
        key_mode: payload.key_mode || 'direct',
      },
    })
  },

  loadProviders: async () => {
    try {
      const data = await api<{ providers: LlmProvider[]; mode_defaults: Record<string, string> }>('/config/llm')
      /* 前端兜底归一化：旧配置缺 max_context_window/vendor 时不让界面出现「上限 —」 */
      const providers = (data.providers || []).map(normalizeProvider)
      set({ providers, modeDefaults: data.mode_defaults || {}, loaded: true })

      /* 加载后同步：实际窗口（clamp 到模型上限）+ 思考能力
         这样「修改 llm_providers.json → 页面重新拉取」后不会残留旧状态。

         ⚠️ 关键：若本地记住的模型已被停用/删除（如切到 agnes 后管理员停用），
         必须回落到默认/首个可用模型并写回 store——否则能力会从「已停用模型」
         派生，界面就出现「当前模型不具备深度思考能力」而实际可用模型是支持的
         （2026-10-24 实测）。 */
      const chat = useChatStore.getState()
      const enabled = providers.filter(p => p.enabled)
      const activeInUse = enabled.find(p => p.id === chat.model)
      const active = activeInUse
        || enabled.find(p => p.is_default)
        || enabled[0]
        || providers[0]
      if (active) {
        if (active.id !== chat.model) {
          chat.setModel(active.id)
          console.warn('[config] 已选模型不可用，自动切换为', active.id, active.model)
        }
        const window = clampContextWindow(active.context_window, active.max_context_window)
        chat.setContextWindow(window)
        useChatStore.setState({ thinkingCapable: deriveThinkingCapable(active) })
      }
    } catch (e) {
      console.error('[config] 加载模型列表失败:', e)
    }
  },

  syncThinkingMode: (modelId: string) => {
    const providers = get().providers
    const enabled = providers.filter(x => x.enabled)
    /* 只在「启用中的模型」里找：已停用/已删除的 id 不能决定能力，
       否则会出现「可用模型被误判为不支持思考」（2026-10-24） */
    const p = enabled.find(x => x.id === modelId)
      || enabled.find(x => x.is_default)
      || enabled[0]
    /* 单一派生入口（sdk/provider.ts）：显式 thinking_mode 为准，
       缺省视为支持——避免旧配置/手工改文件后误显示「不支持」 */
    useChatStore.setState({ thinkingCapable: deriveThinkingCapable(p) })
  },

  updateProviderRuntime: async (id, patch) => {
    const provider = get().providers.find(p => p.id === id)
    /* 聊天侧实际窗口不得超过模型硬上限（后端同样会 clamp，这里即时反馈） */
    const nextWindow = patch.context_window !== undefined
      ? clampContextWindow(patch.context_window, provider?.max_context_window)
      : undefined
    const body = { ...patch, ...(nextWindow !== undefined ? { context_window: nextWindow } : {}) }

    await api(`/config/llm/${encodeURIComponent(id)}/runtime`, { method: 'PATCH', body })

    set(s => ({
      providers: s.providers.map(p => {
        if (p.id !== id) return p
        const next: LlmProvider = { ...p }
        if (nextWindow !== undefined) next.context_window = nextWindow
        if (patch.reasoning_effort !== undefined) {
          next.params = { ...(p.params || {}), reasoning_effort: patch.reasoning_effort }
        }
        return next
      }),
    }))
    /* 上下文窗口变化后,读数条分母与占比同步重算(下一次对话生效) */
    if (nextWindow !== undefined && useChatStore.getState().model === id) {
      useChatStore.getState().setContextWindow(nextWindow)
    }
  },
}))
