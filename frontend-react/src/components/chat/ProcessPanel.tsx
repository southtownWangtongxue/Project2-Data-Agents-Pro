/**
 * ProcessPanel.tsx —— 「思考链」折叠容器(思考 + 工具调用 + SQL/结果)
 *
 * 设计目标(2026-10-19,参考 antdx x-markdown chat-enhancement):
 * - 一次回复的全部**过程**收敛到一个可折叠面板:思考段落、工具调用(含入参)、
 *   工具结果(SQL / 结果表 / 文本),不再以独立气泡散落在消息流里;
 * - 运行中自动展开、逐条追加;完成后自动折叠(用户手动切换优先);
 * - 折叠态只显示一行摘要(思考次数 / 工具个数),把版面留给最终回答。
 *
 * 与旧 StepChain 的区别:不再按 todo 步骤分组——模型没建 todo 时过程也能完整
 * 呈现;顺序即真实发生顺序(思考 → 调用 → 结果 → 再思考 …)。
 */
import { useEffect, useMemo, useState } from 'react'
import Icon from '@/components/bits/Icon'
import Markdown from '@/components/bits/Markdown'
import type { Msg } from '@/sdk/protocol'
import SQLCard from './SQLCard'
import ResultTable from './ResultTable'

interface Props {
  messages: Msg[]
  /** 是否仍在生成(自动展开 + 头部动效) */
  running: boolean
}

/** 工具入参摘要:压成单行,过长截断 */
function argsSummary(raw: unknown): string {
  if (!raw) return ''
  const text = typeof raw === 'string' ? raw : JSON.stringify(raw)
  const flat = text.replace(/\s+/g, ' ').trim()
  return flat.length > 120 ? `${flat.slice(0, 120)}…` : flat
}

