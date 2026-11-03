import { describe, expect, it } from 'vitest'
import { buildBlocks } from './blocks'
import type { Msg } from './protocol'

const msg = (id: string, kind: Msg['kind'], extra: Partial<Msg> = {}): Msg => ({
  id,
  role: kind === 'text' ? 'assistant' : 'assistant',
  kind,
  content: '',
  ...extra,
})

describe('buildBlocks —— 过程类消息聚合(2026-10-19)', () => {
  it('把 reasoning/tool/sql/result 聚合成一个 process 块', () => {
    const blocks = buildBlocks([
      msg('u1', 'text', { role: 'user', content: '查一下' }),
      msg('r1', 'reasoning', { content: '先看表结构' }),
      msg('t1', 'tool', { toolName: 'get_table_schema' }),
      msg('s1', 'sql', { sql: 'SELECT 1' }),
      msg('d1', 'result'),
      msg('a1', 'text', { content: '结论' }),
    ])
    expect(blocks.map(b => b.kind)).toEqual(['msg', 'process', 'msg'])
    const proc = blocks[1]
    expect(proc.kind === 'process' && proc.messages.map(m => m.kind)).toEqual([
      'reasoning', 'tool', 'sql', 'result',
    ])
  })

  it('正文打断过程时另起一个 process 块(保持时间顺序)', () => {
    const blocks = buildBlocks([
      msg('r1', 'reasoning'),
      msg('a1', 'text'),
      msg('t1', 'tool'),
      msg('a2', 'text'),
    ])
    expect(blocks.map(b => b.kind)).toEqual(['process', 'msg', 'process', 'msg'])
  })

  it('图表不进入折叠容器(交付物要直接可见)', () => {
    const blocks = buildBlocks([msg('t1', 'tool'), msg('c1', 'chart')])
    expect(blocks.map(b => b.kind)).toEqual(['process', 'msg'])
  })

  it('空消息返回空块列表', () => {
    expect(buildBlocks([])).toEqual([])
  })
})
