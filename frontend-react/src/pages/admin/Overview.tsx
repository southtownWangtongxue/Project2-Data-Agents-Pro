/**
 * pages/admin/Overview.tsx —— 能力概览首页（2026-10-22 配置中心重做）
 *
 * 目的：把「模型 / 技能 / 插件 / MCP」四类能力放到一屏，先看状态再做配置，
 * 避免管理员逐页翻找。数据全部来自现有接口，插件接口未就绪时降级为 0。
 */
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Icon, { type IconName } from '@/components/bits/Icon'
import { api } from '@/api/client'
import { useConfigStore } from '@/stores/config'

interface PluginRow {
  id: string
  name?: string
  enabled?: boolean
  skills?: string[]
  agents?: string[]
  commands?: string[]
}

interface StatCard {
  key: string
  label: string
  icon: IconName
  value: string
  hint: string
  to: string
  tone: string
}

export default function Overview() {
  const navigate = useNavigate()
  const config = useConfigStore()
  const [plugins, setPlugins] = useState<PluginRow[]>([])
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    config.loadProviders()
    config.loadCapabilities()
    api<{ plugins: PluginRow[] }>('/config/plugins')
      .then(d => setPlugins(d.plugins || []))
      .catch(() => setPlugins([]))
      .finally(() => setLoaded(true))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const stats = useMemo<StatCard[]>(() => {
    const providers = config.providers
    const skills = config.capabilities?.skills || []
    const mcps = config.capabilities?.mcp_servers || []
    const enabledProviders = providers.filter(p => p.enabled).length
    const enabledSkills = skills.filter(s => s.enabled).length
    const enabledMcps = mcps.filter(m => m.enabled).length
    const enabledPlugins = plugins.filter(p => p.enabled !== false).length

    return [
      {
        key: 'models',
        label: '模型',
        icon: 'cpu',
        value: `${enabledProviders}/${providers.length}`,
        hint: providers.length ? '已启用 / 已接入' : '尚未接入模型',
        to: '/admin/llm',
        tone: 'var(--brand-light)',
      },
      {
        key: 'skills',
        label: '技能',
        icon: 'magic',
        value: `${enabledSkills}/${skills.length}`,
        hint: skills.length ? '已启用 / 已安装' : '尚未安装技能',
        to: '/admin/skills',
        tone: '#38BDF8',
      },
      {
        key: 'plugins',
        label: '插件',
        icon: 'stack',
        value: `${enabledPlugins}/${plugins.length}`,
        hint: loaded ? (plugins.length ? '已启用 / 已安装' : '尚未安装插件') : '读取中…',
        to: '/admin/plugins',
        tone: '#22C55E',
      },
      {
        key: 'mcp',
        label: 'MCP 服务',
        icon: 'command',
        value: `${enabledMcps}/${mcps.length}`,
        hint: mcps.length ? '已启用 / 已配置' : '尚未接入 MCP',
        to: '/admin/mcp',
        tone: '#FBBF24',
      },
    ]
  }, [config.providers, config.capabilities, plugins, loaded])

  const defaultProvider = config.providers.find(p => p.is_default) || config.providers[0]

  const quickActions: { label: string; desc: string; icon: IconName; to: string }[] = [
    { label: '添加模型', desc: '供应商预设 · 测试连接 · 30 秒接入', icon: 'add', to: '/admin/llm' },
    { label: '导入技能', desc: '在线新建 / zip / Git / 社区源', icon: 'download', to: '/admin/skills' },
    { label: '安装插件', desc: 'skills + agents + commands + hooks', icon: 'stack', to: '/admin/plugins' },
    { label: '接入 MCP', desc: 'stdio 服务接入与连通性测试', icon: 'command', to: '/admin/mcp' },
  ]

  return (
    <div className="w-full">
      <div className="mb-5">
        <h1 className="text-[20px] font-semibold m-0 leading-tight">能力概览</h1>
        <div className="text-[12px] text-[var(--text-3)] mt-1">
          模型 · 技能 · 插件 · MCP 的接入状态与快捷入口
        </div>
      </div>

      {/* 统计卡 */}
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
        {stats.map((s, i) => (
          <button
            key={s.key}
            type="button"
            onClick={() => navigate(s.to)}
            className="rise-in text-left rounded-xl px-4 py-3.5 cursor-pointer transition-all duration-200 hover:-translate-y-[1px]"
            style={{
              animationDelay: `${i * 40}ms`,
              background: 'var(--cockpit-800)',
              border: '1px solid var(--border)',
            }}
          >
            <div className="flex items-center gap-2 text-[12px] text-[var(--text-3)]">
              <Icon name={s.icon} size={13} color={s.tone} />
              {s.label}
            </div>
            <div className="mt-1.5 flex items-baseline gap-1.5">
              <span className="mono text-[24px] leading-none text-[var(--text-1)]">{s.value}</span>
            </div>
            <div className="text-[11.5px] text-[var(--text-3)] mt-1.5">{s.hint}</div>
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 mt-4">
        {/* 快捷入口 */}
        <div
          className="rounded-xl p-3"
          style={{ background: 'var(--cockpit-800)', border: '1px solid var(--border)' }}
        >
          <div className="text-[12px] text-[var(--text-3)] px-1 pb-2">快捷入口</div>
          <div className="flex flex-col gap-1">
            {quickActions.map((a, i) => (
              <button
                key={a.to + a.label}
                type="button"
                onClick={() => navigate(a.to)}
                className="rise-in w-full flex items-center gap-3 px-2.5 py-2 rounded-lg border-none bg-transparent cursor-pointer text-left transition-colors hover:bg-white/[0.04]"
                style={{ animationDelay: `${i * 30}ms` }}
              >
                <span
                  className="w-7 h-7 rounded-lg flex items-center justify-center flex-shrink-0"
                  style={{ background: 'rgba(139,111,255,0.10)', border: '1px solid rgba(139,111,255,0.20)' }}
                >
                  <Icon name={a.icon} size={13} color="var(--brand-light)" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] text-[var(--text-1)]">{a.label}</span>
                  <span className="block text-[11.5px] text-[var(--text-3)] truncate">{a.desc}</span>
                </span>
                <Icon name="arrowRight" size={12} className="text-[var(--text-3)]" />
              </button>
            ))}
          </div>
        </div>

        {/* 运行状态 */}
        <div
          className="rounded-xl p-4"
          style={{ background: 'var(--cockpit-800)', border: '1px solid var(--border)' }}
        >
          <div className="text-[12px] text-[var(--text-3)] pb-2">运行状态</div>
          <div className="space-y-2 text-[12.5px]">
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-3)]">默认模型</span>
              <span className="text-[var(--text-1)] mono truncate max-w-[60%]">
                {defaultProvider ? defaultProvider.name || defaultProvider.model : '未配置'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-3)]">模型上限</span>
              <span className="text-[var(--text-1)] mono">
                {defaultProvider?.max_context_window
                  ? `${Math.round(defaultProvider.max_context_window / 1000)}K`
                  : '1M（默认）'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-3)]">上下文压缩</span>
              <span className="text-[var(--text-2)]">70% 裁剪工具结果 · 85% 摘要历史</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-3)]">技能 / 模板</span>
              <span className="text-[var(--text-2)]">
                {(config.capabilities?.skills || []).length} 个技能 ·{' '}
                {(config.capabilities?.templates || []).length} 个模板
              </span>
            </div>
          </div>

          <div
            className="mt-3 px-3 py-2 rounded-lg text-[11.5px] flex items-start gap-2"
            style={{ background: 'rgba(56,189,248,0.06)', border: '1px solid rgba(56,189,248,0.18)' }}
          >
            <Icon name="info" size={12} color="#38BDF8" className="mt-0.5" />
            <span className="text-[var(--text-2)] leading-relaxed">
              技能与插件遵循「全局启用 ∩ 个人启用 ∩ 本轮选择」；安装/删除仅管理员可操作。
            </span>
          </div>
        </div>
      </div>
    </div>
  )
}
