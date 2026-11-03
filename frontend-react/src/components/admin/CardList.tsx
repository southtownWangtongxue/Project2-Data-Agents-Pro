/**
 * CardList —— 配置中心统一卡片列表（2026-10-22）
 *
 * 替代此前基于虚拟列表的 `AnimatedList`：后者用 `maxHeight` 计算可视区，
 * 传 `none` 时容器高度塌陷，只渲染首项（模型列表只显示一条的真实原因）。
 *
 * 这里用最朴素的全量渲染 + CSS stagger：
 * - 行数 < 100 时无性能问题（配置项本身不会很多）；
 * - 动画只改 transform/opacity，`animation-delay` 逐项递增；
 * - `prefers-reduced-motion` 下由全局 `.rise-in` 规则关闭动画。
 */
import type { ReactNode } from 'react'

interface Props<T> {
  items: T[]
  getKey: (item: T) => string
  renderItem: (item: T, index: number) => ReactNode
  /** 空态（默认给一句通用文案） */
  empty?: ReactNode
  className?: string
  /** 每项延迟步长（ms），默认 30 */
  stagger?: number
  /** 宽屏多列（模型卡片默认 2 列，≥1280px 生效） */
  columns?: 1 | 2
}

export default function CardList<T>({
  items,
  getKey,
  renderItem,
  empty,
  className = '',
  stagger = 30,
  columns = 1,
}: Props<T>) {
  if (items.length === 0) {
    return (
      <div
        className="rounded-xl flex flex-col items-center justify-center py-14 gap-2"
        style={{ border: '1px dashed var(--border)', background: 'rgba(255,255,255,0.012)' }}
      >
        {empty ?? <span className="text-[12.5px] text-[var(--text-3)]">暂无数据</span>}
      </div>
    )
  }

  return (
    <div className={`grid gap-2 ${columns === 2 ? 'grid-cols-1 xl:grid-cols-2' : 'grid-cols-1'} ${className}`}>
      {items.map((item, index) => (
        <div
          key={getKey(item)}
          className="rise-in config-row"
          style={{ animationDelay: `${Math.min(index, 16) * stagger}ms` }}
        >
          {renderItem(item, index)}
        </div>
      ))}
    </div>
  )
}
