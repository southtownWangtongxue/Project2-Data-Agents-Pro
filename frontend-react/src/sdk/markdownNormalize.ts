/**
 * sdk/markdownNormalize.ts —— Markdown 语法轻量规范化(2026-10-19)
 *
 * 小模型常输出"差一点就合法"的表格,GFM 解析器会整张表退化成纯文本,
 * 视觉上就是一段带竖线的乱码。这里只修两类高频瑕疵,不改写语义:
 *
 * 1) 分隔行与首行数据粘连:`|---|---|| a | b |`  → `|---|---|` + `| a | b |`
 *    (实测样本:`项目 | 详情 |\n|------|------|| **白天** | 多云 |`)
 * 2) 表头缺开头竖线:`a | b` 且下一行是分隔行 → `| a | b`
 *
 * 纯函数、无副作用,便于单测覆盖。
 */

/** 单个表格分隔单元格:`:?-+:?`(允许对齐冒号,至少一个短横) */
const DELIM_CELL = ':?-+:?'
/** 分隔行(可带/不带首尾竖线) */
const DELIM_ROW = `^\\s*\\|?[ \\t]*${DELIM_CELL}(?:[ \\t]*\\|[ \\t]*${DELIM_CELL})+\\|?\\s*$`

/** 粘连形态:`<分隔行><数据行>`(分隔行以 | 结尾,数据行以 | 开头) */
const GLUED = new RegExp(
  `^(\\s*\\|?[ \\t]*${DELIM_CELL}(?:[ \\t]*\\|[ \\t]*${DELIM_CELL})+\\|)(\\|.*)$`,
)

/** 判断某行是否是表格分隔行 */
export function isTableDelimiterRow(line: string): boolean {
  return new RegExp(DELIM_ROW).test(line)
}

export function normalizeMarkdownTables(md: string): string {
  if (!md || !md.includes('|')) return md

  const lines = md.split('\n')
  const out: string[] = []

  for (let i = 0; i < lines.length; i += 1) {
    let line = lines[i]

    /* 1) 分隔行 + 数据行粘连 → 拆成两行 */
    const glued = line.match(GLUED)
    if (glued) {
      out.push(glued[1])
      line = glued[2]
    }

    /* 2) 表头缺开头竖线(下一行是分隔行,或分隔行与数据行粘连)→ 补上,
          让 GFM 识别为表格 */
    const next = i + 1 < lines.length ? lines[i + 1] : ''
    const nextIsDelimiter = isTableDelimiterRow(next) || GLUED.test(next)
    if (
      line.includes('|') &&
      !line.trimStart().startsWith('|') &&
      nextIsDelimiter
    ) {
      line = `| ${line.trim().replace(/^\|\s*/, '')}`
      if (!line.trimEnd().endsWith('|')) line = `${line.trimEnd()} |`
    }

    out.push(line)
  }

  return out.join('\n')
}
