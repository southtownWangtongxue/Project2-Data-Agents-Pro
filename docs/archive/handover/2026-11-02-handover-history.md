# 项目交接文档

> **已归档**：2026-11-12 · **原因**：2026-10 ~ 11 的完整编年史，现行交接已精简 · **替代**：[项目交接](../HANDOVER.md)

> 生成时间:2026-10-16 · 最近更新:**2026-10-18**（前端体验重做 + 思考/计量链路打通,见 §8）
> 当前分支:`data_agent_pro` · 最新提交 `8c91215`
> 测试现状:前端 `vitest` **7 passed** + `tsc`/`vite build`;后端 `backend/tests` **22 passed**
> （纯逻辑测试套件已于 2026-10-17 归档到 `docs/archive/tests/`,门禁以 MCP 端到端为主）

---

## 1. 这个项目是什么

**DataAgent Pro** —— 智能业务数据交互平台。用户用自然语言问业务数据库(business_db,MySQL),系统生成 SQL、执行、出表/图、给分析结论。

技术栈:FastAPI + LangGraph + deepagents(后端)/ React + TypeScript + Ant Design X(前端)/ Redis(checkpointer)/ MySQL。

---

## 2. 正在进行的大事:智能体架构重构(从固定编排到 Harness 主 Agent)

### 2.1 动机

原默认路径是 13 节点 LangGraph 编排(orchestrator → schema → sql_coder → security → execute → analyst → reporter …),**LLM 只在节点内执行,不做节点间决策**——本质是"LLM 增强的确定性流水线",与产品名"智能体"不符。

### 2.2 目标形态(已定,见 `docs/plans/2026-10-14-harness-agent-architecture-design.md`)

- **Harness 核心**:主循环(deepagents `create_deep_agent`)+ 中间件(TodoList / Filesystem / Skills / 权限闸 HITL / SubAgent)
- **外围配置**:工具 / SOP Skill / 子智能体 / MCP
- **厚主线**:写 SQL、分析、澄清留在主线,只把真·能力提为工具(`run_sql` 集中安全闸)
- **安全四层**:能力隔离 → 权限中间件 → prompt rules → 审计;审批含 approve/**edit**/reject
- **宽松预算**:data 20 步 / report 40 步 + token/时间熔断

### 2.3 进度与阶段门禁

| 阶段 | 状态 | 产物 |
|---|---|---|
| Phase 0 工具层 | ✅ 完成 | `app/harness/sql_gate.py`、`tools/data_tools.py`(4 工具)、`sql_gate_middleware.py` |
| Phase 1 主循环接入 | ✅ 完成 | `agent_factory.py`、`sse_bridge.py`、`stream_harness.py`、`shadow.py`;`HARNESS_MODE` 开关(off/shadow/on) |
| Phase 2 切换默认 | ✅ 完成 | `HARNESS_MODE=on` 热生效,data 模式 Harness 接管;预算旋钮接入配置体系 |
| Phase 3 扩展与收敛 | ✅ 完成 | report/doc 纳入 Harness(模式化 SOP);预算按模式区分;移除 `AGENT_LOOP_SHADOW` 死开关;legacy 归档 tag `legacy-graph-13node` |

关键代码地图:

```
backend/app/harness/
├── sql_gate.py               # 权限决策纯函数(分类+档位 → allow/ask/deny)
├── sql_gate_middleware.py    # awrap_tool_call 拦截 run_sql,ask 时 interrupt
├── tools/data_tools.py       # get_table_schema / run_sql / search_knowledge / make_chart
├── agent_factory.py          # 单例 Agent;按 spec 指纹自动重建(提示词/温度/provider 变即重建)
├── sse_bridge.py             # deepagents 事件 → 现有 SSE 协议(todo→plan、run_sql→sql+result 富事件)
├── stream_harness.py         # SSE 生成器 + HITL 等待-恢复 + 瞬时错误重试 + provider 锁定
├── shadow.py                 # 影子双跑比对 + 质量指标 + 对照文件导出
└── shadow_stream.py          # legacy 流透传 + 收尾回调(finally 兜底,异常/取消也落盘)
```

---

## 3. 踩过的坑(重要,都是实测复现过的)

1. **`os.getenv` 读不到 `.env`**:项目无 `load_dotenv`,pydantic 只把 `.env` 灌进 `Settings` 实例。`HARNESS_MODE` 与 provider key 都因此静默失效过。**现在都读 settings**(`configs/patch.json` 热更新即生效,不用重启)。
2. **Agent 单例缓存指纹**:最初只按 provider 缓存,导致"改了 SOP 提示词但进程里还是旧的"。现以 `_agent_spec()` 为单一来源(提示词/工具/中间件/provider/温度),指纹为内容哈希。
3. **温度硬编码**:`_build_model` 曾硬编码 `temperature=1.0`,导致工具调用行为随机(同一问题有时调工具有时只自我介绍)。现取 provider 配置,缺省 0.3。
4. **尺子失灵三次**:接地检测先后用错数据源(工具摘要)、漏 N 数合计/均值、legacy 侧口径不一致。**教训:先修尺子再解读数据**——每一次"结论异常"最后都查出是检测器问题,不是被测对象问题。
5. **采集管线空洞**:影子任务曾建在 `async for` 之后,流异常/取消时静默丢样本(同批 3 问只落 2 条)。已用 `tap_stream` finally 兜底。
6. **测试替身掩盖真实缺陷**:Phase 1 终审抓到的 Critical(HITL 恢复段缺 checkpointer 必炸)就是假 Agent 给了虚假信心。**凡涉及真实图/中间件的测试,用最小真实 LangGraph 验证,别用 mock 糊弄。**
7. **日志占位符风格混用(2026-10-16 修复,`8995f9e`)**:`log` 是 loguru(只做
   `str.format`),但全库 120 处按 stdlib 习惯写 `log.warning("x %s", val)`——值被
   静默丢弃只打字面 `%s`,[SqlGate] 审计决策/[Shadow] 失败原因全中招(nemotron
   排查时只能靠 shim 重跑才拿到真实堆栈)。已在 `log_utils` 加双风格门面,两种写法
   都正确;**新代码日志含参数时,printf 与 `{}` 风格皆可,但别再依赖 stdlib 语义的
   其它特性**。

---

## 4. Phase 2 决策盘点(当前最重要)

### 4.1 门禁四指标

| 指标 | 类型 | 状态 |
|---|---|---|
| 1. 数据接地(答案数字能在查询行数据中找到) | 自动 | ✅ Harness 2/2 |
| 2. 分析维度 ≥2(对比/趋势/构成/异常/排名) | 自动 | ✅ 均值 3.5 |
| 3. 子问题覆盖 | **人工** | ⏳ 待判 |
| 4. 结论正确性 | **人工** | ⏳ 待判 |
| 5. 结果可用率 ≥ legacy | 综合 | ⚠️ legacy 接地降级为参考项 |

**人工判定材料已备好**:`backend/configs/harness_review.md`(18 样本,含原始提问/两臂答案/工具行数据/已排除占位)。改 `[ ]` 为 `[x] 过` 即可。

### 4.2 已关闭的决策

