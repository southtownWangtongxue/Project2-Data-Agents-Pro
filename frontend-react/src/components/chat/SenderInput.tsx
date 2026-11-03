/**
 * SenderInput.tsx —— 输入区（2026-10-19 重构：结构化输入）
 *
 * 在原有「模式 / 搜索 / 思考 / 模型」基础上补齐五项能力：
 * 1. 词槽：功能应用里的输入模板 → 填槽 → 一键写入输入框（槽值随请求提交）
 * 2. 附件：回形针上传（POST /files），显示为上下文胶囊
 * 3. 长文本：粘贴超过 2000 字自动转成 .txt 附件，输入框不落大段文本
 * 4. 上下文引用：@表 / @文档 / @会话 / @图表 → 引用胶囊（随请求提交 references）
 * 5. @ 命令：输入 `@` 弹出统一选择器（技能 / MCP / 引用对象），键盘可操作
 *
 * 提交时由 store 统一装配 `{attachments, references, slots, skills, mcp_servers}`。
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { Prompts, Sender } from '@ant-design/x'
import { Tooltip } from 'antd'
import Icon from '@/components/bits/Icon'
import { api, apiUpload } from '@/api/client'
import { useChatStore } from '@/stores/chat'
import { useConfigStore, type InputTemplate } from '@/stores/config'
import ModelSelector from './ModelSelector'
import ModeSwitcher from './ModeSwitcher'
import CapabilityPanel from './CapabilityPanel'
import InputContextBar from './InputContextBar'

/** 粘贴文本超过该长度 → 自动转为附件，避免把大段内容塞进输入框与上下文 */
const LONG_TEXT_THRESHOLD = 2000

interface UploadedMeta {
  file_id: string
  name: string
  size: number
  ext: string
  kind?: 'file' | 'longtext'
}

