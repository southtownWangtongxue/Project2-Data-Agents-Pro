/**
 * ModelFormDialog —— 极简模型配置弹窗（2026-10-20 重构）
 *
 * 对齐 WorkBuddy「添加模型」流程，把配置步骤压到最短：
 *   供应商（5 家预设 + 自定义）→ API Key（含测试连接）→ 模型名称（可搜索）
 *   → 温度 / 最大输出 → 只读「模型最大上下文」→ 高级配置（折叠）
 *
 * 刻意去掉：显示名称、模型标识、top_p、推理输出、上下文窗口可编辑。
 * - id 由后端按模型名自动生成；name 用模型名兜底
 * - 上下文窗口是模型硬上限（只读）；聊天侧可调实际使用值并实时统计
 */
import { useEffect, useMemo, useState } from 'react'
import { App, AutoComplete, Button, Collapse, Form, Input, InputNumber, Modal, Select, Switch, Tooltip } from 'antd'
import Icon from '@/components/bits/Icon'
import { useConfigStore, type LlmProvider, type LlmVendor } from '@/stores/config'

interface Props {
  open: boolean
  /** null = 新增 */
  provider: LlmProvider | null
  onCancel: () => void
  onSaved: () => void
}

interface FormValues {
  vendor: string
  api_base: string
  api_key: string
  model: string
  temperature: number
  max_tokens: number
  tools: boolean
  image_input: boolean
  thinking_mode: boolean
  raw_protocol: boolean
}

