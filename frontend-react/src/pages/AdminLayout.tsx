/**
 * pages/AdminLayout.tsx —— 配置中心外壳（2026-10-22 重做）
 *
 * 变化：
 * - 侧栏改为**分组导航**：概览 / 能力（模型·技能·插件）/ 集成（MCP）/ 策略（审批）
 * - 每个分组复用 React Bits `LineSidebar`（左侧指示条 + 鼠标接近度动效）
 * - 非管理员进入时显示「只读模式」提示条：可启停个人能力，安装/删除需管理员
 * - 内容区路由切换淡入上浮（只动 transform/opacity）
 */
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { Alert } from 'antd'
import { api, getToken } from '@/api/client'
import Icon, { type IconName } from '@/components/bits/Icon'
import LineSidebar, { type LineSidebarItem } from '@/components/bits/reactbits/LineSidebar'
import { useAuthStore } from '@/stores/auth'

interface NavItem {
  to: string
  label: string
  icon: IconName
  desc: string
  adminOnly?: boolean
}

const NAV_GROUPS: { title: string; items: NavItem[] }[] = [
  {
    title: '',
    items: [
      { to: '/admin/overview', label: '概览', icon: 'equalizer', desc: '能力状态与快捷入口' },
    ],
  },
  {
    title: '能力',
    items: [
      { to: '/admin/llm', label: '模型配置', icon: 'cpu', desc: '供应商 · 能力 · 上下文上限' },
      { to: '/admin/skills', label: '技能', icon: 'magic', desc: '安装 / 导入 / 个人启停' },
      { to: '/admin/plugins', label: '插件', icon: 'stack', desc: 'Skills + Agents + Commands' },
      { to: '/admin/knowledge', label: '知识库', icon: 'bookMarked', desc: '空间 · 成员 · 版本 · 审计' },
    ],
  },
  {
    title: '集成',
    items: [
      { to: '/admin/mcp', label: 'MCP 服务', icon: 'command', desc: '接入与连通性测试' },
    ],
  },
  {
    title: '策略',
    items: [
      { to: '/admin/approval', label: '审批策略', icon: 'shieldCheck', desc: '高危操作审批档位' },
    ],
  },
]

type SetupStatus = {
  setup_required: boolean
  hints: string[]
  mcp_optional_hint?: string
}

export default function AdminLayout() {
  const navigate = useNavigate()
  const location = useLocation()
  const auth = useAuthStore()
  const [setup, setSetup] = useState<SetupStatus | null>(null)

  useEffect(() => {
    if (!getToken()) {
      navigate('/login', { replace: true })
      return
    }
    if (!auth.user) auth.restore()
    api<SetupStatus>('/config/setup-status')
      .then(setSetup)
      .catch(() => setSetup(null))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [navigate])

  const isAdmin = auth.user?.user_type === '00'

  return (
    <div className="h-full flex bg-[var(--cockpit-900)]">
      {/* 侧边导航 */}
      <aside
        className="flex-shrink-0 border-r flex flex-col"
        style={{
          /* 自适应：窄屏 196px，宽屏最多 248px，避免大屏下侧栏过窄/过宽 */
          width: 'clamp(196px, 15vw, 248px)',
          borderColor: 'var(--border)',
          background: 'var(--panel)',
        }}
      >
        <div className="h-12 flex items-center gap-2 px-4 border-b" style={{ borderColor: 'var(--border)' }}>
          <Icon name="equalizer" size={13} color="var(--brand-light)" />
          <span className="font-semibold text-[13px]">配置中心</span>
          <button
            type="button"
            onClick={() => navigate('/chat')}
            className="ml-auto text-[12px] text-[var(--text-3)] hover:text-[var(--brand-light)] bg-transparent border-none cursor-pointer transition-colors flex items-center gap-1.5"
          >
            <Icon name="arrowLeft" size={13} />
            对话
          </button>
        </div>

        <div className="flex-1 py-2 px-2 overflow-y-auto">
          {NAV_GROUPS.map(group => {
            const activeIndex = group.items.findIndex(it => location.pathname.startsWith(it.to))
            const items: LineSidebarItem[] = group.items.map(it => ({
              key: it.to,
              label: it.label,
              desc: it.desc,
              icon: <Icon name={it.icon} size={13} />,
            }))
            return (
              <div key={group.title || 'root'} className="mb-1.5">
                {group.title && (
                  <div className="px-3 pt-2 pb-1 text-[10.5px] tracking-wider uppercase text-[var(--text-3)] opacity-70">
                    {group.title}
                  </div>
                )}
                <LineSidebar
                  items={items}
                  activeIndex={activeIndex}
                  onItemClick={(_i, item) => navigate(item.key)}
                />
              </div>
            )
          })}
        </div>

        <div className="px-4 py-3 flex items-center gap-1.5 text-[10.5px] text-[var(--text-3)] opacity-75">
          <span
            className="w-1.5 h-1.5 rounded-full"
            style={{ background: isAdmin ? 'var(--success)' : 'var(--text-3)' }}
          />
          {isAdmin ? '管理员' : auth.user ? '只读 · 可启停个人能力' : '未识别角色'}
        </div>
      </aside>

      {/* 内容区：路由切换淡入上浮 */}
      <main className="flex-1 min-w-0 overflow-y-auto p-4 md:p-6 2xl:p-8">
        <div key={location.pathname} className="rise-in admin-surface">
          {setup?.setup_required && (
            <Alert
              type="warning"
              showIcon
              className="mb-4"
              message={setup.hints?.[0] || '请先配置可用的 LLM 模型'}
              description={
                <span>
                  {setup.mcp_optional_hint}
                  {' · '}
                  <button
                    type="button"
                    className="text-brand-light bg-transparent border-none cursor-pointer underline"
                    onClick={() => navigate('/admin/llm')}
                  >
                    前往模型配置
                  </button>
                </span>
              }
            />
          )}
          {!isAdmin && auth.user && (
            <div
              className="mb-4 px-3 py-2 rounded-lg flex items-center gap-2 text-[12px]"
              style={{ background: 'rgba(56,189,248,0.06)', border: '1px solid rgba(56,189,248,0.18)' }}
            >
              <Icon name="info" size={12} color="#38BDF8" />
              <span className="text-[var(--text-2)]">
                只读模式：可启停自己可见的技能/插件；安装、导入、删除需要管理员权限。
              </span>
            </div>
          )}
          <Outlet />
        </div>
      </main>
    </div>
  )
}
