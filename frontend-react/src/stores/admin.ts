/**
 * stores/admin.ts —— 配置中心（技能 / 插件 / 社区源 / 命令）数据层
 *
 * 与 stores/config.ts 分开：那边是「模型与能力目录」（聊天也会用），
 * 这里是纯管理侧资产，避免聊天页因管理数据刷新而重渲染。
 */
import { create } from 'zustand'
import { api, apiUpload } from '@/api/client'

export interface SkillHealth {
  ok: boolean
  issues: string[]
}

export interface SkillRow {
  id: string
  name: string
  description: string
  source: string // builtin | disk | catalog | plugin
  installed: boolean
  enabled: boolean
  global_enabled?: boolean
  user_enabled?: boolean
  runnable: boolean
  version?: string
  health?: SkillHealth
  icon?: string
  modes?: string[]
  plugin?: string
}

export interface PluginRow {
  id: string
  name?: string
  version?: string
  author?: string
  description?: string
  enabled?: boolean
  hooks_enabled?: boolean
  skills?: string[]
  agents?: string[]
  commands?: string[]
  hooks?: string[]
  health?: SkillHealth
}

export interface SkillSource {
  id: string
  name: string
  url: string
  enabled: boolean
}

export interface RemoteSkill {
  id: string
  name: string
  description: string
  version?: string
  download_url: string
}

export interface CommandRow {
  id: string
  name: string
  description: string
  plugin?: string
  template?: string
}

interface AdminStore {
  skills: SkillRow[]
  plugins: PluginRow[]
  sources: SkillSource[]
  commands: CommandRow[]
  loading: boolean

  loadSkills: () => Promise<void>
  loadPlugins: () => Promise<void>
  loadSources: () => Promise<void>
  loadCommands: () => Promise<void>

  /** 在线新建 */
  createSkill: (payload: { id: string; name: string; description: string; body: string }) => Promise<void>
  importZip: (file: File) => Promise<void>
  importGit: (url: string, subdir?: string) => Promise<void>
  deleteSkill: (id: string) => Promise<void>

  saveSource: (row: SkillSource) => Promise<void>
  deleteSource: (id: string) => Promise<void>
  fetchIndex: (id: string) => Promise<RemoteSkill[]>
  installRemote: (sourceId: string, itemId: string) => Promise<void>

  installPluginZip: (file: File) => Promise<void>
  installPluginGit: (url: string, subdir?: string) => Promise<void>
  togglePlugin: (id: string, patch: { enabled?: boolean; hooks_enabled?: boolean }) => Promise<void>
  uninstallPlugin: (id: string) => Promise<void>

  /** 个人启停（普通用户可用） */
  setUserEnabled: (kind: 'skill' | 'agent' | 'mcp' | 'plugin', itemId: string, enabled: boolean) => Promise<void>
}

export const useAdminStore = create<AdminStore>((set, get) => ({
  skills: [],
  plugins: [],
  sources: [],
  commands: [],
  loading: false,

  loadSkills: async () => {
    set({ loading: true })
    try {
      const d = await api<{ skills: SkillRow[] }>('/config/skills')
      set({ skills: d.skills || [] })
    } catch (e) {
      console.error('[admin] 技能列表加载失败:', e)
      set({ skills: [] })
    } finally {
      set({ loading: false })
    }
  },

  loadPlugins: async () => {
    const d = await api<{ plugins: PluginRow[] }>('/config/plugins').catch(() => ({ plugins: [] }))
    set({ plugins: d.plugins || [] })
  },

  loadSources: async () => {
    const d = await api<{ sources: SkillSource[] }>('/config/skill-sources').catch(() => ({ sources: [] }))
    set({ sources: d.sources || [] })
  },

  loadCommands: async () => {
    const d = await api<{ commands: CommandRow[] }>('/config/commands').catch(() => ({ commands: [] }))
    set({ commands: d.commands || [] })
  },

  createSkill: async payload => {
    await api('/config/skills', { method: 'POST', body: payload })
    await get().loadSkills()
  },

  importZip: async file => {
    await apiUpload('/config/skills/import/zip', file)
    await get().loadSkills()
  },

  importGit: async (url, subdir) => {
    await api('/config/skills/import/git', { method: 'POST', body: { url, subdir: subdir || null } })
    await get().loadSkills()
  },

  deleteSkill: async id => {
    await api(`/config/skills/${encodeURIComponent(id)}`, { method: 'DELETE' })
    await get().loadSkills()
  },

  saveSource: async row => {
    await api('/config/skill-sources', { method: 'POST', body: row })
    await get().loadSources()
  },

  deleteSource: async id => {
    await api(`/config/skill-sources/${encodeURIComponent(id)}`, { method: 'DELETE' })
    await get().loadSources()
  },

  fetchIndex: async id => {
    const d = await api<{ items: RemoteSkill[] }>(`/config/skill-sources/${encodeURIComponent(id)}/index`)
    return d.items || []
  },

  installRemote: async (sourceId, itemId) => {
    await api(`/config/skill-sources/${encodeURIComponent(sourceId)}/install`, {
      method: 'POST',
      body: { item_id: itemId },
    })
    await get().loadSkills()
  },

  installPluginZip: async file => {
    await apiUpload('/config/plugins/install/zip', file)
    await get().loadPlugins()
  },

  installPluginGit: async (url, subdir) => {
    await api('/config/plugins/install/git', { method: 'POST', body: { url, subdir: subdir || null } })
    await get().loadPlugins()
  },

  togglePlugin: async (id, patch) => {
    await api(`/config/plugins/${encodeURIComponent(id)}`, { method: 'PATCH', body: patch })
    await get().loadPlugins()
  },

  uninstallPlugin: async id => {
    await api(`/config/plugins/${encodeURIComponent(id)}`, { method: 'DELETE' })
    await get().loadPlugins()
  },

  setUserEnabled: async (kind, itemId, enabled) => {
    await api('/config/preferences', { method: 'PUT', body: { entries: [{ kind, item_id: itemId, enabled }] } })
    set(s => ({
      skills: s.skills.map(x => (x.id === itemId ? { ...x, user_enabled: enabled } : x)),
      plugins: s.plugins.map(x => (x.id === itemId ? { ...x, enabled } : x)),
    }))
  },
}))
