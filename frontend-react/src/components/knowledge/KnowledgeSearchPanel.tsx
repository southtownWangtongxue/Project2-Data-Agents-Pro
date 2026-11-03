import { useState } from 'react'
import { Button, Empty, Input, Spin, Tag } from 'antd'
import Icon from '@/components/bits/Icon'
import { useKnowledgeStore } from '@/stores/knowledge'

export default function KnowledgeSearchPanel({ spaceId }: { spaceId?: string }) {
  const { hits, searching, search } = useKnowledgeStore()
  const [query, setQuery] = useState('')

  const submit = async () => {
    if (!query.trim()) return
    await search(query.trim(), spaceId)
  }

  return (
    <div className="space-y-4">
      <div className="flex gap-2">
        <Input
          value={query}
          onChange={e => setQuery(e.target.value)}
          onPressEnter={submit}
          placeholder="检索指标口径、数据字典、SOP…"
          prefix={<Icon name="search" size={13} color="var(--text-3)" />}
          allowClear
        />
        <Button type="primary" loading={searching} onClick={submit}>
          检索
        </Button>
      </div>

      {searching && <div className="flex justify-center py-10"><Spin /></div>}
      {!searching && hits.length === 0 && (
        <div className="py-10">
          <Empty description="输入问题测试当前空间的可检索内容" />
        </div>
      )}

      <div className="space-y-3">
        {hits.map((hit, idx) => (
          <div
            key={`${hit.citation}-${idx}`}
            className="rounded-xl border p-4 transition-colors hover:border-[var(--brand)]"
            style={{ borderColor: 'var(--border)', background: 'rgba(255,255,255,0.018)' }}
          >
            <div className="flex items-center gap-2 flex-wrap">
              <Tag color={hit.source_type === 'wiki' ? 'purple' : 'blue'}>
                {hit.source_type === 'wiki' ? 'Wiki' : '文档'}
              </Tag>
              <span className="text-[13px] font-medium text-[var(--text-1)]">
                {hit.source_label || hit.page || hit.filename}
              </span>
              <span className="ml-auto mono text-[11px] text-[var(--text-3)]">
                {(hit.score * 100).toFixed(1)}%
              </span>
            </div>
            <p className="mt-2 mb-2 text-[12.5px] leading-6 text-[var(--text-2)] whitespace-pre-wrap">
              {hit.snippet}
            </p>
            <button
              type="button"
              onClick={() => navigator.clipboard?.writeText(hit.citation)}
              className="mono text-[11.5px] text-[var(--brand-light)] bg-transparent border-none cursor-pointer hover:underline"
              title="复制引用"
            >
              {hit.citation}
            </button>
            {hit.space_name && (
              <span className="ml-3 text-[11px] text-[var(--text-3)]">{hit.space_name}</span>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
