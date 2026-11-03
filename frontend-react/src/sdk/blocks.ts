/**
 * blocks.ts —— 渲染块编排(纯函数,可单测)
 *
 * 2026-10-19 重构(参考 antdx x-markdown「chat enhancement」):
 * **过程类消息统一聚合为一个 process 块** —— reasoning / thinking / tool /
 * sql / result 全部进入同一个「思考链」折叠容器(ProcessPanel),工具调用的
 * 入参、返回值、SQL 与结果表都在折叠内呈现,不再散落成独立气泡。
 *
 * 仍作为独立消息块保留的:
 * - user 消息(右侧气泡)
 * - text(最终回答,左边气泡 + Markdown)
 * - chart(图表是交付物,应直接可见)
 * - plan / clarification / approval / error / status(交互与控制面)
 * - 其它未知类型(兜底平铺,不吞内容)
 */
import type { Msg } from './protocol'

export type Block =
  | { kind: 'msg'; key: string; role: 'user' | 'ai'; msg: Msg }
  | { kind: 'process'; key: string; role: 'ai'; messages: Msg[] }

/** 归入「思考链」折叠容器的过程类消息 */
const PROCESS_KINDS = new Set<Msg['kind']>([
  'reasoning',
  'thinking',
  'tool',
  'sql',
  'result',
])

export function isProcessKind(kind: Msg['kind']): boolean {
  return PROCESS_KINDS.has(kind)
}

/**
 * 连续的过程类消息聚合成一个 process 块。
 * 中间被正文/图表/卡片打断时另起一块(保证时间顺序与阅读顺滑)。
 *
 * 注:第二参数 steps 保留以兼容旧调用方,聚合规则不再依赖 todo 步骤骨架
 * （步骤信息在 ProcessPanel 内由工具序列本身表达）。
 */
export function buildBlocks(messages: Msg[], _steps?: Map<number, unknown>): Block[] {
  const out: Block[] = []
  let bucket: Msg[] = []

  const flush = () => {
    if (bucket.length === 0) return
    out.push({ kind: 'process', key: `proc-${bucket[0].id}`, role: 'ai', messages: bucket })
    bucket = []
  }

  for (const m of messages) {
    if (PROCESS_KINDS.has(m.kind)) {
      bucket.push(m)
      continue
    }
    flush()
    out.push({ kind: 'msg', key: m.id, role: m.role === 'user' ? 'user' : 'ai', msg: m })
  }
  flush()
  return out
}