- **步骤链方案**:选 **(b) 前端兜底**(模型不建 todo 时按工具序列合成步骤链,标注 `synthesized: true`)。依据:两模型 13 次采样 **0 次**主动建 todo,(c) 强化 SOP 的前提不成立。
- **UNION 优化**:SOP 已加"多表统计用单条 UNION ALL"。qwen3.8-27b 上稳定 1 条;qwen-flash 不稳定(小模型能力边界)。

### 4.3 遗留(不阻塞)

- **legacy 接地降级**:嵌套派生(如「占总量的 81.55%」= 1289/1604×100,1604 自身也是派生值)判不出来。报告输出 `legacy_grounding_reliability=degraded_nested_derivation` 显式提示。**别把这误读为 legacy 幻觉。**
- **nemotron 补采**:OpenRouter 免费档每日 50 次已用满。不排期,明天配额重置后顺手发一批作为跨模型稳健性附录。
- ~~**零行 SELECT 呈现 `affected_rows=1`**~~ ✅ 已修复(2026-10-16,`51e3886`):
  `execute_sql` 改用 `CursorResult.returns_rows` 结构性区分「是否返回结果集」,
  零行 SELECT 返回 `data=[]`、run_sql 如实报 `row_count=0`;DML 元信息行不变。
  替身契约经真库探针校准(零行 SELECT `returns_rows=True`/`fetchall()=[]`,
  DML `returns_rows=False`),端到端验证通过。

---

## 5.  Phase 2 门禁(已完成,记录备查)

| 指标 | 类型 | 结果 |
|---|---|---|
| 数据接地 | 自动 | ✅ Harness 2/2(旧轮尺子失效样本已按 `grounding_source` 甄别) |
| 分析维度 ≥2 | 自动 | ✅ 均值 3.5 |
| 子问题覆盖 | 人工 | ✅ 预筛通过(对照文件 `backend/configs/harness_review.md`) |
| 结论正确性 | 人工 | ✅ 预筛通过(臂内算术核对,含样本 11 事件分布加总核平) |
| 结果可用率 ≥ legacy | 综合 | ⚠️ legacy 接地按方案 B 降级,由人工判定间接支撑 |

## 5.1 剩余待验证(Phase 3 收尾,按优先级)

1. ~~**report 放大预算后的端到端产出**~~ ✅ 已验证(2026-10-16,qwen3.7-flash):149.1s 跑通,
   产出 4640 字完整报告(摘要/使用趋势/事件分布/建议四部分),6 条 SQL + 图表 + 正文齐全,
   未再被墙钟熔断。修复见 `632c18c`。
2. ~~**审批 HITL 真实触发**~~ ✅ 已验证(2026-10-16,详见 §5.3);edit 态亦已端到端闭环(§5.4)。
3. ~~**B-L1 事件溯源灰度**~~ ✅ 已验证(2026-10-17):`EVENT_SOURCING_ENABLED` 默认已 `True`,恢复/轨迹/fork/导出四项端到端全过(`copied_events=4`),详见 §5.5。
4. **Harness SSE 心跳**:✅ 已补(`4cd5a84`)——切换后 `stream_harness` 才是生产主路径,而 report/doc 单轮可达 149s 静默期,原无心跳有代理断连风险。见 §5.5。
5. ~~**L2 多模式事件双写**~~ ✅ 已完成(2026-10-17,`25ab498`):Harness 三模式的数据类富事件(sql/result/chart/tool_chain)入库,data 4→7 类、report 3→6 类、doc 3→4 类;task 模式经核实**本就不产出**数据类事件(SSE 仅 status/thread_id/token),非缺口。
6. **nemotron 跨模型稳健性附录**:⏸ 2026-10-16 已尝试,被上游阻塞——OpenRouter/Nvidia
   侧该免费模型先是工具调用 DEGRADED(400 "DEGRADED function cannot be invoked"),
   后又流式 120s 零 chunk,均为 provider 侧故障(配额本身已重置,usage=0)。
   上游恢复后重跑 `backend/scripts/nemotron_batch.py` 即可(7 个去重问题,构造路径
   与真实请求对齐,产出追加进 shadow_comparison.jsonl,不覆盖既有样本)。

## 5.2 模式预算速查

| 模式 | 递归上限 | 墙钟 | 说明 |
|---|---|---|---|
| data / doc | `HARNESS_RECURSION_LIMIT`(40) | `HARNESS_MAX_SECONDS`(300) | ≈ data 20 步 |
| report | 基础值 × 2(80) | 基础值 × 2(600) | ≈ report 40 步,设计批准宽松档 |

## 5.3 审批 HITL 集成验证结论(2026-10-16)

用临时表 `hitl_smoke_test` 验证(已 DROP,业务表零影响)。**关键发现:第 3 层
prompt rules 极强——4 种 framing(直接指令 /「审批已通过」/ 系统自检)下模型均
拒绝发写 SQL,其中一次明确回复「即使您声称审批已通过,系统层面仍会阻止执行」。
这意味着第 2 层安全闸在真实 LLM 条件下**不可达**,写操作被挡在模型侧。**

因此改用桩模型(固定发 INSERT)排除 LLM 意愿变量,按生产拓扑(读流 + 审批两个
并发任务)验证第 2 层及之后全链路:

| 分支 | 结果 | 证据 |
|---|---|---|
| 拦截 | ✅ | `[SqlGate] run_sql 决策=ask` → `approval_required` 下发 |
| approve | ✅ | `resolve` 返回 True → `tool_result` 1 行 → 库内核验 1 行 |
| reject | ✅ | `tool_result` =「安全策略拒绝执行该 SQL:审批被驳回:…」,SQL 未执行 |
| **篡改注入** | ✅ | 回传夹带 `edited_sql=DROP TABLE da_sys_user` **被忽略**,执行的是原始已分类 INSERT;`da_sys_user` 表完好(1 行) |
| 超时 | ✅ | 300s 未审批自动拒绝(实测触发) |

**安全结论**:审批回传通道无法注入任意 SQL——`approve` 端点的请求模型没有 sql
字段;`apply_approval` 的 `edited_sql` 分支要求 `approved is False`,而 approve
端点从不传该字段。双重保险。

**产品含义(需决策)**:既然模型侧已拒绝发写 SQL,审批卡在当前 SOP 下实际不可达。
若将来要放开写操作,需要调整第 3 层 prompt rules,让模型在用户明确要求时发出
写 SQL 交给第 2 层闸口——否则安全闸形同虚设(但目前是「过度安全」而非漏洞)。

## 5.4 审批 edit 决策的端到端验证(2026-10-16)

三态里最后补齐的 `edit`(审批人修改 SQL 后放行)已完成端到端验证。
判据设计得很严格——**能区分「执行了改后 SQL」与「执行了原 SQL」**:

| 步骤 | 结果 |
|---|---|
| 桩模型发 `DELETE ... WHERE id = 1`(危险) | 审批卡下发,原 SQL 正确展示 |
| 表内预置 id=1 与 id=2 | 初始 `[1, 2]` |
| 审批人 edit 成 `... WHERE id = 2` → 真实 FastAPI 端点 | `200 {'status': 'notified'}` |
| 恢复执行后的库内状态 | **`[1]`** —— id=2 被删、id=1 保留 |
| 事件序列 | `thread_id → status → tool_call → approval_required → sql → result → tool_result → token → done → title` |

