/**
 * MessageList.tsx —— 消息列表(antdx Bubble.List)
 *
 * 对齐官方独立式样板间:
 * - 容器 max-width 940 居中,间距交给 Bubble.List,内容超长自动滚动
 * - role 配置:user = placement end / filled / corner;ai = placement start
 * - 领域块(步骤链、SQL 卡、结果表、图表、审批卡…)以 borderless item 承载,
 *   视觉完全由各卡片自管,List 只负责节奏
 *
 * 2026-10-19:多轮定位的悬浮 UI(横向轮次光条 / 回到底部)由父级 Chat.tsx
 * 渲染(挂在消息区外层,不随消息滚动);本组件只负责:
 * - 承载滚动容器(ref 由父级传入)
 * - 给 user 消息挂锚点 ref(anchorRefs)
 * - scroll spy:滚动时上报「当前轮 + 是否贴底」(onMetaChange)
 */
import { useCallback, useEffect, useMemo, useRef } from 'react'
import type { RefObject } from 'react'
import { Bubble, type BubbleItemType, type BubbleListProps } from '@ant-design/x'
import { useChatStore } from '@/stores/chat'
import { buildBlocks } from '@/sdk/blocks'
import MessageItem from './MessageItem'
import ProcessPanel from './ProcessPanel'
import type { TurnAnchor } from './TurnNavigator'

const roleConfig: BubbleListProps['role'] = {
  user: { placement: 'end', variant: 'filled', shape: 'corner' },
  ai: { placement: 'start', variant: 'borderless' },
}

/* AI 侧语义化样式:block 级内容(表格/图表/SQL/工具卡)撑满气泡宽度,
   修复 borderless 气泡按内容收缩导致表格被挤成窄列(2026-10 渲染修复) */
const AI_FILL_STYLES: BubbleItemType['styles'] = {
  root: { display: 'block', width: '100%' },
  content: { width: '100%', maxWidth: '100%' },
}

/** 距底部多少 px 内视为「已在底部」 */
const BOTTOM_EPSILON = 48

interface Props {
  /** 滚动容器 ref(父级持有,用于锚点定位与回底) */
  scrollRef: RefObject<HTMLDivElement>
  /** user 消息锚点集合(序号 → DOM) */
  anchorRefs: RefObject<Map<number, HTMLElement>>
  /** 轮次锚点列表变化(父级渲染光条) */
  onAnchorsChange: (anchors: TurnAnchor[]) => void
  /** scroll spy 结果:当前轮索引 + 是否贴底 */
  onMetaChange: (meta: { activeIndex: number; atBottom: boolean }) => void
}

