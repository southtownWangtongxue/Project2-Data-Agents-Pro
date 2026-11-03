/**
 * InputContextBar.tsx —— 输入框上方的「上下文胶囊」区(2026-10-19)
 *
 * 展示本轮将随消息提交的结构化载荷：
 * - 技能 / MCP：显式启用的能力（可单个移除）
 * - 词槽：模板填充结果（key=value）
 * - 引用：@表 / @文档 / @会话 / @图表
 * - 附件：上传文件与「长文本附件」
 *
 * 设计意义：让用户**提交前就能看到**模型会拿到什么，避免"为什么它不知道
 * 我引用的表"这类黑箱感。
 */
import Icon from '@/components/bits/Icon'
import { useChatStore } from '@/stores/chat'
import { useConfigStore } from '@/stores/config'

const REF_LABEL: Record<string, string> = {
  table: '表',
  doc: '文档',
  message: '消息',
  chart: '图表',
  file: '文件',
  metric: '指标',
}

function Chip({
  icon, text, onRemove, tone = 'default',
}: {
  icon?: React.ReactNode
  text: string
  onRemove?: () => void
  tone?: 'default' | 'brand'
}) {
  return (
    <span
      className="inline-flex items-center gap-1 max-w-[240px] px-2 py-0.5 rounded-full text-[11.5px]"
      style={{
        background: tone === 'brand' ? 'rgba(139,123,255,0.14)' : 'rgba(255,255,255,0.05)',
        border: '1px solid var(--border)',
        color: tone === 'brand' ? 'var(--brand-light)' : 'var(--text-2)',
      }}
      title={text}
    >
      {icon}
      <span className="truncate">{text}</span>
      {onRemove && (
        <button
          type="button"
          onClick={onRemove}
          aria-label={`移除 ${text}`}
          className="border-none bg-transparent cursor-pointer p-0 ml-0.5 flex items-center text-[var(--text-3)] hover:text-[var(--text-1)]"
        >
          <Icon name="close" size={10} />
        </button>
      )}
    </span>
  )
}

export default function InputContextBar() {
  const store = useChatStore()
  const caps = useConfigStore(s => s.capabilities)
  const { attachments, references, slots, skills, mcpServers, agents, command } = store

  const skillName = (id: string) => caps?.skills.find(s => s.id === id)?.name || id
  const mcpName = (id: string) => caps?.mcp_servers.find(s => s.id === id)?.name || id
  const agentName = (id: string) => caps?.agents?.find(a => a.id === id)?.name || id
  const commandName = (id: string) => caps?.commands?.find(c => c.id === id)?.name || `/${id}`
  const slotPairs = Object.entries(slots).filter(([, v]) => String(v).trim())

  const empty =
    attachments.length === 0 && references.length === 0 &&
    slotPairs.length === 0 && skills.length === 0 && mcpServers.length === 0 &&
    agents.length === 0 && !command
  if (empty) return null

  return (
    <div className="w-full flex flex-wrap items-center gap-1.5" style={{ maxWidth: 840 }}>
      {skills.map(id => (
        <Chip
          key={`skill-${id}`}
          tone="brand"
          icon={<Icon name="magic" size={11} />}
          text={`技能 · ${skillName(id)}`}
          onRemove={() => store.toggleSkill(id)}
        />
      ))}
      {mcpServers.map(id => (
        <Chip
          key={`mcp-${id}`}
          tone="brand"
          icon={<Icon name="command" size={11} />}
          text={`MCP · ${mcpName(id)}`}
          onRemove={() => store.toggleMcpServer(id)}
        />
      ))}
      {agents.map(id => (
        <Chip
          key={`agent-${id}`}
          tone="brand"
          icon={<Icon name="stack" size={11} />}
          text={`Agent · ${agentName(id)}`}
          onRemove={() => store.toggleAgent(id)}
        />
      ))}
      {command && (
        <Chip
          key="cmd"
          tone="brand"
          icon={<Icon name="command" size={11} />}
          text={`命令 · ${commandName(command)}`}
          onRemove={() => store.setCommand(null)}
        />
      )}
      {slotPairs.map(([k, v]) => (
        <Chip key={`slot-${k}`} text={`${k}=${v}`} />
      ))}
      {references.map((r, i) => (
        <Chip
          key={`ref-${r.type}-${r.id || r.label}-${i}`}
          icon={<Icon name="target" size={11} />}
          text={`@${REF_LABEL[r.type] || r.type}:${r.label}`}
          onRemove={() => store.removeReference(i)}
        />
      ))}
      {attachments.map(a => (
        <Chip
          key={`att-${a.fileId}`}
          icon={<Icon name={a.kind === 'longtext' ? 'fileText' : 'attachment'} size={11} />}
          text={`${a.name}（${Math.max(1, Math.round(a.size / 1024))}KB）`}
          onRemove={() => store.removeAttachment(a.fileId)}
        />
      ))}
    </div>
  )
}