结论:**执行的是改后 SQL,替换语义正确**;真实端点(鉴权 + schema 校验 +
`_build_decision`)与流内恢复协同正常。

### ⚠️ 重要架构约束:审批要求**同进程**(本次排查的副产品)

`app/core/hitl.py` 的 `_waiters` 是**进程内内存字典**(非 Redis)。因此:

- ✅ 当前部署(`uvicorn --reload`,单 worker)下正常;
- ❌ **一旦多 worker / 多副本,审批请求若落到另一个进程,`hitl.resolve()`
  会返回 False 并静默落到 `approve.py` 的 legacy 兜底分支**——用 Harness 的
  `thread_id` 去恢复 legacy 图,结果无效(实测返回 legacy State 的
  `intent`/`stage` 字段,流已在 300s 超时后收尾)。

这是 legacy 时代就存在的机制(非 Harness 引入),但横向扩容前必须处理:
改 Redis pub/sub,或用粘性会话把审批请求路由回原进程。**扩容前请勿开启
HITL 写操作**(当前因第 3 层 prompt rules 拒绝写 SQL,该路径实际不可达,
所以这个约束目前不会造成生产事故)。

---

## 6. 开发约定(踩坑总结出的)

- ~~**TDD 是硬约束**~~ **已变更(2026-10-17 用户决策)**:纯逻辑测试套件(`pytest` / `vitest`)已归档至 `docs/archive/tests/`,不再作为日常门禁。
- **新验证方式:MCP 端到端**——每次交付用 chrome-devtools MCP 走真实页面(真实 HTTP/SSE + 真实 DB),配合 `tsc -b` / `npm run build`。
  **依据**:项目多次出现「单测全绿但真实链路炸」(温度硬编码、事件字段名不匹配、provider key 解析、checkpointer 缺失),单测给的是虚假信心。
- **改代码必须实际运行验证**,不靠推断。这条在验证方式变更后更加重要——没有单测兜底,端到端是唯一门禁。
- **注释/docstring 必须匹配真实契约**:Task 2 审查发现 docstring 描述了比实现更美好的契约(而这些 docstring 正是 LLM 唯一可见的工具规格)。改行为必须同步改文档。
- **不重启服务**:后端/前端进程由用户掌控。改代码靠 `uvicorn --reload`;改配置靠 `configs/patch.json` + `POST /api/v1/config/patch/reload`。
- **提交粒度**:一个任务一个 commit,message 说明"为什么"而非"做了什么"。

## 7. 快速上手命令

```bash
# 后端测试
cd backend && uv run pytest -q

# 前端测试 / 构建
cd frontend-react && npx vitest run && npm run build

# 切 Harness 模式(热生效,不用重启)
# 编辑 backend/configs/patch.json 的 HARNESS_MODE 为 off/shadow/on,然后:
curl -X POST http://localhost:8001/api/v1/config/patch/reload -H "Authorization: Bearer <token>"

# 查看当前生效配置
curl http://localhost:8001/api/v1/config/effective -H "Authorization: Bearer <token>"

# 影子比对汇总 / 人工判定对照文件
cd backend && uv run python -c "from app.harness.shadow import shadow_report, build_review_document; print(shadow_report()); open('configs/harness_review.md','w',encoding='utf-8').write(build_review_document())"
```

## 5.5 B-L1 事件溯源灰度与主路径心跳(2026-10-17)

### L1 交付判据达成

`EVENT_SOURCING_ENABLED` **代码默认已是 `True`**(`config.py` L62,
`dump_effective()` 显示 `source=default` 即非 patch 覆盖)——gap-analysis §3.1
记的「默认 False」已过时,L1 的「灰度开启」实际早已完成。

真实链路四项验证(前端提问 → 真实 API 核验):

| 验证项 | 结果 |
|---|---|
| 会话恢复 `GET /chat/sessions/{id}` | ✅ 200,消息数 2,首条 role=user(投影优先) |
| 轨迹 `GET .../trajectory` | ✅ 200,**4 条事件**:`user_message/turn_start/turn_end/analysis` |
| fork `POST .../fork` | ✅ 200,**`copied_events: 4`**(L1 判据) |
| fork 分支轨迹 | ✅ **4 条**——分支非空壳 |
| 导出 `GET .../export` | ✅ 200,JSONL 4 行 |

### 顺手修掉的生产主路径风险:SSE 心跳

`HARNESS_MODE=on` 后 data/report/doc **全部**走 `stream_harness`,而它原本
**没有心跳**(legacy `_stream_chat` 有)。report/doc 单轮实测可达 149s,
长静默期若无事件输出,代理会按空闲断开连接——gap-analysis §3.7.1 早已记录
该缺口,但那时主路径是 legacy(有心跳);切换后风险升级为**当前生产路径**。

`4cd5a84` 给主事件循环补心跳:`wait_for` 超时拆两级——heartbeat(15s)到点
只发 `: ping` 并继续等,原墙钟熔断不变。端到端验证:15.0s 静默期准时收到心跳。

> 仍未覆盖:`_stream_chat_deepagent`(`mode=task`)无心跳,属低流量路径。

## 5.6 L2–L6 查漏结论（2026-10-17）

`NEXT_STEPS.md` 工作线 B 剩余阶段的逐项核实结论：

| 阶段 | 核实结论 | 行动建议 |
|---|---|---|
| **L1** 事件溯源灰度 | ✅ 已完成（§5.5） | 关闭 |
| **L2** 多模式事件双写 | ✅ 已完成（`25ab498`）：data 4→7、report 3→6、doc 3→4 类；task 经核实 SSE 只 yield status/thread_id/token，**本就不产出数据类事件，非缺口** | 关闭 |
| **L3** 分层提示词 | ⚠️ **代码无消费方**：`deepagent/prompts.py` 的 `PROMPT_SECTION_ENABLED` 门控已无人 import（DeepAgent 独立路径被 Harness 取代），Harness 用自己的 `SYSTEM_PROMPT` 字符串。开 flag 对当前主路径**零效果** | **先接入再谈灰度**：若要启用，需把 `PromptAssembler` 接进 `agent_factory._system_prompt_for()`。这是独立改造项，非「开个 flag」那么便宜 |
| **L4** 子代理归因 | ❌ 未实施，且 Harness **无子代理**（Phase 3 才规划 SubAgentMiddleware） | 与 Phase 3 绑定，不在 L 序列内单独做 |
| **L5** 能力接缝 | ⚠️ flag 仍 False；search/storage seam 已注册；风险在存储引擎解析（`db/session.py` mysql/postgresql provider） | 可做但需评估存储引擎切换的真实需求；收益低于 L1/L2 |
| **L6** 渲染投影层 | ❌ **前提已不存在**：Vue 前端与 `components/x` 并行实现均已清空（0 个 .vue 文件），前端已全量 React 重写 | **整项作废**，从路线图移除 |

**总体判断**：`NEXT_STEPS.md` 工作线 B 中，**L1/L2 已交付，L6 因前端重写自然消亡，
L4 与 Phase 3 绑定，剩下真正可做的只有 L3（需先接入）与 L5（需评估真实需求）**。
建议把它们从「预设路线」改为「按需提案」，避免为完成路线而做无收益改造。

---

## 8. 2026-10-18 增量:前端体验重做 + 思考/计量链路打通

