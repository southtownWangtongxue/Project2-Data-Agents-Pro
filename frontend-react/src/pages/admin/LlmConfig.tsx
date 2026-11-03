/**
 * pages/admin/LlmConfig.tsx —— 模型配置中心（2026-10-22 重做）
 *
 * 修复：此前用 React Bits `AnimatedList` 并传 `maxHeight="none"`，
 * 组件据此计算可视区 → 容器高度塌陷，**只渲染首项**（用户实测只看到 1 条）。
 * 现改为统一 `CardList`（全量渲染 + CSS stagger）。
 *
 * 卡片信息：模型名 / 供应商 / 能力标签 / 模型上限 / 实际窗口（占比条）/
 * 温度 / 最大输出 / 启用开关 / 编辑删除。
 */
import { useEffect, useState } from 'react'
import { App, Switch, Tag, Tooltip } from 'antd'
import Icon from '@/components/bits/Icon'
import GlareHover from '@/components/vendor/reactbits/GlareHover'
import CardList from '@/components/admin/CardList'
import ModelFormDialog from '@/components/admin/ModelFormDialog'
import { api } from '@/api/client'
import { useConfigStore, type LlmProvider } from '@/stores/config'
import { clampContextWindow } from '@/sdk/provider'

const fmtWindow = (n?: number) => {
  if (!n) return '—'
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n % 1_000_000 === 0 ? 0 : 1)}M`
  if (n >= 1000) return `${Math.round(n / 1000)}K`
  return String(n)
}

export default function LlmConfig() {
  const { message, modal } = App.useApp()
  const config = useConfigStore()
  const [editing, setEditing] = useState<LlmProvider | null>(null)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    config.loadProviders()
    config.loadVendors()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const providers = config.providers

  const openEdit = (p?: LlmProvider) => {
    setEditing(p ?? null)
    setOpen(true)
  }

  const remove = (p: LlmProvider) => {
    modal.confirm({
      title: '删除模型',
      content: `确认删除「${p.name || p.model}」？删除后该模型将不可用于对话。`,
      okText: '删除',
      okButtonProps: { danger: true },
      cancelText: '取消',
      onOk: async () => {
        await api(`/config/llm/${encodeURIComponent(p.id)}`, { method: 'DELETE' }).catch(() => {})
        config.loadProviders()
      },
    })
  }

  const toggle = async (p: LlmProvider, enabled: boolean) => {
    await api(`/config/llm/${encodeURIComponent(p.id)}`, { method: 'PUT', body: { ...p, enabled } }).catch(() => {})
    config.loadProviders()
  }

  const vendorName = (id?: string) => {
    if (!id || id === 'custom') return '自定义'
    return config.vendors.find(v => v.id === id)?.name || id
  }

  const renderCard = (p: LlmProvider) => {
    const max = Number(p.max_context_window) || Number(p.context_window) || 1_000_000
    const used = clampContextWindow(p.context_window, max)
    const pct = Math.min(100, Math.round((used / max) * 100))

    return (
      <div className="px-4 py-3 flex items-center gap-3 flex-wrap">
        {/* 供应商徽标 + 模型 */}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-[13.5px] text-[var(--text-1)] truncate">{p.name || p.model}</span>
            {p.is_default && <Tag color="purple" className="!m-0">默认</Tag>}
            {!p.enabled && <Tag className="!m-0">已停用</Tag>}
            <span className="text-[10.5px] text-[var(--text-3)]">{vendorName(p.vendor)}</span>
          </div>
          <div className="mono text-[10.5px] text-[var(--text-3)] truncate mt-0.5">{p.model}</div>
          <div className="flex items-center gap-1 mt-1.5">
            {p.capabilities?.tools && <Tag className="!m-0">工具</Tag>}
            {p.capabilities?.image_input && <Tag color="cyan" className="!m-0">图片</Tag>}
            {(p.thinking_mode || p.capabilities?.thinking) && (
              <Tag color="purple" className="!m-0">思考</Tag>
            )}
            {!p.capabilities?.tools && !p.capabilities?.image_input && !p.thinking_mode && (
              <span className="text-[11px] text-[var(--text-3)]">无声明能力</span>
            )}
          </div>
        </div>

        {/* 窗口：实际上限 + 占比 */}
        <div className="hidden md:block w-[150px] flex-shrink-0">
          <div className="flex items-center justify-between text-[11px] text-[var(--text-3)]">
            <span>实际 / 上限</span>
            <span className="mono text-[var(--text-2)]">{fmtWindow(used)} / {fmtWindow(max)}</span>
          </div>
          <div className="h-[3px] rounded-full mt-1.5 overflow-hidden" style={{ background: 'rgba(255,255,255,0.07)' }}>
            <div
              className="h-full rounded-full"
              style={{ width: `${Math.max(2, pct)}%`, background: 'linear-gradient(90deg,#7056F8,#8B6FFF)' }}
            />
          </div>
        </div>

        {/* 采样（窄卡片下隐藏，信息已并入副标题） */}
        <div className="hidden 2xl:block w-[120px] flex-shrink-0 mono text-[11px] text-[var(--text-2)]">
          T={p.temperature} · max={p.max_tokens}
        </div>

        {/* 启用 */}
        <div className="w-[46px] flex justify-center">
          <Switch size="small" checked={p.enabled} onChange={v => toggle(p, v)} />
        </div>

        {/* 操作 */}
        <div className="flex items-center gap-2 w-[88px] justify-end">
          <button
            type="button"
            onClick={() => openEdit(p)}
            className="text-[11.5px] text-brand-light bg-transparent border-none cursor-pointer hover:underline"
          >
            编辑
          </button>
          <button
            type="button"
            onClick={() => remove(p)}
            className="text-[11.5px] bg-transparent border-none cursor-pointer hover:underline"
            style={{ color: '#f87171' }}
          >
            删除
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="w-full">
      {/* 标题区 */}
      <div className="flex items-start mb-5">
        <div>
          <h1 className="text-[20px] font-semibold m-0 leading-tight">模型与供应商</h1>
          <div className="text-[12px] text-[var(--text-3)] mt-1">
            供应商预设 · 极简参数 · 模型上限只读（聊天侧实时统计并自动压缩）
          </div>
        </div>

        <div className="ml-auto">
          <GlareHover
            width="124px"
            height="34px"
            background="linear-gradient(135deg,#7056F8,#8B6FFF)"
            borderRadius="10px"
            borderColor="transparent"
            glareColor="#ffffff"
            glareOpacity={0.32}
            glareSize={140}
            transitionDuration={520}
            className="!cursor-pointer"
          >
            <button
              type="button"
              onClick={() => openEdit()}
              className="w-full h-full flex items-center justify-center gap-1.5 bg-transparent border-none cursor-pointer text-[12.5px] text-white"
            >
              <Icon name="add" size={13} color="#fff" />
              添加模型
            </button>
          </GlareHover>
        </div>
      </div>

      {/* 列表 */}
      <CardList
        items={providers}
        getKey={p => p.id}
        columns={2}
        renderItem={p => renderCard(p)}
        empty={
          <div className="flex flex-col items-center gap-2">
            <Icon name="cpu" size={26} className="text-[var(--text-3)]" />
            <span className="text-[13px] text-[var(--text-2)]">还没有配置任何模型</span>
            <span className="text-[11.5px] text-[var(--text-3)]">
              选择供应商 → 填 API Key → 选模型，30 秒完成接入
            </span>
            <button
              type="button"
              onClick={() => openEdit()}
              className="mt-1 px-3 h-8 rounded-lg border-none cursor-pointer text-[12px]"
              style={{ background: 'rgba(139,111,255,0.16)', color: 'var(--brand-light)' }}
            >
              添加第一个模型
            </button>
          </div>
        }
      />

      <div className="mt-3 text-[11px] text-[var(--text-3)] flex items-center gap-1.5">
        <Tooltip title="上下文窗口是模型自身的能力上限，不是请求参数；聊天侧可设置实际使用值。接近上限时先裁剪旧工具结果（70%），再摘要旧对话（85%）。">
          <span className="inline-flex items-center gap-1 cursor-help">
            <Icon name="info" size={11} />
            关于上下文上限
          </span>
        </Tooltip>
      </div>

      <ModelFormDialog
        open={open}
        provider={editing}
        onCancel={() => setOpen(false)}
        onSaved={() => {
          setOpen(false)
          config.loadProviders()
          message.success('配置已更新')
        }}
      />
    </div>
  )
}
