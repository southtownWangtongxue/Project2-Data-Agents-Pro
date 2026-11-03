/**
 * pages/admin/SkillConfig.tsx —— 技能管理（2026-10-22 重做）
 *
 * 修复：旧实现只读 configs/skills.json，磁盘目录下的 SKILL.md
 * （如 wechat-notify）完全不可见。现改为三源合并（内置 / 本地磁盘 / 目录库）。
 *
 * 交互：
 * - 管理员：安装（目录库）/ 卸载 / 彻底删除 / 导入（新建·zip·Git·社区源）
 * - 普通用户：仅「个人启用」开关（互不影响）
 */
import { useEffect, useMemo, useState } from 'react'
import { App, Input, Switch, Tag, Tooltip } from 'antd'
import Icon from '@/components/bits/Icon'
import CardList from '@/components/admin/CardList'
import SkillImportDialog from '@/components/admin/SkillImportDialog'
import SkillSourcesPanel from '@/components/admin/SkillSourcesPanel'
import { api } from '@/api/client'
import { useAdminStore, type SkillRow } from '@/stores/admin'
import { useAuthStore } from '@/stores/auth'

const SOURCE_LABEL: Record<string, { text: string; color: string }> = {
  builtin: { text: '内置', color: '#8B6FFF' },
  disk: { text: '本地', color: '#22C55E' },
  catalog: { text: '目录库', color: '#38BDF8' },
  plugin: { text: '插件', color: '#FBBF24' },
}