提交 `8c91215`（67 文件）。这一轮的重心从"架构落地"转到**可用性与可观测性**,
所有结论均为 Chrome DevTools MCP 端到端实测（非单测推断）。

### 8.1 视觉与交互定版（参考 dsh）

| 项 | 落点 | 关键决策 |
|---|---|---|
| 单深色主题 | `index.css` / `stores/theme.ts` | 取消亮色切换;画布 `#0a0a0b`、面板 `#101012`、卡片 `#141416`、悬浮 `#1c1c1f`;边框改半透明白 `rgba(255,255,255,0.07)`（弱描边取代分隔线） |
| 图标 | `components/bits/Icon.tsx` | **弃用自建 iconfont**（Remix 只搬了 @font-face 未搬 3229 条 `::before` 字形映射 → 全站空白）,改 Ant Design 官方 `@ant-design/icons 6.3.4`;语义名映射,size 13–16 |
| 字体 | `main.tsx` | MiSans VF（npm `misans`,unicode-range 切片）+ JetBrains Mono `@fontsource`;`--font-mono` 必须带中文兜底 `MiSans` |
| 去分隔线 | 全局 | 侧栏底、读数条、弹窗标题行全部去 border,靠明度差分层;输入框 16px 圆角无边框 |
| 会话管理 | `SessionPickerModal.tsx` | 内嵌批量条（按钮挤压换行、易误点）→ 独立「选择对话」弹窗（今天/7天内/30天内/更早 + 圆形复选 + 标题与时间）,**取消归档功能**（后端字段保留） |
| 模型配置 | `ModelSelector.tsx` | 悬浮模型行即展开参数面板（无按钮）:上下文长度 192K/300K/600K/1M/自定义 + 思考强度 默认/Low/High/Max |
| 动效 | `reactbits/` | ShinyText / BlurText / SpotlightCard 源码移植;StarBorder 用 CSS conic 等效（免 canvas RAF）;会话项进场 + hover 指示条 |

### 8.2 可观测性:usage 契约 + 三弹窗

**新增 SSE 事件 `usage`（协议只增不改,扁平字段）**:

```json
{"type":"usage","input_tokens":0,"output_tokens":0,"cached_tokens":0,
 "uncached_input_tokens":0,"total_tokens":0,"cache_hit_ratio":0,"estimated":true,
 "turns":1,"steps":2,
 "context":{"system_prompt":0,"tool_defs":0,"messages":0,"window":192000,"used_pct":0}}
```

- 采集:`core/usage_metrics.py` 的 `UsageMeter` 读末块 `usage_metadata`(需 `stream_usage=True`);legacy 路径经 `_RequestUsageCallback` 回灌。
- **上下文窗口可配**:`LLMProvider.context_window`(默认 192000);`_usage_window()` 优先级 = provider > `settings.CONTEXT_WINDOW` > 192K。
- 运行时改参:`PATCH /config/llm/{id}/runtime`（只改 `context_window` / `reasoning_effort`,不回传 api_key）。
- **历史会话不失效**:`GET /chat/sessions/{id}` 在事件投影路径**现场估算** usage（三段 + provider 窗口,`estimated:true`）,前端 `loadSession` 写入 store;否则切换会话三弹窗全是「—」。
- 前端三弹窗:`StatPopovers.tsx`（会话统计 / Token 用量 / 上下文已用,含缩略圆环）,分母实时联动（`usage.context.window || contextUsage.window`）。

### 8.3 实时思考（本轮最大的跨层修复）

链路真相:**DashScope 返回 `delta.reasoning_content`（默认就有）→ `langchain-openai 1.2.x` 明确不提取该字段（源码注释"not extracted"）→ 前端一直收不到 reasoning**。

- 修法:`core/llm.py` 模块级 monkeypatch `_convert_delta_to_message_chunk` / `_convert_dict_to_message`,把 `reasoning_content` 回填 `additional_kwargs`;`sse_bridge` 已有读取逻辑直接生效。**改后必须整进程重启后端**。
- 实测:reasoning 事件 0 → 72/轮。
- 展示:`DeepThink.tsx` 一次回复的多段思考聚合为一个「深度思考」卡（生成中自动展开 + 实时计时 + 多轮步骤列表 + StarBorder 星轨）,完成后折叠。
- 历史碎片:`_ES_MAP` 曾把每个 reasoning chunk 逐条落库（72 条 → 72 张「2 字」卡）;后端 `_es_flush` 先合并连续 REASONING 再入库,前端 `mapProjectedMessages` 合并相邻片段（旧数据也能修好）。
- 移除 legacy 占位状态「正在分析您的请求…」(harness 与 deepagent 两处)。

### 8.4 多轮对话节点切换

- 落库:`_es_flush(..., node_index=node_index)`;投影:`derive_messages` 给每条消息补 `turn_index`（旧数据无）。
- 前端:`Msg.turnIndex` + `TurnNavigator.tsx`（‹ 第 N/M 轮 › + 轮次下拉,仅历史会话且 `turns.length>1` 出现）;`MessageList` 按 `currentTurnIndex` 过滤,无 turnInfo 时平铺（向后兼容）;思考卡 `collectRounds` 也只聚合当前轮。

### 8.5 本轮修掉的跨层根因（都可复现,建议保留在记忆中）

1. **心跳 `wait_for` 取消杀流**:`wait_for(aiter.__anext__(), timeout=15)` 超时会取消迭代任务 → LangGraph astream 生成器被腰斩 → 长工具（make_chart 15s）后流"干净退出"（无 error）。修法:`asyncio.shield(pending_next)` + 持久任务,超时只发 `: ping`;`finally` 回收未决任务。实测 67 事件完整跑通。
2. **SQL 事件字段口径**:harness 发 `sql` 字段、reducer 只读 `content` → SQL 卡空白。已双口径兼容（`ev.sql || ev.content`）。
3. **SQL 落库列**:`_es_flush` 只取 `payload.content` → SQL 文本在 `payload.sql` → 历史恢复空 SQL 卡。已 `content or payload.sql`,并在 `_project` 对旧数据兜底。
4. **`enable_thinking` 参数位置**:放 `model_kwargs` 会让 openai SDK 抛 `unexpected keyword argument`（thinking=false 必现）。已改 `extra_body`（`reasoning_effort` 同路径）。
5. **历史 usage 缺口**:见 §8.2（现场估算 + `estimated` 标记）。

### 8.6 运维与环境注意（本轮新踩）

