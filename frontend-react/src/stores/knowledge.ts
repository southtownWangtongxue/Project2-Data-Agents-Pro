/**
 * stores/knowledge.ts —— 知识空间 / 成员 / 文档 / 版本 / 检索数据层
 */
import { create } from 'zustand'
import { api, apiUpload } from '@/api/client'

export type SpaceType = 'personal' | 'team' | 'org'
export type SpaceRole = 'viewer' | 'editor' | 'publisher' | 'owner'

export interface KbSpace {
  id: string
  name: string
  slug: string
  type: SpaceType
  owner_user: string
  status: string
  active_version: string
  role: SpaceRole
  document_count: number
  updated_at: string
}

export interface KbDocument {
  id: string
  space_id: string
  source_type: 'wiki' | 'upload'
  source_uri: string
  title: string
  status: string
  version: string
  content_hash: string
  generated_at: string
  published_by: string
  published_at: string
  created_at: string
}

export interface KbMember {
  user_name: string
  role: SpaceRole
  created_at: string
}

export interface KbVersion {
  version: string
  commit_sha: string
  status: string
  document_count: number
  chunk_count: number
  published_by: string
  created_at: string
  published_at: string
}

export interface KbAudit {
  id: number
  actor: string
  action: string
  target_type: string
  target_id: string
  detail: string
  created_at: string
}

export interface KnowledgeHit {
  snippet: string
  score: number
  source_type: 'wiki' | 'upload'
  source_label: string
  space_id: string
  space_name: string
  doc_id: string
  wiki_id: string
  page: string
  section: string
  filename: string
  chunk_index: number | null
  citation: string
}

interface KnowledgeStore {
  spaces: KbSpace[]
  selectedId: string
  documents: KbDocument[]
  members: KbMember[]
  versions: KbVersion[]
  audit: KbAudit[]
  hits: KnowledgeHit[]
  loading: boolean
  busy: boolean
  searching: boolean
  error: string

  loadSpaces: () => Promise<void>
  selectSpace: (id: string) => Promise<void>
  refreshSelected: () => Promise<void>
  createSpace: (payload: { name: string; slug: string; type: 'team' | 'org'; owner_user?: string }) => Promise<void>
  addMember: (spaceId: string, userName: string, role: SpaceRole) => Promise<void>
  removeMember: (spaceId: string, userName: string) => Promise<void>
  uploadDocument: (spaceId: string, file: File) => Promise<void>
  archiveDocument: (spaceId: string, docId: string) => Promise<void>
  deleteDocument: (spaceId: string, docId: string) => Promise<void>
  publishWiki: (spaceId: string, version: string, commitSha: string) => Promise<void>
  rollback: (spaceId: string, version: string) => Promise<void>
  search: (query: string, spaceId?: string, topK?: number) => Promise<void>
  clearError: () => void
}

const selected = (id: string) => ({ selectedId: id })