export default function SkillConfig() {
  const { message, modal } = App.useApp()
  const admin = useAdminStore()
  const auth = useAuthStore()
  const [query, setQuery] = useState('')
  const [source, setSource] = useState<string>('all')
  const [importOpen, setImportOpen] = useState(false)
  const [sourcesOpen, setSourcesOpen] = useState(false)

  const isAdmin = auth.user?.user_type === '00'

  useEffect(() => {
    if (!auth.user) auth.restore()
    admin.loadSkills()
    admin.loadPlugins()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase()
    return admin.skills.filter(s => {
      if (source !== 'all' && s.source !== source) return false
      if (!q) return true
      return s.id.toLowerCase().includes(q)
        || (s.name || '').toLowerCase().includes(q)
        || (s.description || '').toLowerCase().includes(q)
    })
  }, [admin.skills, query, source])

  const act = async (s: SkillRow, action: 'install' | 'uninstall') => {
    try {
      await api(`/config/skills/${action}`, { method: 'POST', body: { id: s.id } })
      message.success(action === 'install' ? '已安装' : '已卸载')
      admin.loadSkills()
    } catch (e) {
      message.error((e as Error).message || '操作失败')
    }
  }

  const remove = (s: SkillRow) => {
    modal.confirm({
      title: '删除技能',
      content: `确认从磁盘删除「${s.name}」？该技能目录会被移除，无法通过卸载恢复。`,
      okText: '删除', okButtonProps: { danger: true }, cancelText: '取消',
      onOk: async () => {
        try {
          await admin.deleteSkill(s.id)
          message.success('已删除')
        } catch (e) {
          message.error((e as Error).message || '删除失败')
        }
      },
    })
  }

  const renderRow = (s: SkillRow) => {
    const badge = SOURCE_LABEL[s.source] || { text: s.source, color: 'var(--text-3)' }
    const userOn = s.user_enabled ?? s.enabled
    return (
      <div className="px-4 py-3 flex items-center gap-3">
        <span
          className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0"
          style={{ background: 'rgba(139,111,255,0.10)', border: '1px solid rgba(139,111,255,0.20)' }}
        >
          <Icon name={s.runnable ? 'magic' : 'fileText'} size={14} color="var(--brand-light)" />
        </span>

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-[13.5px] text-[var(--text-1)] truncate">{s.name}</span>
            <span className="mono text-[10.5px]" style={{ color: badge.color }}>{badge.text}</span>
            {s.version && <span className="mono text-[10px] text-[var(--text-3)]">v{s.version}</span>}
            {!s.health?.ok && (
              <Tooltip title={(s.health?.issues || []).join('；')}>
                <span className="inline-flex items-center gap-1 text-[10.5px]" style={{ color: '#FBBF24' }}>
                  <Icon name="warn" size={10} />检查
                </span>
              </Tooltip>
            )}
          </div>
          <div className="text-[11.5px] text-[var(--text-3)] truncate mt-0.5">{s.description || '—'}</div>
          <div className="flex items-center gap-1 mt-1.5">
            {s.runnable && <Tag color="purple" className="!m-0">可执行</Tag>}
            {s.installed ? <Tag className="!m-0">已安装</Tag> : <Tag className="!m-0">未安装</Tag>}
            {(s.modes || []).length > 0 && (
              <span className="text-[10.5px] text-[var(--text-3)]">{(s.modes || []).join(' · ')}</span>
            )}
          </div>
        </div>

        {/* 个人启用 */}
        <div className="flex items-center gap-1.5">
          <Tooltip title="个人启用：仅影响你自己，不影响其他用户">
            <span className="text-[11px] text-[var(--text-3)]">启用</span>
          </Tooltip>
          <Switch
            size="small"
            checked={userOn}
            disabled={!s.global_enabled && s.global_enabled !== undefined}
            onChange={v => admin.setUserEnabled('skill', s.id, v).catch(e => message.error(e.message))}
          />
        </div>

        {/* 管理员操作 */}
        {isAdmin && (
          <div className="flex items-center gap-2 w-[120px] justify-end">
            {s.source === 'catalog' && !s.installed && (
              <button type="button" onClick={() => act(s, 'install')}
                className="text-[11.5px] text-brand-light bg-transparent border-none cursor-pointer hover:underline">
                安装
              </button>
            )}
            {s.source === 'disk' && (
              <>
                <button type="button" onClick={() => act(s, 'uninstall')}
                  className="text-[11.5px] text-[var(--text-2)] bg-transparent border-none cursor-pointer hover:underline">
                  卸载
                </button>
                <button type="button" onClick={() => remove(s)}
                  className="text-[11.5px] bg-transparent border-none cursor-pointer hover:underline"
                  style={{ color: '#f87171' }}>
                  删除
                </button>
              </>
            )}
            {s.source === 'builtin' && <span className="text-[11px] text-[var(--text-3)]">内置</span>}
          </div>
        )}
      </div>
    )
  }

  const filters = [
    { key: 'all', label: '全部' },
    { key: 'disk', label: '本地' },
    { key: 'builtin', label: '内置' },
    { key: 'catalog', label: '目录库' },
    { key: 'plugin', label: '插件' },
  ]

  return (
    <div className="w-full">
      <div className="flex items-start mb-4">
        <div>
          <h1 className="text-[20px] font-semibold m-0 leading-tight">技能</h1>
          <div className="text-[12px] text-[var(--text-3)] mt-1">
            三源合并（内置 / 本地磁盘 / 目录库）· 管理员安装导入，普通用户个人启停
          </div>
        </div>
        {isAdmin && (
          <div className="ml-auto flex items-center gap-2">
            <button type="button" onClick={() => setSourcesOpen(true)}
              className="h-8 px-3 rounded-lg border-none cursor-pointer text-[12px] text-[var(--text-2)]"
              style={{ background: 'rgba(255,255,255,0.05)' }}>
              社区源
            </button>
            <button type="button" onClick={() => setImportOpen(true)}
              className="h-8 px-3 rounded-lg border-none cursor-pointer text-[12px] flex items-center gap-1.5"
              style={{ background: 'rgba(139,111,255,0.16)', color: 'var(--brand-light)' }}>
              <Icon name="add" size={12} />
              导入技能
            </button>
          </div>
        )}
      </div>

      {/* 工具栏 */}
      <div className="flex items-center gap-2 mb-3 flex-wrap">
        <Input
          allowClear
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder="搜索技能名称 / id / 描述"
          prefix={<Icon name="target" size={12} className="text-[var(--text-3)]" />}
          style={{ width: 260 }}
        />
        <div className="flex items-center gap-1">
          {filters.map(f => (
            <button
              key={f.key}
              type="button"
              onClick={() => setSource(f.key)}
              className="h-7 px-2.5 rounded-md text-[11.5px] border-none cursor-pointer transition-colors"
              style={{
                background: source === f.key ? 'rgba(139,111,255,0.18)' : 'transparent',
                color: source === f.key ? 'var(--brand-light)' : 'var(--text-3)',
              }}
            >
              {f.label}
            </button>
          ))}
        </div>
        <span className="ml-auto text-[11.5px] text-[var(--text-3)]">{rows.length} 个</span>
      </div>

      <CardList items={rows} getKey={s => s.id} renderItem={renderRow} />

      <SkillImportDialog open={importOpen} onClose={() => { setImportOpen(false); admin.loadSkills() }} />
      <SkillSourcesPanel open={sourcesOpen} onClose={() => setSourcesOpen(false)} />
    </div>
  )
}
