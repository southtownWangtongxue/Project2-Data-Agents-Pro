/**
 * ModelSelector.tsx —— 模型选择器(胶囊触发器 + 运行时参数内联配置)
 *
 * 2026-10-18 增强(参考 dsh 模型菜单):
 * - 每个模型行提供「参数」按钮,内联展开两项配置:
 *   · 上下文长度(256K / 512K / 1M / 2M,或自定义)—— 同时是
 *     读数条「上下文已用」的分母(与配置中心 /admin/llm 双向同步)
 *   · 思考强度(默认 / low / high / max)—— 写入 provider.params.reasoning_effort
 * - 保存走 PATCH /config/llm/{id}/runtime(只改这两项,不回传 api_key)
 */
import { useEffect, useRef, useState } from 'react'
import { Popover } from 'antd'
import Icon from '@/components/bits/Icon'
import { useConfigStore, type LlmProvider } from '@/stores/config'
import { useChatStore } from '@/stores/chat'
import { clampContextWindow } from '@/sdk/provider'

/** 常用上下文长度预设（2026-10-22：主流模型普遍 1M，默认档改 1M） */
const WINDOW_PRESETS = [
  { label: '256K', value: 256_000 },
  { label: '512K', value: 512_000 },
  { label: '1M', value: 1_000_000 },
  { label: '2M', value: 2_000_000 },
]

/** 思考强度预设(空 = 跟随模型默认) */
const EFFORT_PRESETS = [
  { label: '默认', value: '' },
  { label: 'Low', value: 'low' },
  { label: 'High', value: 'high' },
  { label: 'Max', value: 'max' },
]