export default function MessageList({
  scrollRef,
  anchorRefs,
  onAnchorsChange,
  onMetaChange,
}: Props) {
  const store = useChatStore()
  const { messages, steps } = store.chat
  /** 内容层 ref(ResizeObserver 观察它 → 流式增长时贴底) */
  const contentRef = useRef<HTMLDivElement>(null)

  /* 渲染块编排:过程类消息聚合为 process 块(见 sdk/blocks.ts) */
  const blocks = useMemo(() => buildBlocks(messages), [messages])
  /** 最后一个 process 块 key:只有它可能是「正在生成」的思考链 */
  const lastProcessKey = useMemo(() => {
    for (let i = blocks.length - 1; i >= 0; i -= 1) {
      if (blocks[i].kind === 'process') return blocks[i].key
    }
    return ''
  }, [blocks])

  /* ── 轮次锚点:user 消息即节点(历史/实时通用) ── */
  const anchors: TurnAnchor[] = useMemo(() => {
    const out: TurnAnchor[] = []
    let seq = -1
    for (const m of messages) {
      if (m.role !== 'user') continue
      seq += 1
      out.push({ index: seq, label: (m.content || '').trim() || `第 ${seq + 1} 轮` })
    }
    return out
  }, [messages])

  /* 回调保持最新引用,避免 effect 重挂 */
  const metaRef = useRef(onMetaChange)
  metaRef.current = onMetaChange
  const anchorsRef = useRef(onAnchorsChange)
  anchorsRef.current = onAnchorsChange

  /* 锚点列表变化 → 上报父级 */
  useEffect(() => {
    anchorsRef.current(anchors)
  }, [anchors])

  /* ── scroll spy + 贴底维持 ──
     注意:贴底(流式时保持底部)**只能**在内容尺寸变化时执行,
     绝不能在 scroll 事件里强制 scrollTop——否则会把「点击光条的
     平滑跳转」顶回底部(2026-10-19 实测:点击后高亮不跟随切换)。

     spy 判定:**离视口中心最近的锚点** = 当前轮。
     固定阈值线(如顶部 110px / 40% 线)在「一问一答」式短轮次里会误判
     ——两轮都完整可见时,靠下的那轮才是用户正在看的;距离中心最近
     的语义在长轮次(锚点在中心上方)与短轮次(锚点贴近中心)都成立。 */
  useEffect(() => {
    const el = scrollRef.current
    const content = contentRef.current
    if (!el || !content) return undefined

    const spy = () => {
      const rect = el.getBoundingClientRect()
      const center = rect.top + rect.height / 2
      let active = 0
      let best = Infinity
      anchorRefs.current?.forEach((node, idx) => {
        if (!node.isConnected) return   /* 跳过已卸载的残留节点 */
        const d = Math.abs(node.getBoundingClientRect().top - center)
        if (d < best) { best = d; active = idx }   /* 严格小于:并列保留更早轮次 */
      })
      return active
    }
    const isBottom = () => el.scrollHeight - el.scrollTop - el.clientHeight <= BOTTOM_EPSILON

    /* scroll 事件:只上报状态,不干预滚动位置 */
    const onScroll = () => {
      metaRef.current({ activeIndex: spy(), atBottom: isBottom() })
    }
    /* 内容尺寸变化(流式 token / 新轮次):贴底则跟随,并刷新 spy */
    const onResize = () => {
      if (isBottom()) el.scrollTop = el.scrollHeight
      metaRef.current({ activeIndex: spy(), atBottom: isBottom() })
    }

    el.addEventListener('scroll', onScroll, { passive: true })
    const ro = new ResizeObserver(onResize)
    ro.observe(content)   /* 观察内容层(容器高度固定,观察它不会触发) */
    onResize()
    return () => {
      el.removeEventListener('scroll', onScroll)
      ro.disconnect()
    }
  }, [scrollRef, anchorRefs])

  /* 消息集变化(切换会话/新轮次)也刷新一次 spy,避免 RO 未触发时高亮滞后 */
  const refreshSpy = useCallback(() => {
    const el = scrollRef.current
    if (!el) return
    const rect = el.getBoundingClientRect()
    const center = rect.top + rect.height / 2
    let active = 0
    let best = Infinity
    anchorRefs.current?.forEach((node, idx) => {
      if (!node.isConnected) return
      const d = Math.abs(node.getBoundingClientRect().top - center)
      if (d < best) { best = d; active = idx }
    })
    metaRef.current({
      activeIndex: active,
      atBottom: el.scrollHeight - el.scrollTop - el.clientHeight <= BOTTOM_EPSILON,
    })
  }, [scrollRef, anchorRefs])
  useEffect(() => { refreshSpy() }, [messages.length, refreshSpy])

  /* ── 渲染项:user 消息包一层锚点容器(挂 ref) ── */
  let userSeq = -1
  const items: BubbleItemType[] = blocks.map(b => {
    if (b.kind === 'msg' && b.role === 'user') {
      userSeq += 1
      const idx = userSeq
      return {
        key: b.key,
        role: 'user',
        content: (
          <div
            ref={node => {
              if (!anchorRefs.current) return
              if (node) anchorRefs.current.set(idx, node)
              else anchorRefs.current.delete(idx)
            }}
            className="w-full"
          >
            {b.msg.content || ''}
          </div>
        ),
      }
    }
    if (b.kind === 'process') {
      /* 过程类消息(思考/工具/SQL/结果)统一进折叠的「思考链」面板 */
      return {
        key: b.key,
        role: 'ai',
        variant: 'borderless',
        content: <ProcessPanel messages={b.messages} running={store.isGenerating && b.key === lastProcessKey} />,
        styles: AI_FILL_STYLES,
      }
    }
    return { key: b.key, role: 'ai', variant: 'borderless', content: <MessageItem msg={b.msg} />, styles: AI_FILL_STYLES }
  })

  return (
    <div ref={scrollRef} className="chat-scroll-container flex-1 min-h-0 w-full overflow-y-auto px-4 py-4">
      <div ref={contentRef} className="mx-auto w-full" style={{ maxWidth: 940 }}>
        <Bubble.List items={items} role={roleConfig} />
      </div>
    </div>
  )
}