export const useKnowledgeStore = create<KnowledgeStore>((set, get) => ({
  spaces: [],
  selectedId: '',
  documents: [],
  members: [],
  versions: [],
  audit: [],
  hits: [],
  loading: false,
  busy: false,
  searching: false,
  error: '',

  loadSpaces: async () => {
    set({ loading: true, error: '' })
    try {
      const data = await api<{ spaces: KbSpace[] }>('/knowledge/spaces')
      const spaces = data.spaces || []
      const current = get().selectedId
      const next = spaces.some(s => s.id === current) ? current : (spaces[0]?.id || '')
      set({ spaces, ...selected(next), loading: false })
      if (next && next !== current) await get().selectSpace(next)
    } catch (err) {
      set({ loading: false, error: (err as Error).message })
    }
  },

  selectSpace: async (id: string) => {
    set({ ...selected(id), documents: [], members: [], versions: [], audit: [], hits: [] })
    await get().refreshSelected()
  },

  refreshSelected: async () => {
    const id = get().selectedId
    if (!id) return
    const [docs, members, versions, audit] = await Promise.allSettled([
      api<{ documents: KbDocument[] }>(`/knowledge/spaces/${id}/documents`),
      api<{ members: KbMember[] }>(`/knowledge/spaces/${id}/members`),
      api<{ versions: KbVersion[] }>(`/knowledge/spaces/${id}/versions`),
      api<{ audit: KbAudit[] }>(`/knowledge/spaces/${id}/audit`),
    ])
    set({
      documents: docs.status === 'fulfilled' ? docs.value.documents || [] : [],
      members: members.status === 'fulfilled' ? members.value.members || [] : [],
      versions: versions.status === 'fulfilled' ? versions.value.versions || [] : [],
      audit: audit.status === 'fulfilled' ? audit.value.audit || [] : [],
    })
  },

  createSpace: async payload => {
    set({ busy: true, error: '' })
    try {
      await api('/knowledge/spaces', { method: 'POST', body: payload })
      await get().loadSpaces()
    } catch (err) {
      set({ error: (err as Error).message })
      throw err
    } finally {
      set({ busy: false })
    }
  },

  addMember: async (spaceId, userName, role) => {
    set({ busy: true, error: '' })
    try {
      await api(`/knowledge/spaces/${spaceId}/members`, {
        method: 'POST', body: { user_name: userName, role },
      })
      await get().refreshSelected()
    } finally {
      set({ busy: false })
    }
  },

  removeMember: async (spaceId, userName) => {
    set({ busy: true, error: '' })
    try {
      await api(`/knowledge/spaces/${spaceId}/members/${encodeURIComponent(userName)}`, { method: 'DELETE' })
      await get().refreshSelected()
    } finally {
      set({ busy: false })
    }
  },

  uploadDocument: async (spaceId, file) => {
    set({ busy: true, error: '' })
    try {
      await apiUpload(`/knowledge/spaces/${spaceId}/documents`, file)
      await get().refreshSelected()
      await get().loadSpaces()
    } finally {
      set({ busy: false })
    }
  },

  archiveDocument: async (spaceId, docId) => {
    set({ busy: true })
    try {
      await api(`/knowledge/spaces/${spaceId}/documents/${docId}/archive`, { method: 'POST' })
      await get().refreshSelected()
    } finally {
      set({ busy: false })
    }
  },

  deleteDocument: async (spaceId, docId) => {
    set({ busy: true })
    try {
      await api(`/knowledge/spaces/${spaceId}/documents/${docId}`, { method: 'DELETE' })
      await get().refreshSelected()
    } finally {
      set({ busy: false })
    }
  },

  publishWiki: async (spaceId, version, commitSha) => {
    set({ busy: true, error: '' })
    try {
      await api(`/knowledge/spaces/${spaceId}/publish-wiki`, {
        method: 'POST', body: { version, commit_sha: commitSha }, timeoutMs: 300000,
      })
      await get().refreshSelected()
      await get().loadSpaces()
    } catch (err) {
      set({ error: (err as Error).message })
      throw err
    } finally {
      set({ busy: false })
    }
  },

  rollback: async (spaceId, version) => {
    set({ busy: true, error: '' })
    try {
      await api(`/knowledge/spaces/${spaceId}/rollback`, {
        method: 'POST', body: { version },
      })
      await get().refreshSelected()
      await get().loadSpaces()
    } finally {
      set({ busy: false })
    }
  },

  search: async (query, spaceId, topK = 5) => {
    set({ searching: true, error: '' })
    try {
      const data = await api<{ hits: KnowledgeHit[] }>('/knowledge/search', {
        method: 'POST', body: { query, space_id: spaceId || undefined, top_k: topK },
      })
      set({ hits: data.hits || [] })
    } catch (err) {
      set({ error: (err as Error).message, hits: [] })
    } finally {
      set({ searching: false })
    }
  },

  clearError: () => set({ error: '' }),
}))
