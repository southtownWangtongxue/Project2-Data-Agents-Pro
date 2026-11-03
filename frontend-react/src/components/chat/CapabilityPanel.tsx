/**
 * CapabilityPanel.tsx —— 输入框「功能应用」(2026-10-19)
 *
 * 三个分区，数据全部来自 `GET /config/capabilities`（与配置中心同源）：
 * 1. **输入模板（词槽）**：选中后展开槽位表单，填写完一键填入输入框；
 *    模板文本里的 `{{key}}` 会被替换成实际值。
 * 2. **技能（Skill）**：点击切换本轮是否启用（选中→提交时随请求下发，
 *    后端注册工具并在 SOP 中注入说明）。
 * 3. **MCP 服务**：同上，选中后后端为其加载工具（命名空间 mcp_{server}_{tool}）。
 */
import { useMemo, useState } from 'react'
import { Popover } from 'antd'
import Icon from '@/components/bits/Icon'
import { useChatStore } from '@/stores/chat'
import { useConfigStore, type InputTemplate } from '@/stores/config'

interface Props {
  /** 模板应用回调：由 SenderInput 负责写入输入框并把词槽登记到 store */
  onApplyTemplate: (tpl: InputTemplate, values: Record<string, string>) => void
}

export default function CapabilityPanel({ onApplyTemplate }: Props) {
  const config = useConfigStore()
  const store = useChatStore()
  const caps = config.capabilities
  const [open, setOpen] = useState(false)
  const [activeTpl, setActiveTpl] = useState<InputTemplate | null>(null)
  const [values, setValues] = useState<Record<string, string>>({})

  const skills = useMemo(() => (caps?.skills || []).filter(s => s.enabled), [caps])
  const mcps = useMemo(() => (caps?.mcp_servers || []).filter(s => s.enabled), [caps])
  const templates = caps?.templates || []

  const pickTemplate = (tpl: InputTemplate) => {
    setActiveTpl(tpl)
    const init: Record<string, string> = {}
    for (const slot of tpl.slots) init[slot.key] = slot.default || ''
    setValues(init)
  }

  const apply = () => {
    if (!activeTpl) return
    onApplyTemplate(activeTpl, values)
    setOpen(false)
    setActiveTpl(null)
  }

  const sectionTitle = (text: string) => (
    <div className="text-[10.5px] uppercase tracking-wider text-[var(--text-3)] px-1 pt-1 pb-0.5">{text}</div>
  )

  const body = (
    <div className="w-[320px] max-h-[420px] overflow-y-auto space-y-1" onClick={e => e.stopPropagation()}>
      {templates.length > 0 && (
        <>
          {sectionTitle('输入模板（词槽）')}
          {!activeTpl && templates.map(t => (
            <button
              key={t.id}
              type="button"
              onClick={() => pickTemplate(t)}
              className="w-full flex items-start gap-2 px-2 py-1.5 rounded-lg border-none bg-transparent cursor-pointer text-left hover:bg-white/[0.05]"
            >
              <Icon name={(t.icon as never) || 'fileText'} size={13} className="mt-0.5 text-[var(--brand-light)]" />
              <span className="min-w-0">
                <span className="block text-[12.5px] text-[var(--text-1)]">{t.name}</span>
                <span className="block text-[11px] text-[var(--text-3)] truncate">{t.description || t.template}</span>
              </span>
            </button>
          ))}
          {activeTpl && (
            <div className="px-2 py-1.5 rounded-lg" style={{ background: 'rgba(255,255,255,0.04)' }}>
              <div className="flex items-center justify-between mb-1">
                <span className="text-[12px] text-[var(--text-1)]">{activeTpl.name}</span>
                <button
                  type="button"
                  onClick={() => setActiveTpl(null)}
                  className="text-[11px] text-[var(--text-3)] bg-transparent border-none cursor-pointer"
                >
                  返回
                </button>
              </div>
              <div className="space-y-1.5">
                {activeTpl.slots.map(slot => (
                  <div key={slot.key}>
                    <div className="text-[11px] text-[var(--text-3)] mb-0.5">
                      {slot.label}{slot.required ? ' *' : ''}
                    </div>
                    {slot.options?.length ? (
                      <div className="flex flex-wrap gap-1">
                        {slot.options.map(opt => (
                          <button
                            key={opt}
                            type="button"
                            onClick={() => setValues(v => ({ ...v, [slot.key]: opt }))}
                            className="px-2 py-0.5 rounded-md text-[11.5px] border-none cursor-pointer"
                            style={{
                              background: values[slot.key] === opt ? 'rgba(109,94,246,0.22)' : 'rgba(255,255,255,0.05)',
                              color: values[slot.key] === opt ? 'var(--brand-light)' : 'var(--text-2)',
                            }}
                          >
                            {opt}
                          </button>
                        ))}
                      </div>
                    ) : slot.multiline ? (
                      <textarea
                        value={values[slot.key] || ''}
                        onChange={e => setValues(v => ({ ...v, [slot.key]: e.target.value }))}
                        placeholder={slot.placeholder}
                        rows={3}
                        className="w-full px-2 py-1 rounded-md text-[12px] bg-transparent outline-none resize-y"
                        style={{ border: '1px solid var(--border)', color: 'var(--text-1)' }}
                      />
                    ) : (
                      <input
                        value={values[slot.key] || ''}
                        onChange={e => setValues(v => ({ ...v, [slot.key]: e.target.value }))}
                        placeholder={slot.placeholder}
                        className="w-full px-2 py-1 rounded-md text-[12px] bg-transparent outline-none"
                        style={{ border: '1px solid var(--border)', color: 'var(--text-1)' }}
                      />
                    )}
                  </div>
                ))}
              </div>
              <button
                type="button"
                onClick={apply}
                disabled={activeTpl.slots.some(s => s.required && !String(values[s.key] || '').trim())}
                className="mt-2 w-full h-7 rounded-md text-[12px] border-none cursor-pointer disabled:opacity-40"
                style={{ background: 'rgba(109,94,246,0.9)', color: '#fff' }}
              >
                填入输入框
              </button>
            </div>
          )}
        </>
      )}

      {skills.length > 0 && (
        <>
          {sectionTitle('技能')}
          {skills.map(s => {
            const on = store.skills.includes(s.id)
            return (
              <button
                key={s.id}
                type="button"
                onClick={() => store.toggleSkill(s.id)}
                className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg border-none cursor-pointer text-left"
                style={{ background: on ? 'rgba(109,94,246,0.12)' : 'transparent' }}
              >
                <span
                  className="w-3.5 h-3.5 rounded flex items-center justify-center flex-shrink-0"
                  style={{
                    border: `1px solid ${on ? 'var(--brand-light)' : 'var(--border)'}`,
                    background: on ? 'var(--brand-light)' : 'transparent',
                  }}
                >
                  {on && <Icon name="check" size={9} color="#0b0b0d" />}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5">
                    <span className="text-[12.5px] text-[var(--text-1)]">{s.name}</span>
                    {!s.runnable && (
                      <span className="text-[9.5px] px-1 rounded text-[var(--text-3)]" style={{ background: 'rgba(255,255,255,0.06)' }}>
                        仅提示
                      </span>
                    )}
                  </span>
                  <span className="block text-[11px] text-[var(--text-3)] truncate">{s.description}</span>
                </span>
              </button>
            )
          })}
        </>
      )}

      {mcps.length > 0 && (
        <>
          {sectionTitle('MCP 服务')}
          {mcps.map(m => {
            const on = store.mcpServers.includes(m.id)
            return (
              <button
                key={m.id}
                type="button"
                onClick={() => store.toggleMcpServer(m.id)}
                className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg border-none cursor-pointer text-left"
                style={{ background: on ? 'rgba(109,94,246,0.12)' : 'transparent' }}
              >
                <span
                  className="w-3.5 h-3.5 rounded flex items-center justify-center flex-shrink-0"
                  style={{
                    border: `1px solid ${on ? 'var(--brand-light)' : 'var(--border)'}`,
                    background: on ? 'var(--brand-light)' : 'transparent',
                  }}
                >
                  {on && <Icon name="check" size={9} color="#0b0b0d" />}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[12.5px] text-[var(--text-1)]">{m.name}</span>
                  <span className="block text-[11px] text-[var(--text-3)] truncate">{m.description}</span>
                </span>
              </button>
            )
          })}
        </>
      )}

      {templates.length === 0 && skills.length === 0 && mcps.length === 0 && (
        <div className="px-2 py-4 text-[12px] text-[var(--text-3)] text-center">暂无可用能力，请到配置中心添加</div>
      )}
    </div>
  )

  return (
    <Popover
      content={body}
      trigger="click"
      placement="topLeft"
      arrow={false}
      open={open}
      onOpenChange={v => {
        setOpen(v)
        if (v) config.loadCapabilities(store.mode)
      }}
      overlayClassName="model-runtime-popover"
    >
      <button
        type="button"
        className="flex items-center gap-1.5 h-8 px-2.5 text-[12px] rounded-full border-none cursor-pointer transition-colors bg-transparent text-[var(--text-2)] hover:bg-white/[0.05] hover:text-[var(--text-1)]"
      >
        <Icon name="magic" size={14} />
        功能应用
      </button>
    </Popover>
  )
}