/** 单条工具调用行(可展开查看入参与结果) */
function ToolRow({ msg }: { msg: Msg }) {
  const [open, setOpen] = useState(false)
  const done = msg.toolPhase === 'done'
  const args = argsSummary(msg.toolMeta?.args)
  const result = String(msg.toolMeta?.result ?? '')
  const name = msg.toolName || 'tool'

  return (
    <div className="rounded-lg transition-colors hover:bg-white/[0.025]">
      <button
        type="button"
        onClick={() => setOpen(v => !v)}
        className="w-full flex items-start gap-2 px-1.5 py-1 text-left border-none bg-transparent cursor-pointer"
      >
        <span className="flex-shrink-0 mt-[3px]">
          {done ? (
            <Icon name="check" size={12} color="var(--success)" />
          ) : (
            <Icon name="loader" size={12} className="animate-spin" color="var(--brand-light)" />
          )}
        </span>
        <span className="flex-1 min-w-0">
          <span className="mono text-[12px] text-[var(--text-1)]">{name}</span>
          {args && (
            <span className="mono text-[11.5px] text-[var(--text-3)] ml-2 break-all">{args}</span>
          )}
        </span>
        <Icon
          name="arrowDown"
          size={11}
          className={`flex-shrink-0 mt-1 text-[var(--text-3)] transition-transform ${open ? 'rotate-180' : ''}`}
        />
      </button>

      {open && (
        <div className="px-1.5 pb-2 space-y-1.5">
          {msg.toolMeta?.args !== undefined && (
            <div>
              <div className="text-[10.5px] uppercase tracking-wider text-[var(--text-3)] mb-1">入参</div>
              <pre
                className="m-0 p-2 rounded-md text-[11.5px] leading-relaxed overflow-x-auto mono whitespace-pre-wrap break-all"
                style={{ background: 'var(--code-bg)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
              >
                {typeof msg.toolMeta.args === 'string'
                  ? msg.toolMeta.args
                  : JSON.stringify(msg.toolMeta.args, null, 2)}
              </pre>
            </div>
          )}
          {result && (
            <div>
              <div className="text-[10.5px] uppercase tracking-wider text-[var(--text-3)] mb-1">返回</div>
              <pre
                className="m-0 p-2 rounded-md text-[11.5px] leading-relaxed overflow-x-auto mono whitespace-pre-wrap break-all max-h-[220px]"
                style={{ background: 'var(--code-bg)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
              >
                {result}
              </pre>
            </div>
          )}
          {!result && done && <div className="text-[11.5px] text-[var(--text-3)]">无返回内容</div>}
        </div>
      )}
    </div>
  )
}

export default function ProcessPanel({ messages, running }: Props) {
  const [autoCollapsed, setAutoCollapsed] = useState(false)
  const [userExpanded, setUserExpanded] = useState<boolean | null>(null)

  useEffect(() => {
    if (running) {
      setAutoCollapsed(false)
      return undefined
    }
    const timer = setTimeout(() => setAutoCollapsed(true), 800)
    return () => clearTimeout(timer)
  }, [running])

  const expanded = running ? true : userExpanded !== null ? userExpanded : !autoCollapsed

  const stats = useMemo(() => {
    const think = messages.filter(m => m.kind === 'reasoning' || m.kind === 'thinking').length
    const tools = messages.filter(m => m.kind === 'tool').length
    return { think, tools }
  }, [messages])

  const summary = running
    ? `思考与工具调用中…${stats.tools > 0 ? ` · 已调用 ${stats.tools} 个工具` : ''}`
    : `思考与工具调用 · ${stats.think} 段思考 · ${stats.tools} 个工具`

  return (
    <div
      className="w-full rounded-xl overflow-hidden"
      style={{ background: 'rgba(255,255,255,0.018)', border: '1px solid var(--border)' }}
    >
      {/* 头部:点击折叠/展开 */}
      <button
        type="button"
        onClick={() => setUserExpanded(!expanded)}
        className="w-full flex items-center gap-2 px-3 py-2 border-none bg-transparent cursor-pointer text-left transition-colors hover:bg-white/[0.03]"
        aria-expanded={expanded}
      >
        <span className="flex-shrink-0">
          <Icon
            name={running ? 'loader' : 'brain'}
            size={13}
            className={running ? 'animate-spin' : ''}
            color={running ? 'var(--brand-light)' : 'var(--text-3)'}
          />
        </span>
        <span
          className={`flex-1 min-w-0 truncate text-[12.5px] ${running ? 'dt-shimmer' : 'text-[var(--text-2)]'}`}
        >
          {summary}
        </span>
        <Icon
          name="arrowDown"
          size={12}
          className={`flex-shrink-0 text-[var(--text-3)] transition-transform ${expanded ? 'rotate-180' : ''}`}
        />
      </button>

      {/* 过程时间线:思考段落 / 工具调用 / SQL / 结果表 */}
      {expanded && (
        <div className="px-2.5 pb-2.5 space-y-1">
          {messages.map(m => {
            if (m.kind === 'reasoning' || m.kind === 'thinking') {
              if (!(m.content || '').trim()) return null
              return (
                <div key={m.id} className="dt-trace dt-step py-0.5">
                  <div className="text-[10.5px] uppercase tracking-wider text-[var(--text-3)] mb-0.5">
                    {m.kind === 'thinking' ? `节点思考${m.agent ? ` · ${m.agent}` : ''}` : '思考'}
                  </div>
                  <div className="text-[12.5px] leading-relaxed text-[var(--text-2)]">
                    <Markdown content={m.content || ''} />
                  </div>
                </div>
              )
            }
            if (m.kind === 'tool') return <ToolRow key={m.id} msg={m} />
            if (m.kind === 'sql') {
              return (
                <div key={m.id} className="pt-1">
                  <SQLCard msg={m} />
                </div>
              )
            }
            if (m.kind === 'result') {
              return (
                <div key={m.id} className="pt-1">
                  <ResultTable msg={m} />
                </div>
              )
            }
            return null
          })}
        </div>
      )}
    </div>
  )
}
