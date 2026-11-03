/**
 * TurnNavigator.tsx —— 右侧「轮次光条」(2026-10-19,参考 dsh)
 *
 * 交互模型:
 * - 消息区是**完整连续的多轮列表**,不做任何过滤
 * - 光条 = 用户消息锚点索引;点击 = **平滑滚动定位**到对应用户消息
 * - 当前轮高亮由**滚动位置**决定(scroll spy),滚动/跳转时自动跟随
 * - 轮次超出高度时,光条自身可纵向滚动(自动保持当前项可见)
 *
 * 定位:由父级(Chat.tsx)渲染在消息区外层,**固定悬浮在右侧居中**,
 * 不随消息滚动。数据来源:消息列表中的 user 消息(历史/实时通用),
 * 悬停展示该轮提问。
 */
import { useEffect, useRef, useState } from 'react'
import { Tooltip } from 'antd'

export interface TurnAnchor {
  /** 锚点序号(按 user 消息出现顺序) */
  index: number
  /** 悬停展示的提问内容 */
  label: string
}

interface Props {
  anchors: TurnAnchor[]
  /** 当前高亮锚点(scroll spy 结果) */
  activeIndex: number
  /** 点击锚点:由父组件执行平滑滚动定位 */
  onSelect: (index: number) => void
}

export default function TurnNavigator({ anchors, activeIndex, onSelect }: Props) {
  const railRef = useRef<HTMLDivElement>(null)
  /** 悬停中的轮次(其他轮次悬停时做动态变化:变长 + 变亮 + 微光) */
  const [hovered, setHovered] = useState<number | null>(null)

  /* 当前项变化时,保证光条内可见(轮次多、光条可滚动时) */
  useEffect(() => {
    const rail = railRef.current
    if (!rail) return
    const child = rail.children[activeIndex] as HTMLElement | undefined
    if (!child) return
    const top = child.offsetTop
    const bottom = top + child.offsetHeight
    if (top < rail.scrollTop) rail.scrollTop = top - 8
    else if (bottom > rail.scrollTop + rail.clientHeight) {
      rail.scrollTop = bottom - rail.clientHeight + 8
    }
  }, [activeIndex])

  /* 单轮会话不需要导航 */
  if (anchors.length < 2) return null

  return (
    <div className="absolute right-3 top-1/2 -translate-y-1/2 z-20 flex flex-col items-center">
      <div
        ref={railRef}
        className="turn-rail flex flex-col items-center gap-[7px] py-1 overflow-y-auto"
        style={{ maxHeight: 'calc(100vh - 13rem)' }}
        role="tablist"
        aria-label="对话轮次导航"
      >
        {anchors.map(a => {
          const active = a.index === activeIndex
          const isHovered = hovered === a.index
          return (
            <Tooltip key={a.index} title={a.label} placement="left" mouseEnterDelay={0.2}>
              <button
                type="button"
                role="tab"
                aria-selected={active}
                aria-label={`跳转到第 ${a.index + 1} 轮:${a.label}`}
                onClick={() => onSelect(a.index)}
                onMouseEnter={() => setHovered(a.index)}
                onMouseLeave={() => setHovered(prev => (prev === a.index ? null : prev))}
                className="border-none bg-transparent p-0 cursor-pointer flex items-center justify-center flex-shrink-0"
              >
                <span
                  className="block rounded-full transition-all duration-200"
                  style={{
                    /* 当前轮 22px;其他轮悬停时 11 → 16px(动态变长) */
                    width: active ? (isHovered ? 26 : 22) : isHovered ? 16 : 11,
                    height: 3,
                    background: active
                      ? '#fafafa'
                      : isHovered
                        ? 'rgba(255,255,255,0.55)'
                        : 'rgba(255,255,255,0.22)',
                    boxShadow: active
                      ? '0 0 9px rgba(250,250,250,0.45)'
                      : isHovered
                        ? '0 0 7px rgba(255,255,255,0.28)'
                        : 'none',
                  }}
                />
              </button>
            </Tooltip>
          )
        })}
      </div>
    </div>
  )
}