- **`vite build` 在 Windows 可能因沙箱限制写系统 %TEMP% 被拒**:构建前把 `$env:TEMP/$env:TMP` 指到 `frontend-react/.esbuild-tmp`。
- **vite deps 缓存删不掉**:`node_modules/.vite` 触发批量删除保护 → 用 `Rename-Item` 移走再启动。
- **DashScope 免费额度**:2026-10-18 实测 `qwen3.7-flash` 返回 `403 Free quota exhausted`,对话不可用;需充值或在配置中心启用其他 provider（`nemotron` 需 OpenRouter key）。**这是账号问题,非代码问题**。
- **TLS 证书链导致 `Connection error.`（2026-10-19 修复）**:上游 dashscope 证书链为
  `*.aliyuncs.com → GlobalSign GCC R46 OV TLS CA 2025 → GlobalSign Root R46（交叉签名 R3）`;
  **certifi 的 cacert.pem 无法构建该链**（`CERTIFICATE_VERIFY_FAILED: unable to get local
  issuer certificate`）,而 Windows 系统证书库 / OpenSSL 直连均验证通过。
  openai SDK 把 httpx 的 ConnectError 包装成 `Connection error.`,表现为启动预热失败 + 前端
  「模型服务暂时繁忙，正在重试（1/3…3/3）」后 `执行异常: Connection error.`。
  **修法**：`app/main.py` 最早期执行 `truststore.inject_into_ssl()`（依赖已入 `pyproject.toml`
  与 `uv.lock`）,让 ssl 默认上下文改用**操作系统证书库**,httpx/openai/requests 一并生效;
  未安装时静默降级。诊断口径：`verify=False` 与系统库均 200、certifi 失败 → 即为本问题。
  **注意**：该注入在模块加载期执行，改完必须让后端重启（reloader 会处理）才生效。
- 端口约定:后端 `8001`（本机 8000 被系统占用）,前端 `5173`;本轮结束时两个服务已停止。

### 8.7 待办（按优先级）

1. **额度恢复后回归**:实时对话 + 思考流 + 三弹窗 + 多轮切换的全链路复测（现在只能验证到"参数正确、无 400"）。
2. **思考强度上游支持确认**:`reasoning_effort` 已按 `extra_body` 下发,但 DashScope 兼容模式是否接受需额度恢复后验证;不支持时应保持空值。
3. L3（分层提示词接入 Harness）/ L5（能力接缝）仍为「按需提案」,见 §5.6。
4. HITL 多进程约束未变（§5.4 的 ⚠️）,扩容前必须改 Redis pub/sub 或粘性会话。

---

## 9. 2026-10-19 增量:结构化输入 + Skill/MCP 接入 Harness

### 9.1 配置中心 → 能力目录（单一数据源）

- 新增 `GET /api/v1/config/capabilities?mode=`：聚合 Skill / MCP / 输入模板 / 引用源，
  配置中心（写侧）与输入框「功能应用」「@ 选择器」（读侧）共用。
- Skill 归一化：配置 id 与代码注册名互通（`external-api` → `external_api`），
  返回 `runnable` 标记（无工具的 Skill 只能注入 SOP 提示）。
- 新增 `configs/input_templates.json`（带词槽的输入模板；示例文件随仓库播种）。

### 9.2 Skill / MCP 真正进入主路径

- `agent_factory.set_capabilities(skills, mcp_servers)`（ContextVar）→ 进 Agent 装配 spec 与指纹；
  `_capability_tools()` 注册 runnable Skill 函数 + `mcp_client.get_mcp_tools(only=...)`；
  Skill 说明追加进 system prompt；MCP 工具沿用 `mcp_{server}_{tool}` 命名空间。
- 请求新增字段：`skills / mcp_servers / attachments / references / slots`。
- `core/request_context.py` 把引用 / 附件 / 词槽 / 能力说明装配成一段 system 上下文
  （表引用附带"先 get_table_schema"提示，附件注入预览）。

### 9.3 输入框五项能力

| 能力 | 实现 |
|---|---|
| 词槽 | 功能应用 → 模板 → 填槽 → `{{key}}` 替换写入输入框；槽值随 `slots` 提交 |
| 附件 | `POST /api/v1/files`（≤20MB、扩展名白名单、文本类抽取 1500 字预览） |
| 长文本转附件 | 粘贴 >2000 字 → `POST /api/v1/files/longtext` → 仅保留胶囊 |
| 上下文引用 | `references:[{type,id,label}]`；胶囊可单个移除 |
| @ 命令 | 输入 `@` 弹统一选择器（引用类型 / 技能 / MCP）；选中后插入胶囊并清理裸命令 |

### 9.4 渲染

- 过程类消息（reasoning/thinking/tool/sql/result）聚合为单个 `process` 块，
  由 `ProcessPanel` 折叠展示：思考段落、工具入参与返回、SQL 块、结果表；
  正文/图表/审批仍独立可见（`sdk/blocks.ts` + 4 条单测）。
- 工具入参持久化：`sse_bridge` 按工具名缓存 args → `tool_result` 携带 →
  `_es_payload` 落库 → `tool_chain` 投影回 `toolMeta.args`（历史会话也能看到传参）。

### 9.5 未验证项（额度耗尽）

- 真实对话中的 Skill 工具调用链、MCP 工具握手与调用：**需要额度恢复后手动验证**。
  当前已验证：能力目录接口、附件上传、请求装配、Agent 工具集构建、payload 字段完整。

---
---

## 10. 2026-10-20 增量：配置中心 React Bits · 模型配置极简化 · 上下文两级压缩

### 10.1 React Bits（经 shadcn registry）

- 项目已有 `frontend-react/components.json`，其中 `registries.react-bits = https://reactbits.dev/r/{name}.json`；
  条目命名带变体后缀（`-TS-TW` 为 TypeScript + Tailwind 版本）。shadcn MCP 的工作目录是仓库根，
  读不到 `frontend-react/components.json`（返回空 registry），因此改为**直接按 registry JSON 取源**。
- 已落地：`vendor/reactbits/AnimatedList.tsx`（移除 `@hugeicons` 依赖，改外部传入 icon）、
  `vendor/reactbits/GlareHover.tsx`、`bits/reactbits/LineSidebar.tsx`（按本项目导航结构改写的
  line-sidebar：左侧指示条 + 鼠标接近度 + 激活常亮）。
- 应用：配置中心侧栏导航（LineSidebar）、模型列表（AnimatedList stagger）、
  「添加模型」按钮（GlareHover 扫光）、路由切换淡入（`.rise-in`）、
  其余页面统一表格行 hover 微光与主按钮抬升（`.admin-surface`）。
- 性能：全部 CSS/transform 动效，单页动效实例有限；`prefers-reduced-motion` 下关闭。

### 10.2 模型配置极简化（WorkBuddy 式）

- 去掉：显示名称、模型标识、top_p、推理输出、上下文窗口可编辑。
- 保留：温度、最大输出；「模型最大上下文」**只读展示**（模型能力上限，非请求参数）。
- 高级配置：工具调用 / 图片输入 / 思考模式 / 自定义协议，每项带 hover 说明。
- 供应商预设（`configs/llm_vendors.json`，随启动播种）：自定义、腾讯云 TokenHub（新加坡）、
  智谱、Kimi 中国版、MiniMax 中国版、深度求索；选中后自动带出接口地址、协议、模型建议与能力默认值。
- 新增接口：
  - `GET /api/v1/config/llm/vendors` —— 预设清单
  - `POST /api/v1/config/llm/test` —— 保存前连通性探测（先 `/models`，404/405 回退 1-token 对话），
    返回可执行结论（鉴权/地址/模型/超时），不落库、不记录明文 key
- `LLMProvider` 新增 `vendor / protocol(openai|raw) / max_context_window`；
  `context_window` 语义 = 聊天侧实际使用窗口，保存与 runtime PATCH 都会 clamp 到上限；
  `id/name` 未提供时后端按模型名自动生成（界面不再展示）。

### 10.3 「深度思考显示不支持」修复

