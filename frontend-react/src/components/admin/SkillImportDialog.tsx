/**
 * SkillImportDialog —— 技能导入（2026-10-22）
 *
 * 四个页签：在线新建 / 上传 zip / Git 仓库 / 社区源。
 * 后端统一做安全校验（路径穿越、大小、SSRF），前端只负责收集参数与反馈。
 */
import { useState } from 'react'
import { App, Button, Form, Input, Modal, Select, Tabs } from 'antd'
import Icon from '@/components/bits/Icon'
import { useAdminStore, type RemoteSkill } from '@/stores/admin'

interface Props {
  open: boolean
  onClose: () => void
}

type CreateForm = { id: string; name: string; description: string; body: string }

export default function SkillImportDialog({ open, onClose }: Props) {
  const { message } = App.useApp()
  const admin = useAdminStore()
  const [tab, setTab] = useState('create')
  const [busy, setBusy] = useState(false)
  const [gitForm] = Form.useForm<{ url: string; subdir?: string }>()
  const [createForm] = Form.useForm<CreateForm>()
  const [sourceId, setSourceId] = useState<string>('')
  const [remote, setRemote] = useState<RemoteSkill[]>([])

  const run = async (fn: () => Promise<void>, ok: string) => {
    setBusy(true)
    try {
      await fn()
      message.success(ok)
      onClose()
    } catch (e) {
      message.error((e as Error).message || '操作失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      open={open}
      title="导入技能"
      onCancel={onClose}
      footer={null}
      width={640}
      destroyOnHidden
    >
      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          {
            key: 'create',
            label: '在线新建',
            children: (
              <Form form={createForm} layout="vertical" onFinish={v => run(
                () => admin.createSkill(v),
                '技能已创建',
              )}>
                <div className="grid grid-cols-2 gap-x-3">
                  <Form.Item name="id" label="技能 ID" rules={[
                    { required: true, message: '必填' },
                    { pattern: /^[a-z0-9][a-z0-9-]{1,63}$/, message: '小写字母/数字/连字符' },
                  ]}>
                    <Input placeholder="weekly-report" />
                  </Form.Item>
                  <Form.Item name="name" label="名称" rules={[{ required: true, message: '必填' }]}>
                    <Input placeholder="周报生成" />
                  </Form.Item>
                </div>
                <Form.Item name="description" label="描述（模型据此判断何时使用）" rules={[{ required: true, message: '必填' }]}>
                  <Input placeholder="按周汇总核心指标并生成可读周报" />
                </Form.Item>
                <Form.Item name="body" label="指令正文（Markdown）" rules={[{ required: true, message: '必填' }]}>
                  <Input.TextArea rows={7} placeholder={'# 使用步骤\n1. 查询近 7 天核心指标\n2. 对比上周给出环比\n3. 输出结论与建议'} />
                </Form.Item>
                <Button type="primary" htmlType="submit" loading={busy} block>创建技能</Button>
              </Form>
            ),
          },
          {
            key: 'zip',
            label: '上传 zip',
            children: (
              <div className="space-y-3">
                <div className="text-[12px] text-[var(--text-3)] leading-relaxed">
                  zip 内需包含至少一个带 <code className="mono">SKILL.md</code> 的目录；限制 10MB / 500 文件，
                  拒绝路径穿越与符号链接。
                </div>
                <label
                  className="flex flex-col items-center justify-center gap-2 py-10 rounded-xl cursor-pointer"
                  style={{ border: '1px dashed var(--border)', background: 'rgba(255,255,255,0.015)' }}
                >
                  <Icon name="download" size={22} className="text-[var(--text-3)]" />
                  <span className="text-[13px] text-[var(--text-2)]">点击选择 zip 文件</span>
                  <input
                    type="file"
                    accept=".zip"
                    className="hidden"
                    onChange={e => {
                      const f = e.target.files?.[0]
                      if (f) run(() => admin.importZip(f), '已导入技能')
                      e.currentTarget.value = ''
                    }}
                  />
                </label>
              </div>
            ),
          },
          {
            key: 'git',
            label: 'Git 仓库',
            children: (
              <Form form={gitForm} layout="vertical" onFinish={v => run(
                () => admin.importGit(v.url, v.subdir),
                '已从仓库导入',
              )}>
                <Form.Item name="url" label="仓库地址" rules={[{ required: true, message: '必填' }]}>
                  <Input placeholder="https://github.com/user/skills 或 .../tree/main/skills/weekly" />
                </Form.Item>
                <Form.Item name="subdir" label="子目录（可选）">
                  <Input placeholder="skills/weekly" />
                </Form.Item>
                <Button type="primary" htmlType="submit" loading={busy} block>从仓库导入</Button>
              </Form>
            ),
          },
          {
            key: 'registry',
            label: '社区源',
            children: (
              <div className="space-y-3">
                <div className="flex items-center gap-2">
                  <Select
                    className="flex-1"
                    placeholder="选择社区源"
                    value={sourceId || undefined}
                    onChange={setSourceId}
                    options={admin.sources.filter(s => s.enabled).map(s => ({ value: s.id, label: s.name }))}
                  />
                  <Button
                    onClick={async () => {
                      if (!sourceId) return
                      setBusy(true)
                      try {
                        setRemote(await admin.fetchIndex(sourceId))
                      } catch (e) {
                        message.error((e as Error).message || '索引拉取失败')
                      } finally {
                        setBusy(false)
                      }
                    }}
                    loading={busy}
                  >
                    浏览
                  </Button>
                </div>
                <div className="max-h-[280px] overflow-y-auto space-y-1">
                  {remote.map(item => (
                    <div key={item.id} className="flex items-center gap-2 px-2.5 py-2 rounded-lg"
                      style={{ background: 'rgba(255,255,255,0.02)', border: '1px solid var(--border)' }}>
                      <div className="min-w-0 flex-1">
                        <div className="text-[13px] text-[var(--text-1)] truncate">{item.name}</div>
                        <div className="text-[11.5px] text-[var(--text-3)] truncate">{item.description}</div>
                      </div>
                      <Button size="small" onClick={() => run(
                        () => admin.installRemote(sourceId, item.id),
                        '已安装',
                      )}>安装</Button>
                    </div>
                  ))}
                  {remote.length === 0 && (
                    <div className="py-8 text-center text-[12px] text-[var(--text-3)]">
                      选择源后点击「浏览」查看可安装技能
                    </div>
                  )}
                </div>
              </div>
            ),
          },
        ]}
      />
    </Modal>
  )
}