function fmtWindow(v?: number): string {
  const n = v || 0
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n % 1_000_000 ? 1 : 0)}M`
  return `${Math.round(n / 1000)}K`
}

/**
 * 单模型的运行时参数面板(侧悬浮 Popover 内容):上下文长度 + 思考强度。
 * 2026-10-19:由「行内展开」改为「左/右侧悬浮」——悬浮模型行即弹出,
 * 不占列表空间;无右侧空间时 antd 自动翻转/平移(等效左侧)。
 */
function RuntimePanel({ provider, isCurrent }: { provider: LlmProvider; isCurrent: boolean }) {
  const config = useConfigStore()
  const chat = useChatStore()
  const [custom, setCustom] = useState('')
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState('')
  /* 模型硬上限（管理端只读）；聊天侧实际窗口不得超过它 */
  const maxWindow = provider.max_context_window || provider.context_window || 1_000_000
  const window = clampContextWindow(provider.context_window, maxWindow)
  const effort = provider.params?.reasoning_effort || ''

  const save = async (patch: { context_window?: number; reasoning_effort?: string }) => {
    setSaving(true)
    setErr('')
    try {
      await config.updateProviderRuntime(provider.id, patch)
      /* 当前模型的上下文窗口变化 → 读数条分母联动(即时反馈) */
      if (patch.context_window && isCurrent) {
        chat.setContextWindow(patch.context_window)
      }
    } catch (e) {
      setErr((e as Error).message || '保存失败')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="w-[300px] space-y-3" onClick={e => e.stopPropagation()}>
      {/* 头部:模型名(说明这是哪个模型的参数) */}
      <div className="flex items-center justify-between gap-2">
        <span className="mono text-[11px] text-[var(--text-3)] truncate">{provider.model}</span>
        {isCurrent && (
          <span className="text-[10px] px-1.5 py-0.5 rounded bg-brand/15 text-brand-light mono flex-shrink-0">当前</span>
        )}
      </div>

      {/* 上下文长度 */}
      <div>
        <div className="flex items-center justify-between mb-1.5">
          <span className="text-[12px] text-[var(--text-2)]">上下文长度</span>
          <span className="text-[11.5px] mono text-[var(--text-2)]">
            {fmtWindow(window)} <span className="text-[var(--text-3)]">/ 上限 {fmtWindow(maxWindow)}</span>
          </span>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {WINDOW_PRESETS.map(p => {
            const active = window === p.value
            const over = p.value > maxWindow
            return (
              <button
                key={p.value}
                type="button"
                disabled={saving || over}
                title={over ? `超过模型上限 ${fmtWindow(maxWindow)}` : undefined}
                onClick={() => save({ context_window: p.value })}
                className="px-2 py-1 rounded-md text-[12px] mono border-none transition-colors disabled:opacity-35 disabled:cursor-not-allowed cursor-pointer"
                style={{
                  background: active ? 'rgba(109,94,246,0.22)' : 'rgba(255,255,255,0.05)',
                  color: active ? 'var(--brand-light)' : 'var(--text-2)',
                }}
              >
                {p.label}
              </button>
            )
          })}
          <span className="flex items-center gap-1">
            <input
              value={custom}
              onChange={e => setCustom(e.target.value.replace(/[^\d]/g, ''))}
              placeholder="自定义"
              className="w-[64px] px-1.5 py-1 rounded-md text-[12px] mono bg-transparent outline-none"
              style={{ border: '1px solid var(--border)', color: 'var(--text-1)' }}
            />
            <button
              type="button"
              disabled={saving || !custom}
              onClick={() => save({ context_window: Number(custom) })}
              className="px-1.5 py-1 rounded-md text-[12px] bg-transparent cursor-pointer disabled:opacity-40"
              style={{ border: '1px solid var(--border)', color: 'var(--text-2)' }}
            >
              设置
            </button>
          </span>
        </div>
      </div>

      {/* 思考强度 */}
      <div>
        <div className="flex items-center justify-between mb-1.5">
          <span className="text-[12px] text-[var(--text-2)]">思考强度</span>
          <span className="text-[12px] mono text-[var(--text-1)]">{effort || '默认'}</span>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {EFFORT_PRESETS.map(p => {
            const active = effort === p.value
            return (
              <button
                key={p.value || 'default'}
                type="button"
                disabled={saving}
                onClick={() => save({ reasoning_effort: p.value })}
                className="px-2 py-1 rounded-md text-[12px] cursor-pointer border-none transition-colors disabled:opacity-50"
                style={{
                  background: active ? 'rgba(109,94,246,0.22)' : 'rgba(255,255,255,0.05)',
                  color: active ? 'var(--brand-light)' : 'var(--text-2)',
                }}
              >
                {p.label}
              </button>
            )
          })}
        </div>
      </div>

      {err && <div className="text-[11.5px]" style={{ color: 'var(--danger)' }}>{err}</div>}
      {saving && <div className="text-[11.5px] text-[var(--text-3)]">保存中…</div>}
    </div>
  )
}

export default function ModelSelector() {
  const config = useConfigStore()
  const chat = useChatStore()
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!config.loaded) config.loadProviders()
  }, [config.loaded])

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('click', onClick)
    return () => document.removeEventListener('click', onClick)
  }, [])

  const enabled = config.providers.filter(p => p.enabled)
  const current = enabled.find(p => p.id === chat.model) || enabled[0]
  /* 模型选择器只展示模型名：思考能力由「深度思考」开关表达，避免重复 */
  const display = current ? current.name : '选择模型'

  const select = (id: string) => {
    chat.setModel(id)
    config.syncThinkingMode(id)
    const p = enabled.find(x => x.id === id)
    /* 实际窗口不得超过模型上限（管理端只读展示的上限） */
    if (p) chat.setContextWindow(clampContextWindow(p.context_window, p.max_context_window))
    setOpen(false)
  }

  /** 打开菜单前刷新一次模型配置：手工改 llm_providers.json 后立即生效 */
  const toggleOpen = () => {
    const next = !open
    setOpen(next)
    if (next) {
      config.loadProviders().then(() => {
        const current = useChatStore.getState().model
        if (current) config.syncThinkingMode(current)
      })
    }
  }

  return (
    <div className="relative" ref={ref}>
      {/* dsh 参考:胶囊触发器,无边框,hover 仅背景变化 */}
      <button
        type="button"
        onClick={toggleOpen}
        className={`flex items-center gap-1.5 h-8 px-3 text-[13.5px] rounded-full border-none cursor-pointer transition-colors ${
          open
            ? 'bg-white/[0.08] text-[var(--text-1)]'
            : 'bg-transparent text-[var(--text-2)] hover:bg-white/[0.05] hover:text-[var(--text-1)]'
        }`}
      >
        <span className="mono max-w-[170px] truncate">{display}</span>
        <Icon name="arrowDown" size={13} className={`text-[var(--text-3)] transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div
          className="absolute bottom-[calc(100%+8px)] left-0 w-[340px] z-50 rounded-xl p-1.5 shadow-2xl max-h-[70vh] overflow-y-auto"
          style={{ background: 'var(--cockpit-700)', border: '1px solid var(--border)' }}
        >
          <div className="px-3 py-1.5 text-[12px] font-semibold text-[var(--text-3)] tracking-wider uppercase">模型({enabled.length})</div>
          {enabled.map(p => (
            /* 2026-10-19:参数面板改为侧悬浮(悬浮模型行即弹出,无按钮);
               右侧空间不足时 antd 自动翻转/平移 → 等效左侧悬浮 */
            <Popover
              key={p.id}
              content={<RuntimePanel provider={p} isCurrent={current?.id === p.id} />}
              trigger="hover"
              placement="right"
              arrow={false}
              mouseEnterDelay={0.12}
              mouseLeaveDelay={0.2}
              overlayClassName="model-runtime-popover"
            >
              <div
                role="button"
                tabIndex={0}
                onClick={() => select(p.id)}
                onKeyDown={e => { if (e.key === 'Enter') select(p.id) }}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-left cursor-pointer transition-colors ${
                  current?.id === p.id ? 'bg-white/[0.07]' : 'hover:bg-white/[0.05]'
                }`}
              >
                <div className="flex-1 min-w-0">
                  <div className="text-[14px] text-[var(--text-1)] font-medium truncate">{p.name}</div>
                  <div className="text-[12px] text-[var(--text-3)] mono truncate">
                    {p.model} · {fmtWindow(p.context_window)}
                  </div>
                </div>
                {current?.id === p.id && <Icon name="check" size={15} color="var(--brand-light)" />}
              </div>
            </Popover>
          ))}
        </div>
      )}
    </div>
  )
}