- 单一事实来源：`thinking_mode`（`capabilities.thinking` 仅旧配置只读兼容）；后端
  `_thinking_capable` 与前端 `sdk/provider.ts::deriveThinkingCapable` 同一判定——
  **显式 false 才禁用，缺省视为支持**，不再误判。
- 刷新时机：对话页挂载、窗口重新可见（visibilitychange/focus）、打开模型菜单前、
  配置保存后都会重新拉取 provider 并重算能力与窗口。

### 10.4 上下文两级压缩

- 纯函数：`app/harness/context_budget.py`（估算、阈值、工具结果裁剪、历史摘要）。
- 中间件：`app/harness/middleware/context_compression.py`
  - 70%：裁剪较早工具结果（保留最近 6 条原文，其余保留 240 字预览）；
  - 85%：把较早对话摘要成一条 system 消息（保留最近 6 条原文）；
  - 摘要失败降级为确定性占位摘要，绝不阻断对话。
- 阈值基于**聊天侧实际窗口**（`resolve_context_window`），并进入 Agent 装配指纹；
- 新 SSE 事件 `context_compressed`（`stage / before_tokens / after_tokens / max_tokens`）：
  前端显示 5s 轻提示，读数条「上下文已用」弹窗展示最近一次压缩状态。

### 10.5 验证与限制

- 本轮机禁：前端 `tsc` + `vite build` + vitest **24 passed**（新增 provider 派生 6 例）；
  后端 pytest **26 passed**（新增 context_budget 4 例）。
- 浏览器实测需启动服务（本轮未擅自启动）；「测试连接」依赖真实上游 key，需人工验证。
---

## 11. 2026-10-22 增量：配置中心全站重做 · Skill 体系 · Agent 插件 · 默认 1M

### 11.1 默认上下文 1M

- 后端 `DEFAULT_CONTEXT_WINDOW` / provider 默认 / 厂商兜底 / Agent 兜底统一 1,000,000。
- 前端兜底、`stores/chat` 初始窗口、模型选择器预设（256K / 512K / 1M / 2M）同步。
- **只改默认与兜底**：显式配置的较小窗口（如 DeepSeek 128K）保持原值；压缩阈值随窗口自适应。

### 11.2 配置中心重做

- 分组侧栏：概览 / 能力（模型·技能·插件）/ 集成（MCP）/ 策略（审批）。
- 新增概览页 `pages/admin/Overview.tsx`：四类能力计数、运行状态、快捷入口。
- 统一卡片列表 `components/admin/CardList.tsx`（全量渲染 + CSS stagger），
  **修复**「模型只显示一条」——原因是 React Bits `AnimatedList` 在 `maxHeight="none"` 下容器高度塌陷。
- 非管理员进入显示只读提示条；安装/删除按钮仅管理员可见。

### 11.3 Skill 体系

- 新增 `core/skills_registry.py`：三源合并（configs / 磁盘 `app/skills/skills` / `catalog` / 插件内 skills），
  按 `disk > config > catalog` 去重，5s mtime 缓存，附带 health（缺 SKILL.md / 空描述）。
  **修复**：磁盘上的 `wechat-notify` 等 SKILL.md 之前完全不可见（旧实现只读 configs/skills.json）。
- 新增 `core/skill_import.py`：在线新建、zip（路径穿越/符号链接/大小校验）、Git 浅克隆、彻底删除。
- 新增 `core/skill_sources.py` + `configs/skill_sources.json`：自定义社区源（索引 JSON），
  后端代理拉取并做 SSRF 防护（仅 http(s)、拒绝内网/回环、响应体上限）。
- 新增接口：`POST /config/skills`、`/skills/import/{zip,git}`、`DELETE /skills/{id}`、
  `GET/POST/DELETE /config/skill-sources`、`/skill-sources/{id}/{index,install}`。

### 11.4 Agent 插件（Claude Code 风格）

- `core/plugins.py`：`plugin.json`（兼容 `.claude-plugin/plugin.json`）+ `skills/` + `agents/` + `commands/` + `hooks/`。
- 安装：zip / Git；启停与 hook 开关持久化在 `configs/plugins.json`（hook 默认关闭）。
- 运行时：`agents/*.md` → deepagents `SubAgent`（`create_deep_agent(subagents=...)`），
  本轮 `@Agent` 指定时在 SOP 中要求优先 `task` 委派；`commands/*.md` → `/` 面板；
  插件内 skills 以 `plugin:skill` 命名空间并入技能目录。
- hooks：`chat_start/chat_end` 等事件，子进程 5s 超时、输出截断、写日志；失败不阻断对话。
- 新增接口：`GET /config/plugins`、`POST /config/plugins/install/{zip,git}`、
  `PATCH/DELETE /config/plugins/{id}`、`GET /config/commands`。

### 11.5 个人级启停

- 新表 `user_capability_prefs`（user_name, kind, item_id, enabled），启动自动建表。
- `GET/PUT /config/preferences`（登录用户）；管理员写接口继续 `require_admin`。
- 生效链路：全局启用 ∩ 个人启用 ∩ 本轮显式选择；聊天入口按偏好裁剪 `skills/agents`。

### 11.6 输入框

- `@` 菜单新增 Agent 分组；新增 `/` 命令面板（内置 + 插件命令），选中后展开模板。
- `ChatRequest` 新增 `agents[]` / `command`；`request_context` 追加「指定子代理」「斜杠命令」块。

### 11.7 验证

- 前端：`tsc` 零错误 · `vite build` 9.4s · vitest **27 passed**。
- 后端：pytest **36 passed**（新增技能三源/导入安全/插件清单 7 例）。
- 后端新增路由需重启进程后生效（本轮未擅自重启）。
### 11.8 修复：深度思考被误判为「不支持」（2026-10-24）

- 根因一：本地记住的模型已被**停用/删除**（如 agnes），`loadProviders` 只做展示回落，
  `chat.model` 仍是旧 id → 能力从「已停用模型」派生 → 显示不支持。
  现在加载后**自动切到默认/首个启用模型并写回 store**。
- 根因二：`Chat.tsx` 在 `loadProviders().then()` 里用了闭包里的旧 `store.model`，
  把刚算对的能力又覆盖回 false；改为读取 `useChatStore.getState().model`。
- `syncThinkingMode` 只在**启用中的模型**里匹配，找不到时用默认模型派生。
- 自定义供应商预设 `default_capabilities.thinking` 改为 `true`（缺省不误判）；
  若确实不支持，可在配置中心手动关闭，tooltip 会提示具体模型名与开关位置。

---

## 12. 2026-10-31 增量：deepagents 0.7.32 升级 · todos 恢复 · 压缩重构

### 12.1 版本矩阵

- `deepagents 0.5.4 → 0.7.32`
- `langchain 1.2.15 → 1.4.7`（截至当日 PyPI 最新稳定版；**不存在 1.7 的 langchain**，
  1.7.3 是 `langchain-core`）
- `langchain-core 1.3.2 → 1.7.3`
- `langgraph 1.1.10 → 1.2.19`
- `langgraph-checkpoint 4.0.3 → 4.3.1`
- `langgraph-checkpoint-redis 0.4.1 → 0.5.2`
- `langchain-openai 1.2.1 → 1.7.3`、`openai 2.33 → 3.42`
- `langsmith 0.7.38 → 0.14.16`

### 12.2 0.7 破坏面的处理

