/**
 * ModeSwitcher.tsx —— 极简双模式切换(2026-10-19 精简)
 *
 * 背景:Harness 落地后,data/report/doc 走的是**同一个 Agent**,
 * 区别只在 SOP 片段与预算(report 80 步/600s,其余 40 步/300s)。
 * 因此不再需要四个"模式卡片",收敛为两个意图:
 *   - 分析(data):查数、统计、对比、趋势;文档问答也已并入——
 *     harness 工具集本就包含 search_knowledge(RAG)
 *   - 报告(report):长文研究报告(更大的步数/墙钟预算)
 *
 * 展示形式:行内分段按钮(无图标 + 无说明 + 无路由标签),对齐 DeepSeek
 * 「只有一个输入框」的极简感;task/doc 从 UI 移除(后端路由保留兼容)。
 */
import { useEffect } from 'react'
import { useChatStore } from '@/stores/chat'

const MODES = [
  { value: 'data', label: '分析' },
  { value: 'report', label: '报告' },
] as const

export default function ModeSwitcher() {
  const store = useChatStore()
  const current = MODES.some(m => m.value === store.mode) ? store.mode : 'data'

  /* 历史/旧值(doc、task)兜底回落到「分析」 */
  useEffect(() => {
    if (!MODES.some(m => m.value === store.mode)) store.setMode('data')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [store.mode])

  return (
    <div
      className="flex items-center h-8 p-0.5 rounded-full"
      style={{ background: 'rgba(255,255,255,0.04)' }}
      role="radiogroup"
      aria-label="回答模式"
    >
      {MODES.map(m => {
        const active = m.value === current
        return (
          <button
            key={m.value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => store.setMode(m.value)}
            className={`h-7 px-3 text-[12.5px] rounded-full border-none cursor-pointer transition-colors ${
              active
                ? 'text-[var(--text-1)]'
                : 'bg-transparent text-[var(--text-3)] hover:text-[var(--text-2)]'
            }`}
            style={active ? { background: 'rgba(255,255,255,0.10)' } : undefined}
          >
            {m.label}
          </button>
        )
      })}
    </div>
  )
}
