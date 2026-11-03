/**
 * SkillSourcesPanel —— 社区 Skill 源管理（2026-10-22）
 *
 * 管理员维护索引地址（JSON：`{skills:[{id,name,description,download_url}]}`）。
 * 拉取与下载都由后端代理，前端只做表单与展示。
 */
import { useEffect, useState } from 'react'
import { App, Button, Form, Input, Modal, Switch } from 'antd'
import Icon from '@/components/bits/Icon'
import { useAdminStore, type SkillSource } from '@/stores/admin'

interface Props {
  open: boolean
  onClose: () => void
}

export default function SkillSourcesPanel({ open, onClose }: Props) {
  const { message, modal } = App.useApp()
  const admin = useAdminStore()
  const [form] = Form.useForm<SkillSource>()
  const [editing, setEditing] = useState<SkillSource | null>(null)

  useEffect(() => {
    if (open) admin.loadSources()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const submit = async () => {
    const v = await form.validateFields()
    try {
      await admin.saveSource({ ...v, enabled: v.enabled ?? true })
      message.success('已保存')
      setEditing(null)
      form.resetFields()
    } catch (e) {
      message.error((e as Error).message || '保存失败')
    }
  }

  return (
    <Modal open={open} title="社区 Skill 源" onCancel={onClose} footer={null} width={640}>
      <div className="text-[12px] text-[var(--text-3)] leading-relaxed mb-3">
        索引地址返回 JSON：<code className="mono">{'{skills:[{id,name,description,download_url}]}'}</code>；
        仅允许 http(s)，后端会拒绝内网地址与超大响应。
      </div>

      <div className="space-y-1.5 mb-4">
        {admin.sources.map(s => (
          <div key={s.id} className="flex items-center gap-2 px-3 py-2 rounded-lg"
            style={{ background: 'rgba(255,255,255,0.02)', border: '1px solid var(--border)' }}>
            <div className="min-w-0 flex-1">
              <div className="text-[13px] text-[var(--text-1)]">{s.name}</div>
              <div className="mono text-[11px] text-[var(--text-3)] truncate">{s.url}</div>
            </div>
            <Switch
              size="small"
              checked={s.enabled}
              onChange={v => admin.saveSource({ ...s, enabled: v })}
            />
            <button
              type="button"
              className="text-[11.5px] text-[var(--text-3)] bg-transparent border-none cursor-pointer hover:underline"
              onClick={() => { setEditing(s); form.setFieldsValue(s) }}
            >
              编辑
            </button>
            <button
              type="button"
              className="text-[11.5px] bg-transparent border-none cursor-pointer hover:underline"
              style={{ color: '#f87171' }}
              onClick={() => modal.confirm({
                title: '删除社区源',
                content: `确认删除「${s.name}」？已安装的技能不受影响。`,
                okText: '删除', okButtonProps: { danger: true }, cancelText: '取消',
                onOk: () => admin.deleteSource(s.id),
              })}
            >
              删除
            </button>
          </div>
        ))}
        {admin.sources.length === 0 && (
          <div className="py-6 text-center text-[12px] text-[var(--text-3)]">还没有配置社区源</div>
        )}
      </div>

      <Form form={form} layout="vertical">
        <div className="grid grid-cols-2 gap-x-3">
          <Form.Item name="id" label="源 ID" rules={[{ required: true, message: '必填' }]}>
            <Input placeholder="community" disabled={!!editing} />
          </Form.Item>
          <Form.Item name="name" label="名称">
            <Input placeholder="社区技能市场" />
          </Form.Item>
        </div>
        <Form.Item name="url" label="索引地址" rules={[{ required: true, message: '必填' }]}>
          <Input placeholder="https://example.com/skills/index.json" />
        </Form.Item>
        <Form.Item name="enabled" label="启用" valuePropName="checked" initialValue>
          <Switch size="small" />
        </Form.Item>
        <div className="flex justify-end gap-2">
          {editing && (
            <Button onClick={() => { setEditing(null); form.resetFields() }}>取消编辑</Button>
          )}
          <Button type="primary" onClick={submit} icon={<Icon name="add" size={12} />}>
            {editing ? '保存修改' : '新增源'}
          </Button>
        </div>
      </Form>
    </Modal>
  )
}