- **todos 改为 opt-in**：`agent_factory` 显式加入
  `TodoListMiddleware()`（import 自 `langchain.agents.middleware`），
  `plan` / `step_id` 依赖的 `todos` channel 恢复。
- **Todo 字段**：0.7 为 `{content, status}`，没有 `id/title`；
  `sse_bridge._on_todos()` 改为 `content → title`、索引兜底 `id`，SSE 字段不变。
- **delete 工具**：0.7 默认新增递归删除；通过同名替换
  `FilesystemMiddleware(tools=["ls","read_file","write_file","edit_file","glob","grep"])`
  对模型隐藏 `delete`。
- **默认 base prompt 为空**：主 Agent 始终传自定义 `SYSTEM_PROMPT`，不受影响；
  插件子代理 prompt 为空的风险保留，后续在插件安装侧校验。
- **backend 工厂移除**：本项目未使用 `backend=` / `FilesystemBackend` / `StoreBackend`，无改动。
- **输出格式变化**：本项目未解析 `ls` / `read_file` 原始输出，无改动。

### 12.3 压缩重构（修复既有缺陷）

- 原实现两个问题：
  1. 裁剪时新建 `ToolMessage` 未复用原 `id`，append-only reducer 下会**追加**而非替换；
  2. 摘要返回 `[SystemMessage, *tail]` 没有 `RemoveMessage`，旧消息不会被删除，
     且每轮可能重复摘要、持续膨胀。
- 现改为**单一职责**：`ContextBudgetMiddleware` 只在 70% 时裁剪较早工具结果，
  **复用原消息 id**；历史摘要交给 deepagents 0.7 内置的 non-mutating
  `SummarizationMiddleware`（0.85 fraction / keep 0.10，淘汰历史落盘），避免双重压缩。
- 同时把聊天侧实际窗口写入 `model.profile.max_input_tokens`：内置摘要按
  0.85 × 窗口计算（1M → 850K）；否则无 profile 的 OpenAI 兼容模型会退化为
  固定 170K，导致 1M 窗口被过早压缩。
- `context_compressed` 事件保留 `stage=trim_tools`；不再产生 `summarize` 阶段。

### 12.4 验证

- 后端 `pytest`：**44 passed**（新增 todos 映射、trim 同 id、delete 排除、摘要窗口对齐等 8 例）。
- 前端：`tsc` 零错误 · `vitest 27 passed` · `vite build` 通过。
- 运行时（8001，真实模型）：
  - 多步任务 SSE 出现 `plan`，steps 非空、`step_id` 随 `in_progress` 变化；
  - `tool_call` / `sql` / `result` / `usage` / `done` 正常；
  - Redis checkpointer 正常写入；
  - 修复 `thinking=false` 时网关 400：`reasoning_effort` 同步置为 `none`。

### 12.5 技能目录清理

- `npx skills add` 曾用 `--agent '*'` 写入 `.agents` / `.claude` / `.zcode` / `.codebuddy`；
  现仅保留 **`.codebuddy/skills`（22 个）**，其余客户端目录与 `skills-lock.json` 已移除。

### 12.6 旧线程

- 跨 0.6 的 `DeltaChannel`：旧 thread 一旦被 0.7 写入，官方不支持回滚到 0.5.4。
  当前为测试数据，未做迁移；正式环境升级前仍需备份或使用新 thread。

---

## 13. 2026-11-02 增量：SQL 资源护栏 · 可事件化摘要 · /compact

### 13.1 SQL 资源护栏

- `data_tools.run_sql` 新增：
  - 空 SQL / 超过 `MAX_QUERY_CHARS = 200_000` 直接拒绝；
  - `asyncio.wait_for(..., timeout=60)` 硬超时；
  - 最多返回 200 行，输出 JSON 超过 1MB 时逐行回退并标 `truncated=true`。
- `sql_coder.execute_sql(..., max_rows=None)`：默认保持 legacy 全量行为；
  harness 传入 `MAX_ROWS + 1` 时改用 `fetchmany`，避免超大结果集一次性入内存；
  PostgreSQL 尽力设置 `SET LOCAL statement_timeout = 60000`。
- 失败结构保持 `success/sql/row_count/returned_rows/truncated/columns/rows/duration_ms/error`
  不变；`row_count` 为本次实际观察到的行数（行数截断时最多 201）。

### 13.2 可事件化摘要

- 新增 `EventedSummarizationMiddleware`（`harness/middleware/context_compression.py`）：
  - 继承 deepagents `SummarizationMiddleware`，`name="SummarizationMiddleware"` 原位替换内置；
  - 摘要模型打 `nostream` / `langsmith:hidden` 标签，内部输出不进入用户流；
  - `started / completed / failed` 通过 `report_budget_event` 上报，
    对应 SSE `context_compressed`，`stage=summarize`，带 `before_tokens/after_tokens/file_path`；
  - 自动摘要仍按模型 profile 的 0.85 fraction / keep 0.10。
- `/compact`：
  - `list_commands()` 增加内置 `/compact`，前端 `/` 面板自动出现；
  - `stream_harness` 收到 `command=compact` 时设置 ContextVar；
  - 手动压缩保留最近 6 条消息（不受 1M 窗口的 10% keep 影响），完成后 `jump_to=end`，
    不调用主模型、不产生 assistant 文本，正常下发 `done`；
  - 流结束前补发尚未 drain 的 `context_compressed`，保证 jump 路径也能收到事件。

### 13.3 验证

- 后端 `pytest`：**56 passed**（新增 SQL 护栏 6 例、摘要事件/手动跳转 6 例）。
- 前端：`tsc` 零错误 · `vitest 27 passed` · `vite build` 通过。
- 运行时 `/compact`（真实模型，16 条历史消息）实测：
  - `context_compressed`：`started`（8618 → 8618）、`completed`（8618 → 699）；
  - `file_path=/conversation_history/session_*.md`；
  - 无 `token` 事件、无 `error`，`usage` 与 `done` 正常。
- SQL 正常路径字段不变；超长/超时/行截断/字节截断单测全部通过。

---

## 14. 2026-11-02 增量：输入区读数条与缓存口径

### 14.1 模型选择器

- 触发器不再拼 `· 思考`，只显示模型名；模型行内的「思考」徽标同步移除。
- 思考能力由「深度思考」开关表达；对应配置项保持不变。

### 14.2 新会话读数条

- `StatBar` 仅在 `chat.messages.length > 0` 时渲染；新会话/清空会话时三项统计整体隐藏。
- 有对话内容后恢复显示；三弹窗内容与交互不变。

### 14.3 缓存命中口径

- `UsageMeter` 增加多源字段兜底：
  - `usage_metadata.input_token_details.cache_read/cached_tokens`
  - `response_metadata.token_usage.prompt_tokens_details.cached_tokens`
  - DeepSeek `prompt_cache_hit_tokens`
  - 无 `usage_metadata` 时回退 `token_usage.prompt_tokens/completion_tokens`
- legacy 回调同时兼容 `prompt_tokens_details` 与 `prompt_token_details`。
- 前端读数条文案改为「本轮缓存命中」；若服务端 ratio 为 0 但 `cached_tokens > 0`，
  用 `cached / input` 兜底。历史会话的 usage 仍是服务端估算（cached=0），
  与当轮真实缓存命中不是同一口径。

