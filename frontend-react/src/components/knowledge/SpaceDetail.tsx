import { useRef, useState } from 'react'
import { App, Button, Empty, Input, Select, Table, Tabs, Tag } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import Icon from '@/components/bits/Icon'
import KnowledgeSearchPanel from './KnowledgeSearchPanel'
import { useKnowledgeStore, type KbAudit, type KbDocument, type KbMember, type KbSpace, type KbVersion, type SpaceRole } from '@/stores/knowledge'

const roleLabel: Record<string, string> = {
  viewer: '只读', editor: '编辑', publisher: '发布', owner: '所有者',
}
const typeLabel: Record<string, string> = {
  personal: '个人', team: '团队', org: '组织',
}
const canEdit = (role: string) => ['editor', 'publisher', 'owner'].includes(role)
const canPublish = (role: string) => ['publisher', 'owner'].includes(role)

function Stat({ label, value, accent }: { label: string; value: string | number; accent?: string }) {
  return (
    <div className="rounded-xl border p-4" style={{ borderColor: 'var(--border)', background: 'var(--panel)' }}>
      <div className="text-[11px] uppercase tracking-wider text-[var(--text-3)]">{label}</div>
      <div className="mt-2 text-[20px] font-semibold" style={{ color: accent || 'var(--text-1)' }}>{value}</div>
    </div>
  )
}

function DocumentTable({ space }: { space: KbSpace }) {
  const { documents, busy, archiveDocument, deleteDocument, uploadDocument } = useKnowledgeStore()
  const fileRef = useRef<HTMLInputElement>(null)
  const { message } = App.useApp()
  const columns: ColumnsType<KbDocument> = [
    { title: '标题', dataIndex: 'title', ellipsis: true },
    {
      title: '来源', dataIndex: 'source_type', width: 90,
      render: v => <Tag color={v === 'wiki' ? 'purple' : 'blue'}>{v === 'wiki' ? 'Wiki' : '上传'}</Tag>,
    },
    { title: '状态', dataIndex: 'status', width: 100, render: v => <Tag>{v}</Tag> },
    { title: '版本', dataIndex: 'version', width: 140, ellipsis: true },
    {
      title: '操作', key: 'actions', width: 150,
      render: (_, row) => canPublish(space.role) ? (
        <div className="flex gap-2">
          <button type="button" className="text-[12px] text-[var(--text-3)] hover:text-[var(--brand-light)] bg-transparent border-none cursor-pointer"
            onClick={() => archiveDocument(space.id, row.id)}>归档</button>
          <button type="button" className="text-[12px] text-[var(--danger)] bg-transparent border-none cursor-pointer"
            onClick={() => deleteDocument(space.id, row.id)}>删除</button>
        </div>
      ) : <span className="text-[12px] text-[var(--text-3)]">—</span>,
    },
  ]
  return (
    <div className="space-y-3">
      {canEdit(space.role) && (
        <div className="flex items-center gap-2">
          <input ref={fileRef} type="file" className="hidden" accept=".pdf,.docx,.md,.txt,.py,.json,.csv"
            onChange={e => {
              const file = e.target.files?.[0]
              if (file) {
                uploadDocument(space.id, file)
                  .then(() => message.success('已上传并入库'))
                  .catch(err => message.error((err as Error).message))
              }
              e.target.value = ''
            }} />
          <Button icon={<Icon name="uploaded" size={13} />} loading={busy} onClick={() => fileRef.current?.click()}>
            上传文档
          </Button>
          <span className="text-[11.5px] text-[var(--text-3)]">上传后进入 uploads 版本，可直接被检索</span>
        </div>
      )}
      <Table rowKey="id" size="small" columns={columns} dataSource={documents} pagination={{ pageSize: 8 }} />
    </div>
  )
}

