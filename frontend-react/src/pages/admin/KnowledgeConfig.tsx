/**
 * pages/admin/KnowledgeConfig.tsx —— 知识空间管理
 *
 * 空间列表 + 详情（文档/成员/版本/审计/检索测试）。
 * 角色由后端返回，前端只做展示与操作入口收敛，最终权限仍以 API 校验为准。
 */
import { useEffect, useState } from 'react'
import { App, Button, Empty, Input, Modal, Select, Spin, Tag } from 'antd'
import Icon from '@/components/bits/Icon'
import SpaceDetail from '@/components/knowledge/SpaceDetail'
import { useAuthStore } from '@/stores/auth'
import { useKnowledgeStore, type KbSpace } from '@/stores/knowledge'

const typeLabel: Record<string, string> = { personal: '个人', team: '团队', org: '组织' }
const roleLabel: Record<string, string> = {
  viewer: '只读', editor: '编辑', publisher: '发布', owner: '所有者',
}
const typeColor: Record<string, string> = { personal: 'blue', team: 'purple', org: 'gold' }

function SpaceCard({ space, active, onClick }: { space: KbSpace; active: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="text-left rounded-xl border p-4 transition-all cursor-pointer"
      style={{
        borderColor: active ? 'var(--brand)' : 'var(--border)',
        background: active ? 'rgba(109,94,246,0.12)' : 'var(--panel)',
        boxShadow: active ? '0 0 0 1px rgba(109,94,246,0.25)' : 'none',
      }}
    >
      <div className="flex items-center gap-2">
        <Tag color={typeColor[space.type]}>{typeLabel[space.type] || space.type}</Tag>
        <span className="font-medium text-[13px] text-[var(--text-1)] truncate">{space.name}</span>
        <span className="ml-auto text-[11px] text-[var(--text-3)]">{roleLabel[space.role] || space.role}</span>
      </div>
      <div className="mt-3 flex items-center gap-4 text-[11.5px] text-[var(--text-3)]">
        <span>{space.document_count} 个文档</span>
        <span className="truncate">版本 {space.active_version || '未发布'}</span>
      </div>
    </button>
  )
}

export default function KnowledgeConfig() {
  const auth = useAuthStore()
  const { message } = App.useApp()
  const {
    spaces, selectedId, loading, busy, error, loadSpaces, selectSpace, createSpace, clearError,
  } = useKnowledgeStore()
  const [createOpen, setCreateOpen] = useState(false)
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [type, setType] = useState<'team' | 'org'>('team')
  const isAdmin = auth.user?.user_type === '00'
  const selected = spaces.find(s => s.id === selectedId)

  useEffect(() => { loadSpaces() }, [loadSpaces])

  const submitCreate = async () => {
    if (!name.trim() || !slug.trim()) return
    await createSpace({ name: name.trim(), slug: slug.trim().toLowerCase(), type })
    setCreateOpen(false)
    setName('')
    setSlug('')
    setType('team')
    message.success('知识空间已创建')
  }

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-[1400px] mx-auto space-y-5">
        <div className="flex items-start gap-3">
          <div>
            <h1 className="m-0 text-[24px] font-semibold text-[var(--text-1)]">知识库</h1>
            <p className="mt-1 mb-0 text-[12.5px] text-[var(--text-3)]">
              共享 Wiki 与个人文档按空间隔离；检索始终按当前用户角色过滤。
            </p>
          </div>
          {isAdmin && (
            <Button className="ml-auto" type="primary" icon={<Icon name="add" size={13} />}
              onClick={() => setCreateOpen(true)}>新建空间</Button>
          )}
        </div>

        {error && (
          <div className="flex items-center gap-2 rounded-lg border px-3 py-2 text-[12px]"
            style={{ borderColor: 'rgba(239,68,68,0.35)', color: 'var(--danger)', background: 'rgba(239,68,68,0.06)' }}>
            <span className="flex-1">{error}</span>
            <button type="button" onClick={clearError} className="bg-transparent border-none cursor-pointer text-[var(--text-3)]">关闭</button>
          </div>
        )}

        {loading && spaces.length === 0 ? (
          <div className="py-20 flex justify-center"><Spin /></div>
        ) : spaces.length === 0 ? (
          <Empty description="当前没有可访问的知识空间" />
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-[320px_1fr] gap-5 items-start">
            <div className="space-y-3">
              {spaces.map(space => (
                <SpaceCard key={space.id} space={space} active={space.id === selectedId}
                  onClick={() => selectSpace(space.id)} />
              ))}
            </div>
            <div className="rounded-xl border p-4 min-w-0" style={{ borderColor: 'var(--border)', background: 'var(--panel)' }}>
              {selected ? <SpaceDetail key={selected.id} space={selected} /> : <Empty />}
            </div>
          </div>
        )}
      </div>

      <Modal title="新建知识空间" open={createOpen} onCancel={() => setCreateOpen(false)}
        onOk={submitCreate} confirmLoading={busy} okText="创建">
        <div className="space-y-3 pt-2">
          <Input value={name} onChange={e => {
            setName(e.target.value)
            if (!slug) setSlug(e.target.value.toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, ''))
          }} placeholder="空间名称，如 数据平台知识库" />
          <Input value={slug} onChange={e => setSlug(e.target.value)} placeholder="slug，如 data-platform" />
          <Select value={type} onChange={setType} style={{ width: '100%' }}
            options={[{ value: 'team', label: '团队空间' }, { value: 'org', label: '组织空间（全员只读）' }]} />
          <p className="text-[11.5px] text-[var(--text-3)] m-0">
            slug 对应 KNOWLEDGE_WIKI_ROOT 下的目录名；创建后由 GitOps 发布 Wiki。
          </p>
        </div>
      </Modal>
    </div>
  )
}