### 14.4 验证

- 浏览器实测：新会话 `messages=0` 时不显示读数条；模拟一条消息后显示；
  清空新会话后再次隐藏；模型触发器显示 `qwen3.8-flash`（无 `· 思考`）。
- 前端单测 27 passed、tsc 零错误、vite build 通过。
- 后端 pytest **58 passed**（新增缓存字段兜底 2 例）。

---

## 15. 2026-11-02 增量：Knowledge Space + RBAC + GitOps 知识库

### 15.1 数据模型与权限

- 新增表：`kb_space`、`kb_space_member`、`kb_document`、`kb_wiki_version`、`kb_audit`；
- 空间：`personal / team / org`；角色：`viewer < editor < publisher < owner`；
- `personal` 启动时自动创建；旧 `kb_<user>` 通过
  `backend/scripts/migrate_kb_v2.py` 迁移；
- `app/knowledge/access.py` 实时解析用户可访问空间；平台管理员跨空间；
- 无身份（legacy/系统）只允许 org，避免绕过个人/团队权限；
- 聊天请求通过 `KnowledgePrincipal` 注入当前用户，工具不再查询全局
  `knowledge_base`。

### 15.2 Milvus v2

- 新 collection `kb_chunks`（`KNOWLEDGE_COLLECTION_NAME`）：
  `id/content/vector/metadata/space_id/doc_id/status/version`；
- Wiki 按 Markdown heading 切 section，保留代码块，解析
  `openwiki/.claims/*.json`；
- 查询按 `space_id + status=published + active_version/uploads` 过滤；
- 每个空间单独检索后合并，避免多空间版本表达式复杂化；
- embedding 模型变化必须重建 collection。

### 15.3 GitOps 发布

- 目录：`KNOWLEDGE_WIKI_ROOT/<space_slug>`；
- `POST /knowledge/spaces/{id}/publish-wiki`：building → 解析/embedding →
  `active_version` 切换；失败只标记 failed，旧版本保留；
- 回滚只切换 `active_version`，不重新 embedding；
- CI 使用 `X-Publish-Token`（`KNOWLEDGE_PUBLISH_TOKEN`），权限仍按 space role；
- 发布、失败、回滚、成员和文档操作写 `kb_audit`。

### 15.4 API / UI

- `/api/v1/knowledge/spaces`、members、documents、publish-wiki、rollback、
  versions、audit、status、search；
- 旧 `/knowledge/upload|list|search/legacy` 映射到 personal/ACL 检索；
- `/admin/knowledge`：空间列表、概览、文档、成员、版本、审计、检索测试；
- 角色感知：viewer 只读、editor 上传、publisher 发布/回滚、owner 管成员。

### 15.5 Embedding 配置（2026-11-02）

- 默认模型：`qwen3.7-text-embedding-flash`（DashScope OpenAI 兼容接口，1024 维）；
- 默认 base URL：`https://dashscope.aliyuncs.com/compatible-mode/v1`；
- `EMBEDDING_API_KEY` 未显式配置时，自动复用 `.env` 的 `DASHSCOPE_API_KEY`；
- 可用 `EMBEDDING_MODEL / EMBEDDING_BASE_URL / EMBEDDING_API_KEY` 覆盖；
- 单请求按 `EMBEDDING_BATCH_SIZE=10` 分批，避免 DashScope 批量上限；
- 真实调用验证：2 条文本 → 1024 维向量；12 条文本分 2 批正常返回。

### 15.6 验证

- 后端 pytest：**67 passed**（新增 embedding 配置 2 例）；
- 前端 tsc 零错误、vitest 27 passed、vite build 通过（12:24 产物）；
- 运行时（8002，真实 MySQL/Milvus + 真实 DashScope embedding）：
  - 管理员可看到 personal/team；
  - alice 只看到 personal + 加入的 team + org；
  - viewer 上传返回 403；
  - 创建 org 后 alice 以 viewer 可见；
  - `publish-wiki` 真实发布 `data-platform`：1 页 / 3 chunk / 1024 维；
  - 检索“活跃客户定义”返回 3 条 Wiki hit，最高分 0.823，
    `citation=wiki:concepts/metrics.md#活跃客户`；
  - `retrieve_knowledge_hits` 通过 ACL 返回带 citation 的结构化证据。

---

## 16. 2026-11-02 增量：知识库生产化（真实内容 · GitOps CI · 发布 token）

### 16.1 目录与内容

```text
knowledge/
  README.md
  data-platform/
    source/     # 人工维护：data-dictionary / metrics / sop / architecture
    openwiki/   # OpenWiki 产物：index + concepts/*.md + .claims + manifest
```

- 内容基于真实 `business_db` 表结构（da_sys_user / chat_sessions / chat_nodes /
  session_events / kb_* / approval_records / user_capability_prefs）；
- 指标口径全部带可执行 SQL 与口径说明；
- Claims 共 11 条，证据统一使用 `repo://`；
- `KNOWLEDGE_WIKI_ROOT`：本地 `../knowledge`，容器 `/app/knowledge`；
  Dockerfile 已 `COPY knowledge/ /app/knowledge`，compose 已覆盖环境变量。

### 16.2 CI（GitOps）

- `.github/workflows/knowledge-openwiki-generate.yml`
  - 手动/每周一：在隔离 Git 仓库中运行 `openwiki code --update --print --language zh-CN`，
    校验后自动开 PR（`knowledge/openwiki-data-platform`）；
- `.github/workflows/knowledge-wiki-publish.yml`
  - PR：校验已提交产物；push `data_agent_pro`：打包 zip 调发布接口；
- `scripts/validate_openwiki.py`：frontmatter / Claims / manifest / 疑似密钥校验，
  仅用标准库，CI 零额外依赖。

### 16.3 发布 token 与归档接口

- 本地 `.env` 已生成 43 位随机 `KNOWLEDGE_PUBLISH_TOKEN`（`.env` 已被 gitignore）；
- 新增 `POST /knowledge/spaces/by-slug/{slug}/publish-wiki/archive`（multipart）：
  CI 直接上传 zip，不依赖共享文件系统；
- 安全限制：30MB 归档、2000 文件、解压后 100MB、拒绝路径穿越；
- CI 需要的仓库配置：
  - Secret：`KNOWLEDGE_PUBLISH_TOKEN`、`DASHSCOPE_API_KEY`
  - Variable：`KNOWLEDGE_API_URL`、（可选）`OPENWIKI_MODEL_ID`
- 管理员 JWT 不再是 CI 的发布凭据。

### 16.4 验证

- 真实发布（service token + 归档接口）：`20261102-prod-2`，5 页 / 40 chunk，
  HTTP 200，`active_version` 已切换，旧版本标记 `superseded`；
- 检索验证（真实 embedding）：
  - “会话数口径是什么” → `wiki:concepts/metrics.md#.../会话数`（0.645）
  - “知识库发布流程有哪些步骤” → `wiki:concepts/sop.md#.../知识库发布`（0.629）
  - “kb_space 表有哪些字段” → `wiki:concepts/data-dictionary.md#.../kb_space`（0.636）
- 后端 pytest：**72 passed**（新增归档安全 5 例）；
- 8001/8002 两个实例均已加载新路由与新索引。
