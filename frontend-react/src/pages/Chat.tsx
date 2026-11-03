/**
 * pages/Chat.tsx —— 对话工作台
 *
 * 布局对齐 Ant Design X 官方「独立式」样板间:
 *   layout(100vh flex) → side(280px) → chat(flex column, justify-between)
 *   chat = chatList(flex-1, overflow-y auto, 居中 max-w) + chatSender(底部固定)
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Icon from '@/components/bits/Icon'
import { getToken } from '@/api/client'
import { useChatStore } from '@/stores/chat'
import { useAuthStore } from '@/stores/auth'
import { useConfigStore } from '@/stores/config'
import ChatSidebar from '@/components/chat/ChatSidebar'
import MessageList from '@/components/chat/MessageList'
import SenderInput from '@/components/chat/SenderInput'
import WelcomePanel from '@/components/chat/WelcomePanel'
import TurnNavigator, { type TurnAnchor } from '@/components/chat/TurnNavigator'
import StatBar from '@/components/chat/StatBar'

export default function Chat() {
  const navigate = useNavigate()
  const store = useChatStore()
  const auth = useAuthStore()
  const config = useConfigStore()
  /* 渲染级守卫:无 token 时不渲染组件树(否则 ModelSelector 等子组件会在
   * 重定向前就发请求,产生 401 噪声;StrictMode 下还会双发) */
  const authed = Boolean(getToken())

  useEffect(() => {
    if (!authed) {
      navigate('/login', { replace: true })
      return
    }
    auth.restore()
    store.loadSessions()
    store.loadSuggestions()
    config.loadProviders().then(() => {
      /* 必须取「加载后」的最新 model：本地记录的模型可能已停用并被
         loadProviders 自动切换，用闭包里的旧值会把能力重新算回 false
         （2026-10-24：切到已停用模型后深度思考被判不支持）。 */
      const current = useChatStore.getState().model
      if (current) config.syncThinkingMode(current)
    })

    /* 配置热更新同步（2026-10-20）：手工改 llm_providers.json 或从配置中心
       切回对话后，能力/窗口状态必须是新的——窗口重新可见时重拉一次。 */
    const refresh = () => {
      if (document.visibilityState !== 'visible') return
      config.loadProviders()
    }
    document.addEventListener('visibilitychange', refresh)
    window.addEventListener('focus', refresh)
    return () => {
      document.removeEventListener('visibilitychange', refresh)
      window.removeEventListener('focus', refresh)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [authed])

  const empty = store.chat.messages.length === 0

  /* ── 多轮定位悬浮层(2026-10-19)──────────────────────────────
     MessageList 拥有滚动容器与锚点 ref;本层只负责渲染悬浮 UI,
     因此光条/回底按钮不随消息滚动,固定悬浮在消息区。 */
  const scrollRef = useRef<HTMLDivElement>(null)
  const anchorRefs = useRef<Map<number, HTMLElement>>(new Map())
  const [anchors, setAnchors] = useState<TurnAnchor[]>([])
  const [activeAnchor, setActiveAnchor] = useState(0)
  const [atBottom, setAtBottom] = useState(true)

  const handleAnchors = useCallback((list: TurnAnchor[]) => setAnchors(list), [])
  const handleMeta = useCallback((meta: { activeIndex: number; atBottom: boolean }) => {
    setActiveAnchor(meta.activeIndex)
    setAtBottom(meta.atBottom)
  }, [])

  /** 平滑滚动定位到指定轮次锚点(用户消息);高亮立即切换(导航即时反馈)。
   *  最新一轮直接滚到列表最底部(与其"当前对话"语义一致)。 */
  const scrollToAnchor = useCallback((idx: number) => {
    setActiveAnchor(idx)
    const el = scrollRef.current
    if (!el) return
    if (idx >= anchors.length - 1) {
      el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
      return
    }
    const node = anchorRefs.current.get(idx)
    if (!node) return
    const top = node.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop
    el.scrollTo({ top: Math.max(0, top - 12), behavior: 'smooth' })
  }, [anchors.length])

  const scrollToBottom = useCallback(() => {
    const el = scrollRef.current
    if (!el) return
    el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
    setAtBottom(true)
  }, [])

  if (!authed) return null

  return (
    <div className="h-screen w-full flex overflow-hidden bg-[var(--cockpit-800)]">
      <ChatSidebar />

      <div className="flex-1 min-w-0 h-full flex flex-col justify-between bg-[var(--cockpit-900)]">
        {/* 🌟 chatList —— 消息区(滚动容器)+ 固定悬浮层(不随消息滚动) */}
        <main className="relative flex-1 min-h-0 w-full flex flex-col items-center overflow-hidden">
          {empty ? (
            <WelcomePanel />
          ) : (
            <MessageList
              scrollRef={scrollRef}
              anchorRefs={anchorRefs}
              onAnchorsChange={handleAnchors}
              onMetaChange={handleMeta}
            />
          )}

          {/* 上下文压缩轻提示（5s 自动消失，不打断阅读） */}
          {store.compressionNotice && (
            <div
              className="absolute top-3 left-1/2 -translate-x-1/2 z-30 flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11.5px] rise-in"
              style={{
                background: 'rgba(20,20,22,0.92)',
                border: '1px solid rgba(139,111,255,0.35)',
                color: 'var(--text-2)',
                boxShadow: '0 6px 20px rgba(0,0,0,0.45)',
                backdropFilter: 'blur(8px)',
              }}
            >
              <Icon name="stack" size={12} color="var(--brand-light)" />
              {store.compressionNotice}
            </div>
          )}

          {/* 右侧轮次光条:固定悬浮在消息区右侧居中(≥2 轮时出现) */}
          {!empty && (
            <TurnNavigator anchors={anchors} activeIndex={activeAnchor} onSelect={scrollToAnchor} />
          )}

          {/* 回到底部:不在底部时出现,固定悬浮在消息区右下角 */}
          {!empty && !atBottom && (
            <button
              type="button"
              onClick={scrollToBottom}
              title="回到底部"
              aria-label="回到底部"
              className="absolute bottom-6 right-6 z-30 w-9 h-9 rounded-full flex items-center justify-center cursor-pointer transition-all duration-200 hover:scale-105 active:scale-95"
              style={{
                background: 'var(--cockpit-700)',
                border: '1px solid var(--border)',
                color: 'var(--text-2)',
                boxShadow: '0 4px 16px rgba(0,0,0,0.45)',
              }}
            >
              <Icon name="arrowDown" size={16} />
            </button>
          )}
        </main>

        {/* 🌟 chatSender —— 输入区 + 读数条(三统计弹窗) */}
        <div className="w-full flex-shrink-0">
          <SenderInput />
          {/* 新会话无消息时隐藏读数条；有对话内容后再显示三弹窗 */}
          {!empty && <StatBar />}
        </div>
      </div>
    </div>
  )
}