function MemberTable({ space }: { space: KbSpace }) {
  const { members, busy, addMember, removeMember } = useKnowledgeStore()
  const { message } = App.useApp()
  const [userName, setUserName] = useState('')
  const [role, setRole] = useState<SpaceRole>('viewer')
  const columns: ColumnsType<KbMember> = [
    { title: '用户', dataIndex: 'user_name' },
    { title: '角色', dataIndex: 'role', render: v => <Tag color={v === 'owner' ? 'purple' : 'default'}>{roleLabel[v] || v}</Tag> },
    {
      title: '操作', key: 'actions', width: 100,
      render: (_, row) => space.role === 'owner' && row.role !== 'owner' ? (
        <button type="button" className="text-[12px] text-[var(--danger)] bg-transparent border-none cursor-pointer"
          onClick={() => removeMember(space.id, row.user_name)}>移除</button>
      ) : null,
    },
  ]
  return (
    <div className="space-y-3">
      {space.role === 'owner' && (
        <div className="flex gap-2 flex-wrap">
          <Input value={userName} onChange={e => setUserName(e.target.value)} placeholder="用户名" style={{ width: 180 }} />
          <Select value={role} onChange={setRole} style={{ width: 120 }}
            options={Object.entries(roleLabel).map(([value, label]) => ({ value, label }))} />
          <Button type="primary" loading={busy} onClick={() => {
            if (userName.trim()) {
              addMember(space.id, userName.trim(), role)
                .then(() => setUserName(''))
                .catch(err => message.error((err as Error).message))
            }
          }}>添加成员</Button>
        </div>
      )}
      <Table rowKey="user_name" size="small" columns={columns} dataSource={members} pagination={false} />
    </div>
  )
}

function VersionTable({ space }: { space: KbSpace }) {
  const { versions, busy, rollback, publishWiki } = useKnowledgeStore()
  const { message } = App.useApp()
  const activeVersion = space.active_version
  const [version, setVersion] = useState('')
  const [commit, setCommit] = useState('')
  const columns: ColumnsType<KbVersion> = [
    { title: '版本', dataIndex: 'version', ellipsis: true },
    { title: 'Commit', dataIndex: 'commit_sha', width: 120, ellipsis: true },
    { title: '状态', dataIndex: 'status', width: 100, render: v => <Tag color={v === 'published' ? 'green' : v === 'failed' ? 'red' : 'default'}>{v}</Tag> },
    { title: '文档/片段', key: 'counts', width: 110, render: (_, r) => `${r.document_count}/${r.chunk_count}` },
    {
      title: '操作', key: 'actions', width: 100,
      render: (_, row) => row.version !== activeVersion && canPublish(space.role) ? (
        <button type="button" className="text-[12px] text-[var(--brand-light)] bg-transparent border-none cursor-pointer"
          onClick={() => rollback(space.id, row.version)}>回滚</button>
      ) : <span className="text-[12px] text-[var(--text-3)]">当前</span>,
    },
  ]
  return (
    <div className="space-y-3">
      {canPublish(space.role) && (
        <div className="flex gap-2 flex-wrap items-center">
          <Input value={version} onChange={e => setVersion(e.target.value)} placeholder="版本号，如 20261102-1" style={{ width: 220 }} />
          <Input value={commit} onChange={e => setCommit(e.target.value)} placeholder="Git commit（可选）" style={{ width: 220 }} />
          <Button type="primary" loading={busy} onClick={() => {
            if (version.trim()) {
              publishWiki(space.id, version.trim(), commit.trim())
                .then(() => message.success('Wiki 已发布'))
                .catch(err => message.error((err as Error).message))
            }
          }}>发布 Wiki</Button>
        </div>
      )}
      <Table rowKey="version" size="small" columns={columns} dataSource={versions} pagination={false} />
    </div>
  )
}

export default function SpaceDetail({ space }: { space: KbSpace }) {
  const { audit } = useKnowledgeStore()
  const activeVersion = space.active_version
  const tabItems = [
    {
      key: 'overview', label: '概览', children: (
        <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
          <Stat label="文档" value={space.document_count} />
          <Stat label="当前版本" value={activeVersion || '未发布'} accent="var(--brand-light)" />
          <Stat label="空间类型" value={typeLabel[space.type] || space.type} />
          <Stat label="我的角色" value={roleLabel[space.role] || space.role} accent="var(--success)" />
        </div>
      ),
    },
    { key: 'documents', label: '文档', children: <DocumentTable space={space} /> },
    { key: 'members', label: '成员', children: <MemberTable space={space} /> },
    { key: 'versions', label: '版本与发布', children: <VersionTable space={space} /> },
    {
      key: 'audit', label: '审计', children: audit.length === 0 ? <Empty description="暂无审计记录" /> : (
        <Table rowKey="id" size="small" pagination={false} dataSource={audit}
          columns={[
            { title: '时间', dataIndex: 'created_at', width: 180 },
            { title: '操作人', dataIndex: 'actor', width: 120 },
            { title: '动作', dataIndex: 'action' },
            { title: '目标', key: 'target', render: (_, r: KbAudit) => `${r.target_type}:${r.target_id}` },
          ]} />
      ),
    },
    { key: 'search', label: '检索测试', children: <KnowledgeSearchPanel spaceId={space.id} /> },
  ]
  return <Tabs items={tabItems} />
}