export default function SenderInput() {
  const store = useChatStore()
  const config = useConfigStore()
  const [text, setText] = useState('')
  const [atOpen, setAtOpen] = useState(false)
  const [atQuery, setAtQuery] = useState('')
  /** 斜杠命令面板（内置 + 插件命令） */
  const [cmdOpen, setCmdOpen] = useState(false)
  const [cmdQuery, setCmdQuery] = useState('')
  const [uploading, setUploading] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!config.capabilities) config.loadCapabilities(store.mode)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const submit = (value: string) => {
    if (!value.trim()) return
    store.sendMessage(value.trim())
    setText('')
    setAtOpen(false)
  }

  /** 检测结尾的 `@query` / `/query`，分别驱动 @ 选择器与命令面板 */
  const onChange = (value: string) => {
    setText(value)
    const m = /(?:^|\s)@([^\s@]*)$/.exec(value)
    if (m) {
      setAtQuery(m[1])
      setAtOpen(true)
      if (!config.capabilities) config.loadCapabilities(store.mode)
    } else {
      setAtOpen(false)
    }

    const slash = /(?:^|\s)\/([^\s/]*)$/.exec(value)
    if (slash) {
      setCmdQuery(slash[1])
      setCmdOpen(true)
      if (!config.capabilities) config.loadCapabilities(store.mode)
    } else {
      setCmdOpen(false)
    }
  }

  /** 选中命令：把 `/cmd` 替换成模板（{{args}} 留空由用户补全），并记录 command id */
  const applyCommand = (id: string, template: string) => {
    const body = (template || '').replace(/\{\{args\}\}/g, '').trim()
    setText(prev => prev.replace(/(^|\s)\/([^\s/]*)$/, (_m, p1) => `${p1}${body}`))
    store.setCommand(id)
    setCmdOpen(false)
    setCmdQuery('')
  }

  /** 删掉结尾的 @query（选择后回填胶囊，不留裸命令） */
  const stripAtToken = () => {
    setText(prev => prev.replace(/(^|\s)@([^\s@]*)$/, '$1'))
    setAtOpen(false)
    setAtQuery('')
  }

  const uploadFile = useCallback(async (file: File) => {
    setUploading(true)
    try {
      const meta = await apiUpload<UploadedMeta>('/files', file)
      store.addAttachment({
        fileId: meta.file_id,
        name: meta.name,
        size: meta.size,
        ext: meta.ext,
        kind: 'file',
      })
    } catch (e) {
      console.error('[sender] 附件上传失败:', e)
    } finally {
      setUploading(false)
    }
  }, [store])

  /** 长文本自动转附件（粘贴超阈值） */
  const onPaste = useCallback(async (e: React.ClipboardEvent) => {
    const pasted = e.clipboardData.getData('text')
    if (pasted.length < LONG_TEXT_THRESHOLD) return
    e.preventDefault()
    setUploading(true)
    try {
      const meta = await api<UploadedMeta>('/files/longtext', {
        method: 'POST',
        body: { text: pasted, name: `粘贴文本-${new Date().toISOString().slice(11, 19)}.txt` },
      })
      store.addAttachment({
        fileId: meta.file_id,
        name: meta.name,
        size: meta.size,
        ext: meta.ext,
        kind: 'longtext',
      })
    } catch (err) {
      console.error('[sender] 长文本转附件失败:', err)
    } finally {
      setUploading(false)
    }
  }, [store])

  /** 模板应用：替换 {{key}} 并登记词槽 */
  const applyTemplate = (tpl: InputTemplate, values: Record<string, string>) => {
    const rendered = tpl.template.replace(/\{\{(\w+)\}\}/g, (_all, key: string) => values[key] || `{{${key}}}`)
    setText(rendered)
    Object.entries(values).forEach(([k, v]) => store.setSlot(k, v))
  }

  const suggestions = store.suggestions.slice(0, 4)
  const showPrompts = !store.isLoading && text.length === 0 && suggestions.length > 0

  const thinkingSwitch = (
    <Sender.Switch
      value={store.thinking}
      onChange={v => store.setThinking(v)}
      disabled={!store.thinkingCapable}
      icon={<Icon name="brain" size={15} />}
    >
      深度思考
    </Sender.Switch>
  )

  /* ── @ 选择器数据 ── */
  const q = atQuery.toLowerCase()
  const skillHits = (config.capabilities?.skills || [])
    .filter(s => s.enabled && (!q || s.name.toLowerCase().includes(q) || s.id.toLowerCase().includes(q)))
    .slice(0, 4)
  const mcpHits = (config.capabilities?.mcp_servers || [])
    .filter(s => s.enabled && (!q || s.name.toLowerCase().includes(q) || s.id.toLowerCase().includes(q)))
    .slice(0, 3)
  /* 插件子代理（@Agent）：按名称/id 过滤 */
  const agentHits = (config.capabilities?.agents || [])
    .filter(a => !q || a.name.toLowerCase().includes(q) || a.id.toLowerCase().includes(q))
    .slice(0, 4)

  /* ── 斜杠命令数据 ── */
  const cq = cmdQuery.toLowerCase()
  const commandHits = (config.capabilities?.commands || [])
    .filter(c => !cq || c.name.toLowerCase().includes(cq) || c.id.toLowerCase().includes(cq)
      || (c.description || '').toLowerCase().includes(cq))
    .slice(0, 6)

  const cmdMenu = cmdOpen && (
    <div
      className="absolute z-50 rounded-xl p-1.5 shadow-2xl"
      style={{
        bottom: 'calc(100% + 6px)',
        left: 12,
        minWidth: 300,
        maxWidth: 380,
        background: 'var(--cockpit-700)',
        border: '1px solid var(--border)',
      }}
    >
      <div className="text-[10px] uppercase tracking-wider text-[var(--text-3)] px-2 py-1">
        命令（{cmdQuery || '全部'}）
      </div>
      {commandHits.map(c => (
        <button
          key={c.id}
          type="button"
          onClick={() => applyCommand(c.id, c.template || '')}
          className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg border-none bg-transparent cursor-pointer text-left hover:bg-white/[0.06]"
        >
          <Icon name="command" size={12} color="var(--brand-light)" />
          <span className="text-[12.5px] text-[var(--text-1)] mono">{c.name}</span>
          <span className="ml-auto text-[10.5px] text-[var(--text-3)] truncate max-w-[150px]">{c.description}</span>
        </button>
      ))}
      {commandHits.length === 0 && (
        <div className="px-2 py-3 text-[12px] text-[var(--text-3)]">没有匹配的命令</div>
      )}
    </div>
  )
  /* 引用类型始终全部展示:用户先打 `@名称` 再选类型(如 @chat_sessions → 数据表),
     query 只用于过滤技能/MCP,不用于过滤类型本身 */
  const refTypes = (config.capabilities?.reference_sources || []).slice(0, 4)

  const atMenu = atOpen && (
    <div
      className="absolute z-50 rounded-xl p-1.5 shadow-2xl"
      style={{
        bottom: 'calc(100% + 6px)',
        left: 12,
        minWidth: 280,
        maxWidth: 360,
        background: 'var(--cockpit-700)',
        border: '1px solid var(--border)',
      }}
    >
      {refTypes.length > 0 && (
        <div className="text-[10px] uppercase tracking-wider text-[var(--text-3)] px-2 py-1">引用（{atQuery || '输入名称'}）</div>
      )}
      {refTypes.map(r => (
        <button
          key={r.type}
          type="button"
          onClick={() => {
            store.addReference({ type: r.type, id: atQuery || undefined, label: atQuery || r.label })
            stripAtToken()
          }}
          className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg border-none bg-transparent cursor-pointer text-left hover:bg-white/[0.06]"
        >
          <Icon name="target" size={12} color="var(--brand-light)" />
          <span className="text-[12.5px] text-[var(--text-1)]">@{r.label}{atQuery ? `:${atQuery}` : ''}</span>
          <span className="ml-auto text-[10.5px] text-[var(--text-3)] truncate max-w-[120px]">{r.hint}</span>
        </button>
      ))}

      {skillHits.length > 0 && (
        <div className="text-[10px] uppercase tracking-wider text-[var(--text-3)] px-2 py-1">技能</div>
      )}
      {skillHits.map(s => (
        <button
          key={s.id}
          type="button"
          onClick={() => { store.toggleSkill(s.id); stripAtToken() }}
          className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg border-none bg-transparent cursor-pointer text-left hover:bg-white/[0.06]"
        >
          <Icon name="magic" size={12} color="var(--brand-light)" />
          <span className="text-[12.5px] text-[var(--text-1)]">{s.name}</span>
          <span className="ml-auto text-[10.5px] text-[var(--text-3)]">{s.runnable ? '可执行' : '仅提示'}</span>
        </button>
      ))}

      {mcpHits.length > 0 && (
        <div className="text-[10px] uppercase tracking-wider text-[var(--text-3)] px-2 py-1">MCP</div>
      )}
      {mcpHits.map(m => (
        <button
          key={m.id}
          type="button"
          onClick={() => { store.toggleMcpServer(m.id); stripAtToken() }}
          className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg border-none bg-transparent cursor-pointer text-left hover:bg-white/[0.06]"
        >
          <Icon name="command" size={12} color="var(--brand-light)" />
          <span className="text-[12.5px] text-[var(--text-1)]">{m.name}</span>
        </button>
      ))}

      {agentHits.length > 0 && (
        <div className="text-[10px] uppercase tracking-wider text-[var(--text-3)] px-2 py-1">Agent 代理</div>
      )}
      {agentHits.map(a => (
        <button
          key={a.id}
          type="button"
          onClick={() => { store.toggleAgent(a.id); stripAtToken() }}
          className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg border-none bg-transparent cursor-pointer text-left hover:bg-white/[0.06]"
        >
          <Icon name="stack" size={12} color="var(--brand-light)" />
          <span className="text-[12.5px] text-[var(--text-1)]">{a.name}</span>
          {a.plugin && <span className="ml-auto text-[10px] text-[var(--text-3)]">{a.plugin}</span>}
        </button>
      ))}

      {refTypes.length === 0 && skillHits.length === 0 && mcpHits.length === 0 && agentHits.length === 0 && (
        <div className="px-2 py-3 text-[12px] text-[var(--text-3)]">没有匹配的引用或能力</div>
      )}
    </div>
  )

  const header = (
    <div className="flex items-center gap-2 flex-wrap px-1 pt-2 pb-1">
      <ModeSwitcher />
      <Sender.Switch
        value={store.webSearch}
        onChange={v => store.setWebSearch(v)}
        icon={<Icon name="globe" size={15} />}
      >
        智能搜索
      </Sender.Switch>
      {store.thinkingCapable ? thinkingSwitch : (
        <Tooltip
          title={store.model
            ? `模型「${store.model}」在配置中心被标记为不支持思考；可在「模型配置 → 高级配置 → 思考模式」开启`
            : '当前模型不具备深度思考能力，切换支持思考的模型后可开启'}
        >
          <span className="inline-flex cursor-not-allowed opacity-60">{thinkingSwitch}</span>
        </Tooltip>
      )}
      <CapabilityPanel onApplyTemplate={applyTemplate} />
      <button
        type="button"
        onClick={() => fileRef.current?.click()}
        disabled={uploading}
        title="上传附件"
        className="flex items-center gap-1.5 h-8 px-2.5 text-[12px] rounded-full border-none cursor-pointer bg-transparent text-[var(--text-2)] hover:bg-white/[0.05] hover:text-[var(--text-1)] disabled:opacity-50"
      >
        <Icon name={uploading ? 'loader' : 'attachment'} size={14} className={uploading ? 'animate-spin' : ''} />
        附件
      </button>
      <div className="ml-auto">
        <ModelSelector />
      </div>
    </div>
  )

  return (
    <div className="w-full px-4 pt-2 pb-1 flex flex-col items-center gap-2" onPaste={onPaste}>
      <input
        ref={fileRef}
        type="file"
        className="hidden"
        onChange={e => {
          const f = e.target.files?.[0]
          if (f) uploadFile(f)
          e.currentTarget.value = ''
        }}
      />

      {showPrompts && (
        <Prompts
          className="w-full"
          style={{ maxWidth: 840 }}
          items={suggestions.map(s => ({
            key: s,
            description: s,
            icon: <Icon name="sparkles" size={15} color="var(--brand-light)" />,
          }))}
          onItemClick={info => submit(String(info.data.description || ''))}
          styles={{ item: { padding: '6px 12px', flex: 1, minWidth: 0 } }}
        />
      )}

      {/* 上下文胶囊：技能 / MCP / 词槽 / 引用 / 附件 */}
      <InputContextBar />

      <div className="relative w-full flex justify-center" style={{ maxWidth: 840 }}>
        {atMenu}
        {cmdMenu}
        <Sender
          className="w-full"
          style={{ maxWidth: 840 }}
          value={text}
          onChange={onChange}
          onSubmit={submit}
          onCancel={() => store.cancelGeneration()}
          loading={store.isLoading}
          placeholder="输入问题，Enter 发送；输入 @ 引用表/文档/技能/Agent，输入 / 使用命令"
          autoSize={{ minRows: 2, maxRows: 6 }}
          header={header}
          submitType="enter"
        />
      </div>
      {!config.loaded && <span className="sr-only">模型配置加载中</span>}
    </div>
  )
}
