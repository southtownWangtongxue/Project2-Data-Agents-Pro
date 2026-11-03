import { describe, expect, it } from 'vitest'
import { isTableDelimiterRow, normalizeMarkdownTables } from './markdownNormalize'

describe('normalizeMarkdownTables', () => {
  it('拆分「分隔行 + 首行数据」粘连(实测样本)', () => {
    const input = '项目 | 详情 |\n|------|------|| **白天** | 多云 |'
    const out = normalizeMarkdownTables(input)
    expect(out).toBe('| 项目 | 详情 |\n|------|------|\n| **白天** | 多云 |')
  })

  it('单短横分隔行也能拆分', () => {
    const input = '| a | b |\n|-|------|| c | d |'
    expect(normalizeMarkdownTables(input)).toBe('| a | b |\n|-|------|\n| c | d |')
  })

  it('合法表格保持不变', () => {
    const input = '| a | b |\n|---|---|\n| 1 | 2 |'
    expect(normalizeMarkdownTables(input)).toBe(input)
  })

  it('无表格内容原样返回', () => {
    expect(normalizeMarkdownTables('纯文本,没有表格')).toBe('纯文本,没有表格')
    expect(normalizeMarkdownTables('')).toBe('')
  })

  it('对齐冒号分隔行被识别', () => {
    expect(isTableDelimiterRow('|:---|---:|')).toBe(true)
    expect(isTableDelimiterRow('普通文本')).toBe(false)
  })
})
