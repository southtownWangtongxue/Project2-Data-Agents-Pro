/**
 * pages/admin/PluginConfig.tsx —— Agent 插件（Claude Code 风格整合包）
 *
 * 插件 = skills + agents + commands + hooks。
 * - 列表：版本 / 作者 / 包含物 / 启用状态
 * - 安装：zip 上传 或 Git 仓库（管理员）
 * - 详情：skills/agents/commands 清单；hooks 开关默认关闭（具备执行能力）
 */
import { useEffect, useState } from 'react'
import { App, Button, Form, Input, Modal, Switch, Tabs, Tag, Tooltip } from 'antd'
import Icon from '@/components/bits/Icon'
import CardList from '@/components/admin/CardList'
import { useAdminStore, type PluginRow } from '@/stores/admin'
import { useAuthStore } from '@/stores/auth'

export default function PluginConfig() {
  const { message, modal } = App.useApp()
  const admin = useAdminStore()
  const auth = useAuthStore()
  const [installOpen, setInstallOpen] = useState(false)
  const [detail, setDetail] = useState<PluginRow | null>(null)
  const [busy, setBusy] = useState(false)
  const [form] = Form.useForm<{ url: string; subdir?: string }>()

  const isAdmin = auth.user?.user_type === '00'

  useEffect(() => {
    if (!auth.user) auth.restore()
    admin.loadPlugins()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const run = async (fn: () => Promise<void>, ok: string) => {
    setBusy(true)
    try {
      await fn()
      message.success(ok)
      setInstallOpen(false)
    } catch (e) {
      message.error((e as Error).message || '操作失败')
    } finally {
      setBusy(false)
    }
  }

  const renderRow = (p: PluginRow) => (
    <div className="px-4 py-3 flex items-center gap-3">
      <span className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0"
        style={{ background: 'rgba(139,111,255,0.10)', border: '1px solid rgba(139,111,255,0.20)' }}>
        <Icon name="stack" size={14} color="var(--brand-light)" />
      </span>

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-[13.5px] text-[var(--text-1)] truncate">{p.name || p.id}</span>
          {p.version && <span className="mono text-[10.5px] text-[var(--text-3)]">v{p.version}</span>}
          {p.hooks_enabled && <Tag color="orange" className="!m-0">Hooks</Tag>}
          {!p.health?.ok && (
            <Tooltip title={(p.health?.issues || []).join('；')}>
              <span className="text-[10.5px]" style={{ color: '#FBBF24' }}>检查</span>
            </Tooltip>
          )}
        </div>
        <div className="text-[11.5px] text-[var(--text-3)] truncate mt-0.5">
          {p.description || '—'}
        </div>
        <div className="flex items-center gap-1 mt-1.5 text-[10.5px] text-[var(--text-3)]">
          <Tag className="!m-0">{(p.skills || []).length} 技能</Tag>
          <Tag className="!m-0">{(p.agents || []).length} 代理</Tag>
          <Tag className="!m-0">{(p.commands || []).length} 命令</Tag>
          {(p.hooks || []).length > 0 && <span>hooks: {(p.hooks || []).join(', ')}</span>}
        </div>
      </div>

      <div className="flex items-center gap-1.5">
        <span className="text-[11px] text-[var(--text-3)]">启用</span>
        <Switch
          size="small"
          checked={p.enabled !== false}
          disabled={!isAdmin}
          onChange={v => admin.togglePlugin(p.id, { enabled: v }).catch(e => message.error(e.message))}
        />
      </div>

      <div className="flex items-center gap-2 w-[110px] justify-end">
        <button type="button" onClick={() => setDetail(p)}
          className="text-[11.5px] text-brand-light bg-transparent border-none cursor-pointer hover:underline">
          详情
        </button>
        {isAdmin && (
          <button
            type="button"
            onClick={() => modal.confirm({
              title: '卸载插件',
              content: `确认卸载「${p.name || p.id}」？其技能与代理会同时移除。`,
              okText: '卸载', okButtonProps: { danger: true }, cancelText: '取消',
              onOk: () => admin.uninstallPlugin(p.id),
            })}
            className="text-[11.5px] bg-transparent border-none cursor-pointer hover:underline"
            style={{ color: '#f87171' }}
          >
            卸载
          </button>
        )}
      </div>
    </div>
  )

  return (
    <div className="w-full">
      <div className="flex items-start mb-5">
        <div>
          <h1 className="text-[20px] font-semibold m-0 leading-tight">插件</h1>
          <div className="text-[12px] text-[var(--text-3)] mt-1">
            插件 = Skills + Agents + Commands + Hooks；模型可 task 按需调用，也可用 @ 指定代理
          </div>
        </div>
        {isAdmin && (
          <button type="button" onClick={() => setInstallOpen(true)}
            className="ml-auto h-8 px-3 rounded-lg border-none cursor-pointer text-[12px] flex items-center gap-1.5"
            style={{ background: 'rgba(139,111,255,0.16)', color: 'var(--brand-light)' }}>
            <Icon name="add" size={12} />
            安装插件
          </button>
        )}
      </div>

      <CardList
        items={admin.plugins}
        getKey={p => p.id}
        renderItem={renderRow}
        empty={
          <div className="flex flex-col items-center gap-2">
            <Icon name="stack" size={24} className="text-[var(--text-3)]" />
            <span className="text-[13px] text-[var(--text-2)]">还没有安装插件</span>
            <span className="text-[11.5px] text-[var(--text-3)]">
              插件可一次性带入技能、子代理、斜杠命令与 hooks
            </span>
          </div>
        }
      />

      {/* 安装 */}
      <Modal open={installOpen} title="安装插件" onCancel={() => setInstallOpen(false)} footer={null} width={600}>
        <Tabs
          items={[
            {
              key: 'zip',
              label: '上传 zip',
              children: (
                <div className="space-y-3">
                  <div className="text-[12px] text-[var(--text-3)] leading-relaxed">
                    目录结构：<code className="mono">plugin.json</code> + <code className="mono">skills/</code> +{' '}
                    <code className="mono">agents/</code> + <code className="mono">commands/</code> +{' '}
                    <code className="mono">hooks/</code>
                  </div>
                  <label className="flex flex-col items-center justify-center gap-2 py-10 rounded-xl cursor-pointer"
                    style={{ border: '1px dashed var(--border)', background: 'rgba(255,255,255,0.015)' }}>
                    <Icon name="download" size={22} className="text-[var(--text-3)]" />
                    <span className="text-[13px] text-[var(--text-2)]">点击选择插件 zip</span>
                    <input type="file" accept=".zip" className="hidden" onChange={e => {
                      const f = e.target.files?.[0]
                      if (f) run(() => admin.installPluginZip(f), '插件已安装')
                      e.currentTarget.value = ''
                    }} />
                  </label>
                </div>
              ),
            },
            {
              key: 'git',
              label: 'Git 仓库',
              children: (
                <Form form={form} layout="vertical" onFinish={v => run(
                  () => admin.installPluginGit(v.url, v.subdir),
                  '插件已安装',
                )}>
                  <Form.Item name="url" label="仓库地址" rules={[{ required: true, message: '必填' }]}>
                    <Input placeholder="https://github.com/user/my-plugin" />
                  </Form.Item>
                  <Form.Item name="subdir" label="子目录（可选）">
                    <Input placeholder="plugins/demo" />
                  </Form.Item>
                  <Button type="primary" htmlType="submit" loading={busy} block>从仓库安装</Button>
                </Form>
              ),
            },
          ]}
        />
      </Modal>

      {/* 详情 */}
      <Modal open={!!detail} title={detail?.name || detail?.id} onCancel={() => setDetail(null)} footer={null} width={560}>
        {detail && (
          <div className="space-y-3 text-[12.5px]">
            <div className="text-[var(--text-3)]">{detail.description || '—'}</div>
            <div>
              <div className="text-[11.5px] text-[var(--text-3)] mb-1">技能</div>
              <div className="flex flex-wrap gap-1">
                {(detail.skills || []).map(s => <Tag key={s} className="!m-0">{s}</Tag>)}
                {(detail.skills || []).length === 0 && <span className="text-[11.5px] text-[var(--text-3)]">—</span>}
              </div>
            </div>
            <div>
              <div className="text-[11.5px] text-[var(--text-3)] mb-1">子代理</div>
              <div className="flex flex-wrap gap-1">
                {(detail.agents || []).map(a => <Tag key={a} color="purple" className="!m-0">{a}</Tag>)}
                {(detail.agents || []).length === 0 && <span className="text-[11.5px] text-[var(--text-3)]">—</span>}
              </div>
            </div>
            <div>
              <div className="text-[11.5px] text-[var(--text-3)] mb-1">命令</div>
              <div className="flex flex-wrap gap-1">
                {(detail.commands || []).map(c => <Tag key={c} color="cyan" className="!m-0">/{c}</Tag>)}
                {(detail.commands || []).length === 0 && <span className="text-[11.5px] text-[var(--text-3)]">—</span>}
              </div>
            </div>
            <div className="flex items-center gap-2 pt-1">
              <Switch
                size="small"
                checked={!!detail.hooks_enabled}
                disabled={!isAdmin}
                onChange={v => admin.togglePlugin(detail.id, { hooks_enabled: v })
                  .then(() => setDetail({ ...detail, hooks_enabled: v }))
                  .catch(e => message.error(e.message))}
              />
              <span>允许执行插件 hooks</span>
              <Tooltip title="hooks 会在会话开始/结束时执行插件自带脚本（5s 超时、输出截断）。默认关闭，存在执行风险。">
                <Icon name="info" size={12} className="text-[var(--text-3)] cursor-help" />
              </Tooltip>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