const fmtWindow = (n?: number) => {
  if (!n) return '—'
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n % 1_000_000 === 0 ? 0 : 1)}M`
  if (n >= 1000) return `${Math.round(n / 1000)}K`
  return String(n)
}

/** 每个高级开关的说明（hover 展示） */
const CAP_TIPS = {
  tools: '允许模型调用智能体运行时暴露出来的工具和函数。',
  image: '允许在聊天时向该模型发送图片附件。',
  thinking: '将该模型标记为思考模型，客户端会据此开启深度思考开关。',
  raw: '开启后直接使用填写的接口地址，不再自动补全 /chat/completions 路径。适用于代理层或服务端已自行处理协议的场景。',
}

export default function ModelFormDialog({ open, provider, onCancel, onSaved }: Props) {
  const { message } = App.useApp()
  const config = useConfigStore()
  const [form] = Form.useForm<FormValues>()
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<{ ok: boolean; text: string } | null>(null)
  const [discovered, setDiscovered] = useState<string[]>([])
  const [err, setErr] = useState('')

  const vendorId = Form.useWatch('vendor', form)
  const vendor: LlmVendor | undefined = useMemo(
    () => config.vendors.find(v => v.id === vendorId),
    [config.vendors, vendorId],
  )

  /* 模型硬上限（展示与保存共用）：
     1) 非「自定义」供应商的预设上限（智谱 200K / Kimi 128K …）
     2) 编辑已有模型时的自身上限（可能是 1M）
     3) 兜底 1M
     ⚠️ 自定义供应商不能拿预设值压住自身上限，否则保存会把 1M 写回 192K。 */
  const maxCtx = (vendor && vendor.id !== 'custom' ? vendor.default_max_context : 0)
    || provider?.max_context_window
    || 1_000_000

  const modelOptions = useMemo(() => {
    const list = [...(vendor?.default_models || []), ...discovered]
    return Array.from(new Set(list)).filter(Boolean).map(m => ({ value: m, label: m }))
  }, [vendor, discovered])

  /* ⚠️ 依赖只放 open / 记录 id：`config` 与 `provider` 的引用会随 store 更新
     变化（loadVendors、providers 重新归一化），若把它们放进依赖，effect 会在
     用户选择供应商后被重新执行 → 把 vendor 重置回「自定义」，
     表现为「下拉选项点了没反应」（2026-10-20 实测）。 */
  const editingId = provider?.id ?? '__new__'
  useEffect(() => {
    if (!open) return
    config.loadVendors()
    setTestResult(null)
    setErr('')
    const p = provider
    form.setFieldsValue({
      vendor: p?.vendor || 'custom',
      api_base: p?.api_base || '',
      api_key: p?.key_mode === 'direct' ? p?.api_key || '' : '',
      model: p?.model || '',
      temperature: p?.temperature ?? 0.6,
      max_tokens: p?.max_tokens ?? 4096,
      tools: p?.capabilities?.tools ?? true,
      image_input: p?.capabilities?.image_input ?? false,
      thinking_mode: p?.thinking_mode ?? true,
      raw_protocol: (p?.protocol || 'openai') === 'raw',
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, editingId])

  /** 切换供应商：带入接口地址、协议、能力默认值 */
  const onVendorChange = (id: string) => {
    const v = config.vendors.find(x => x.id === id)
    if (!v) return
    setDiscovered([])
    form.setFieldsValue({
      api_base: v.api_base || form.getFieldValue('api_base') || '',
      tools: v.default_capabilities?.tools ?? true,
      image_input: v.default_capabilities?.image_input ?? false,
      thinking_mode: v.default_capabilities?.thinking ?? false,
      raw_protocol: v.protocol === 'raw',
    })
  }

  const runTest = async () => {
    const v = form.getFieldsValue()
    if (!v.api_base) { setTestResult({ ok: false, text: '请先填写接口地址' }); return }
    if (!v.model) { setTestResult({ ok: false, text: '请先填写模型名称' }); return }
    setTesting(true)
    setTestResult(null)
    try {
      const res = await config.testConnection({
        api_base: v.api_base,
        api_key: v.api_key,
        api_key_env: provider?.api_key_env,
        key_mode: provider?.key_mode || 'direct',
        model: v.model,
        protocol: v.raw_protocol ? 'raw' : 'openai',
      })
      setTestResult({
        ok: res.ok,
        text: res.ok ? `连接成功 · ${res.latency_ms}ms（${res.method}）` : res.detail,
      })
      if (res.ok && res.models?.length) setDiscovered(res.models)
    } catch (e) {
      setTestResult({ ok: false, text: (e as Error).message || '测试失败' })
    } finally {
      setTesting(false)
    }
  }

  const save = async () => {
    const v = await form.validateFields()
    setSaving(true)
    setErr('')
    const payload: Partial<LlmProvider> = {
      ...(provider || {}),
      vendor: v.vendor,
      protocol: v.raw_protocol ? 'raw' : 'openai',
      api_base: v.api_base.trim(),
      api_key: v.api_key,
      key_mode: provider?.key_mode || 'direct',
      api_key_env: provider?.api_key_env || '',
      model: v.model.trim(),
      name: v.model.trim(),
      temperature: v.temperature,
      max_tokens: v.max_tokens,
      max_context_window: maxCtx,
      context_window: Math.min(provider?.context_window || maxCtx, maxCtx),
      thinking_mode: v.thinking_mode,
      capabilities: {
        tools: v.tools,
        image_input: v.image_input,
        // 推理输出已移除；保留字段仅作旧配置只读兼容
        thinking: false,
      },
      enabled: provider?.enabled ?? true,
      is_default: provider?.is_default ?? false,
      params: provider?.params || {},
    }
    try {
      const { api } = await import('@/api/client')
      if (provider) {
        await api(`/config/llm/${encodeURIComponent(provider.id)}`, { method: 'PUT', body: payload })
      } else {
        await api('/config/llm', { method: 'POST', body: payload })
      }
      message.success(provider ? '已保存' : '已新增模型')
      onSaved()
    } catch (e) {
      const text = (e as Error).message || '保存失败'
      setErr(text)
      message.error(text)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal
      open={open}
      title={provider ? '编辑模型' : '添加模型'}
      onCancel={onCancel}
      onOk={save}
      okText="保存"
      cancelText="取消"
      confirmLoading={saving}
      width={620}
    >
      <Form form={form} layout="vertical" className="pt-1">
        {/* 供应商 */}
        <Form.Item
          name="vendor"
          label={<span className="text-[12px] text-[var(--text-3)]">供应商（仅支持 OpenAI 兼容协议）</span>}
        >
          <Select
            size="large"
            onChange={onVendorChange}
            options={config.vendors.map(v => ({
              value: v.id,
              label: (
                <span className="flex items-center gap-2">
                  <span>{v.name}</span>
                  {v.id !== 'custom' && (
                    <span className="text-[10px] text-[var(--text-3)]">OpenAI 兼容</span>
                  )}
                </span>
              ),
            }))}
          />
        </Form.Item>

        {/* 接口地址：供应商预填，可改（自定义/代理场景必需） */}
        <Form.Item
          name="api_base"
          label={<span className="text-[12px] text-[var(--text-3)]">接口地址</span>}
          rules={[{ required: true, message: '请填写接口地址（到 /v1 层级）' }]}
        >
          <Input size="large" placeholder="https://open.bigmodel.cn/api/paas/v4" />
        </Form.Item>

        {/* API Key + 测试连接 */}
        <Form.Item label={<span className="text-[12px] text-[var(--text-3)]">API Key</span>}>
          <div className="flex items-center gap-2">
            <Form.Item name="api_key" noStyle>
              <Input.Password size="large" placeholder="输入你的 API Key" />
            </Form.Item>
            <Button size="large" onClick={runTest} loading={testing}>测试连接</Button>
          </div>
          {testResult && (
            <div
              className="flex items-center gap-1.5 mt-1.5 text-[12px]"
              style={{ color: testResult.ok ? 'var(--success)' : 'var(--danger)' }}
            >
              <Icon name={testResult.ok ? 'check' : 'warn'} size={12} />
              {testResult.text}
            </div>
          )}
        </Form.Item>

        {/* 模型名称 */}
        <Form.Item
          name="model"
          label={<span className="text-[12px] text-[var(--text-3)]">模型名称</span>}
          rules={[{ required: true, message: '请填写模型名称' }]}
        >
          <AutoComplete
            size="large"
            options={modelOptions}
            placeholder="选择或输入上游真实模型名，如 GLM-5.3"
            filterOption={(input, option) =>
              String(option?.value || '').toLowerCase().includes(input.toLowerCase())}
          />
        </Form.Item>

        {/* 温度 / 最大输出 / 只读上限 */}
        <div className="grid grid-cols-3 gap-x-3">
          <Form.Item name="temperature" label={<span className="text-[12px] text-[var(--text-3)]">温度</span>}>
            <InputNumber min={0} max={2} step={0.1} className="!w-full" size="large" />
          </Form.Item>
          <Form.Item name="max_tokens" label={<span className="text-[12px] text-[var(--text-3)]">最大输出</span>}>
            <InputNumber min={256} step={256} className="!w-full" size="large" />
          </Form.Item>
          <Form.Item
            label={
              <Tooltip title="模型支持的最大上下文长度，只读。聊天侧可配置实际使用值，接近上限时会自动压缩历史。">
                <span className="text-[12px] text-[var(--text-3)] cursor-help">模型最大上下文</span>
              </Tooltip>
            }
          >
            <div
              className="h-[40px] flex items-center px-3 rounded-lg mono text-[13px]"
              style={{ background: 'rgba(255,255,255,0.035)', border: '1px solid var(--border)', color: 'var(--text-2)' }}
            >
              {fmtWindow(maxCtx)}
            </div>
          </Form.Item>
        </div>

        {/* 高级配置（折叠） */}
        <Collapse
          ghost
          items={[{
            key: 'adv',
            label: <span className="text-[12.5px] text-[var(--text-2)]">高级配置</span>,
            children: (
              <div className="grid grid-cols-2 gap-x-4 gap-y-3">
                <div className="flex items-center gap-2">
                  <Form.Item name="tools" valuePropName="checked" noStyle>
                    <Switch size="small" />
                  </Form.Item>
                  <span className="text-[12.5px]">工具调用</span>
                  <Tooltip title={CAP_TIPS.tools}><Icon name="info" size={12} className="text-[var(--text-3)] cursor-help" /></Tooltip>
                </div>

                <div className="flex items-center gap-2">
                  <Form.Item name="image_input" valuePropName="checked" noStyle>
                    <Switch size="small" />
                  </Form.Item>
                  <span className="text-[12.5px]">图片输入</span>
                  <Tooltip title={CAP_TIPS.image}><Icon name="info" size={12} className="text-[var(--text-3)] cursor-help" /></Tooltip>
                </div>

                <div className="flex items-center gap-2">
                  <Form.Item name="thinking_mode" valuePropName="checked" noStyle>
                    <Switch size="small" />
                  </Form.Item>
                  <span className="text-[12.5px]">思考模式</span>
                  <Tooltip title={CAP_TIPS.thinking}><Icon name="info" size={12} className="text-[var(--text-3)] cursor-help" /></Tooltip>
                </div>

                <div className="flex items-center gap-2">
                  <Form.Item name="raw_protocol" valuePropName="checked" noStyle>
                    <Switch size="small" />
                  </Form.Item>
                  <span className="text-[12.5px]">自定义协议</span>
                  <Tooltip title={CAP_TIPS.raw}><Icon name="info" size={12} className="text-[var(--text-3)] cursor-help" /></Tooltip>
                </div>
              </div>
            ),
          }]}
        />

        {err && <div className="text-[12px] mt-2" style={{ color: 'var(--danger)' }}>{err}</div>}
      </Form>
    </Modal>
  )
}
