/**
 * LineSidebar —— 侧边导航指示线（改编自 React Bits `c/components/line-sidebar`）
 *
 * 原组件用鼠标与 item 中心的距离驱动 `--effect`（0→1），让指示线与文字
 * 随接近程度平滑变化。这里按本项目的导航结构改写：
 * - item 支持 icon / label / desc（原版仅纯文本）
 * - 指示线改为**左侧竖条**（原版是左侧横线刻度），更贴合侧边栏
 * - 保留单一 rAF 循环 + 指数平滑（帧率无关），无 CSS 过渡抖动
 * - 激活项恒定 `effect = 1`，与滚动/鼠标无关
 *
 * 性能：整个导航共用一个 rAF；静止后自动停止（不常驻）。
 */
import { useCallback, useEffect, useRef, type CSSProperties, type ReactNode } from 'react'

export interface LineSidebarItem {
  key: string
  label: string
  desc?: string
  icon?: ReactNode
}

interface Props {
  items: LineSidebarItem[]
  activeIndex: number
  onItemClick?: (index: number, item: LineSidebarItem) => void
  accentColor?: string
  textColor?: string
  proximityRadius?: number
  className?: string
}

const SMOOTHING_MS = 90

export default function LineSidebar({
  items,
  activeIndex,
  onItemClick,
  accentColor = 'var(--brand-light)',
  textColor = 'var(--text-2)',
  proximityRadius = 90,
  className = '',
}: Props) {
  const listRef = useRef<HTMLUListElement>(null)
  const itemRefs = useRef<(HTMLLIElement | null)[]>([])
  const targetsRef = useRef<number[]>([])
  const currentRef = useRef<number[]>([])
  const rafRef = useRef<number | null>(null)
  const lastRef = useRef(0)
  const activeRef = useRef(activeIndex)
  activeRef.current = activeIndex

  /* 单帧：把所有 item 的 --effect 向目标值指数逼近 */
  const runFrame = useCallback((now: number) => {
    const dt = Math.min((now - lastRef.current) / 1000, 0.05)
    lastRef.current = now
    const tau = SMOOTHING_MS / 1000
    const k = 1 - Math.exp(-dt / tau)

    let moving = false
    const nodes = itemRefs.current
    for (let i = 0; i < nodes.length; i += 1) {
      const el = nodes[i]
      if (!el) continue
      const target = Math.max(targetsRef.current[i] || 0, activeRef.current === i ? 1 : 0)
      const cur = currentRef.current[i] || 0
      const next = cur + (target - cur) * k
      const settled = Math.abs(target - next) < 0.0015
      const value = settled ? target : next
      currentRef.current[i] = value
      el.style.setProperty('--effect', value.toFixed(4))
      if (!settled) moving = true
    }
    rafRef.current = moving ? requestAnimationFrame(runFrame) : null
  }, [])

  const startLoop = useCallback(() => {
    if (rafRef.current != null) cancelAnimationFrame(rafRef.current)
    lastRef.current = performance.now()
    rafRef.current = requestAnimationFrame(runFrame)
  }, [runFrame])

  const handlePointerMove = useCallback(
    (e: React.PointerEvent<HTMLUListElement>) => {
      const list = listRef.current
      if (!list) return
      const rect = list.getBoundingClientRect()
      const y = e.clientY - rect.top
      const nodes = itemRefs.current
      for (let i = 0; i < nodes.length; i += 1) {
        const el = nodes[i]
        if (!el) continue
        const center = el.offsetTop + el.offsetHeight / 2
        const distance = Math.abs(y - center)
        const p = Math.max(0, 1 - distance / proximityRadius)
        targetsRef.current[i] = p * p * (3 - 2 * p) /* smoothstep */
      }
      startLoop()
    },
    [proximityRadius, startLoop],
  )

  const handlePointerLeave = useCallback(() => {
    targetsRef.current = targetsRef.current.map(() => 0)
    startLoop()
  }, [startLoop])

  useEffect(() => {
    startLoop()
  }, [activeIndex, startLoop])

  useEffect(
    () => () => {
      if (rafRef.current != null) cancelAnimationFrame(rafRef.current)
      rafRef.current = null
    },
    [],
  )

  return (
    <nav className={`relative ${className}`}>
      <ul
        ref={listRef}
        onPointerMove={handlePointerMove}
        onPointerLeave={handlePointerLeave}
        className="m-0 p-0 list-none flex flex-col gap-0.5"
      >
        {items.map((item, index) => {
          const active = activeIndex === index
          return (
            <li
              key={item.key}
              ref={el => {
                itemRefs.current[index] = el
              }}
              aria-current={active ? 'page' : undefined}
              onClick={() => onItemClick?.(index, item)}
              onKeyDown={e => {
                if (e.key === 'Enter' || e.key === ' ') onItemClick?.(index, item)
              }}
              role="button"
              tabIndex={0}
              className="relative cursor-pointer rounded-lg px-3 py-2.5 outline-none transition-colors focus-visible:ring-2 focus-visible:ring-brand/50"
              style={
                {
                  '--effect': active ? 1 : 0,
                  background: active ? 'rgba(139,111,255,0.10)' : 'transparent',
                } as CSSProperties
              }
            >
              {/* 左侧指示条:高度与亮度随 --effect 变化 */}
              <span
                aria-hidden
                className="absolute left-0 top-1/2 -translate-y-1/2 rounded-full"
                style={{
                  width: 2,
                  height: `calc(8px + var(--effect) * 20px)`,
                  background: accentColor,
                  opacity: `calc(0.12 + var(--effect) * 0.88)`,
                  boxShadow: `0 0 calc(var(--effect) * 8px) ${accentColor}`,
                }}
              />
              <div
                className="flex items-start gap-2"
                style={{
                  transform: `translateX(calc(var(--effect) * 3px))`,
                  color: `color-mix(in srgb, ${accentColor} calc(var(--effect) * 55%), ${textColor})`,
                }}
              >
                {item.icon && <span className="mt-[1px] flex-shrink-0">{item.icon}</span>}
                <span className="min-w-0">
                  <span className="block text-[13px] leading-tight">{item.label}</span>
                  {item.desc && (
                    <span className="block text-[10.5px] text-[var(--text-3)] mt-1 truncate">
                      {item.desc}
                    </span>
                  )}
                </span>
              </div>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
