# 前端二次开发指南

> **状态**：现行 · **最后核对**：2026-11-12
> **核对依据**：`frontend-react/src/`、`vite.config.ts`、`package.json`。
> 当前维护版本是 `frontend-react/`（React 18.3）。`frontend/` 的 Vue 3 版本已冻结（tag `vue-legacy`），不再维护。

## 1. 技术栈

| 技术 | 版本 | 用途 |
|---|---|---|
| React | 18.3 | 视图层 |
| TypeScript | 5.6 | 类型检查 |
| Vite | 5 | 开发服务器 / 构建 |
| Ant Design | 6 | 基础组件与暗色令牌 |
| Ant Design X | 2.9 | Conversations / Bubble / Sender / ThoughtChain / x-markdown |
| zustand | 5 | 领域状态 |
| ECharts | 5（echarts-for-react） | 图表 |
| Tailwind CSS | 3.4 | 工具类与设计令牌 |
| Vitest | 2 | 纯函数单测（当前 27 项） |

## 2. 目录结构

```text
frontend-react/src/
├── api/client.ts             # fetch 封装 + JWT + 统一错误
├── sdk/
│   ├── protocol.ts           # SSE 事件常量与 Msg / Step 类型
│   ├── DataAgentProvider.ts  # fetch + XStream 消费 SSE
│   ├── reducer.ts            # 纯函数：事件 → 消息状态
│   ├── blocks.ts             # 纯函数：消息 → 渲染块（过程类聚合）
│   ├── history.ts            # 历史消息映射（含 reasoning 合并、turn_index）
│   ├── approval.ts           # 审批状态机
│   └── *.test.ts             # vitest
├── stores/
│   ├── chat.ts               # 会话、消息、流编排、排队、取消、用量
│   ├── auth.ts               # 登录态
│   ├── config.ts             # provider 与思考模式
│   ├── knowledge.ts          # 知识库管理
│   ├── admin.ts              # 配置中心
│   └── theme.ts              # 单深色主题
├── pages/
│   ├── Chat.tsx              # 对话工作台
│   ├── Login.tsx
│   ├── AdminLayout.tsx
│   └── admin/                # Overview / Llm / Skill / Plugin / Mcp / Approval / Knowledge
├── components/
│   ├── chat/                 # 见下表
│   ├── knowledge/            # 空间 / 文档 / 成员 / 版本 / 检索测试
│   ├── admin/                # CardList 等
│   ├── bits/                 # Icon / Markdown / reactbits
│   └── vendor/               # 外部组件源码（reactbits）
├── theme/tokens.ts           # antd 暗色令牌
└── index.css                 # CSS 变量 + Tailwind + 动画
```

### 关键对话组件

| 组件 | 职责 |
|---|---|
| `MessageList.tsx` | 消息列表、自动滚动、按轮次过滤 |
| `MessageItem.tsx` | 按 `Msg.kind` 分发渲染器 |
| `ProcessPanel.tsx` | 过程类消息（思考 / 工具 / SQL / 结果）统一折叠容器 |
| `DeepThink.tsx` | 深度思考卡（生成中展开、完成后折叠） |
| `SQLCard` / `ResultTable` / `ChartView` | SQL、结果表、图表 |
| `ApprovalCard.tsx` | 审批三态（approve / reject / edit） |
| `PlanCard` / `ClarifyCard` / `ErrorCard` | 计划、追问、错误 |
| `SenderInput.tsx` | 输入区（模式、模型、深度思考、附件、@ / 命令） |
| `ModelSelector.tsx` | 模型选择 + 运行时参数（上下文窗口 / 思考强度） |
| `StatBar` / `StatPopovers` | 底部读数条与三弹窗 |
| `TurnNavigator.tsx` | 「第 N/M 轮」切换 |
| `SessionPickerModal.tsx` | 批量选择 / 删除会话 |
| `SubagentNode.tsx` | 子代理轨迹展示 |

## 3. SSE 数据流

```text
SenderInput
  → stores/chat.sendMessage()
  → DataAgentProvider.streamChat()  (fetch + XStream)
  → sdk/reducer.applyEvent()        (纯函数，事件 → Msg)
  → stores/chat 更新 messages / usage / approval
  → buildBlocks()                   (过程类聚合)
  → MessageList 渲染
```

### 3.1 事件 → 消息

| 事件 | 结果 |
|---|---|
| `thread_id` | 记录会话 id |
| `status` | 状态胶囊；审批结果回戳审批卡 |
| `reasoning` / `thinking` | 思考消息（受 `thinking` 开关控制显示，不丢弃） |
| `tool_call` / `tool_result` | 工具消息（入参 + 返回摘要） |
| `sql` / `result` / `chart` | SQL 卡 / 结果表 / 图表 |
| `plan` | 计划卡（`todos` 驱动：`{id,title,status}`） |
| `clarification` | 追问卡 |
| `approval_required` | 审批卡（`pending`） |
| `token` | 正文增量（按 `step_id` 隔离槽位） |
| `usage` / `context_compressed` | 非消息，写入 store 供读数条使用 |
| `title` | 会话标题（`done` 之后） |
| `error` / `done` | 错误 / 结束 |

**协议只增不改**：新增事件先加 `E` 常量，再在 reducer / store 消费；不要复用旧事件名表达新语义。

### 3.2 过程类消息聚合

`blocks.ts` 把连续的 `reasoning / thinking / tool / sql / result` 聚合成一个 `process` 块，由 `ProcessPanel` 折叠展示。`text`、`chart`、`plan`、`clarification`、`approval`、`error` 仍是独立块。

不要在 `MessageItem` 里再为单个过程消息渲染大卡片——会与 `ProcessPanel` 重复。

### 3.3 历史消息

`history.ts::mapProjectedMessages` 负责：

- 合并相邻 `reasoning` 片段（旧数据每 2 字一条的修复）；
- 读取 `turn_index` 生成轮次信息；
- 把落库的 `tool_chain` 还原为工具消息（含 `args`）。

改后端投影字段时，必须同步这里，否则历史会话会出现空白卡或碎片卡。

## 4. 状态管理约定

- **生成中判断用 `store.isGenerating`**，不要用 `isLoading`（后者也用于历史加载）。
- 流式 token 追加不能整表替换 messages（会丢并行槽位）；按 `step_id` / `channel` 定位。
- 取消：`AbortController` + `POST /chat/cancel`，两者都要发。
- 发送中再次发送进入 `pendingQueue`，不要并发开两条流。
- `usage.context.window` 是分母；provider 切换后要重新计算。

## 5. 审批交互

`ApprovalCard` 支持：

- `approve`：原样执行；
- `reject`：拒绝并说明原因；
- `edit`：修改 SQL 后执行（必须非空）。

提交后不要本地伪造「已通过」；以后端 `status` 事件为准。提交失败必须显式提示，不能静默。

## 6. 视觉约定（2026-10 定版）

- **单深色主题**，无亮色切换。层级：`#0a0a0b / #101012 / #141416 / #1c1c1f`；边框 `rgba(255,255,255,0.07)`。
- **不要新增分隔线**；靠背景明度分层。
- 图标只走 `<Icon name="..." size={14|16} />`（`components/bits/Icon.tsx` → `@ant-design/icons`）。
- 字体：`--font-sans`（MiSans VF）、`--font-mono`（JetBrains Mono + MiSans 中文兜底）；最小字号 12px。
- hover 用背景 `rgba(255,255,255,0.05~0.08)`，不用描边。
- 动效优先 CSS transform；`prefers-reduced-motion` 下关闭。

## 7. 本地开发

```bash
cd frontend-react
npm install
npm run dev          # http://localhost:5173，/api 代理到 BACKEND_PORT（默认 8001）
npx tsc -b --pretty false
npm run build
npx vitest run       # 27 passed
```

Windows 构建提示：若 `vite build` 因沙箱无法写系统临时目录失败，先把 `TEMP` / `TMP` 指到仓库内目录：

```powershell
$env:TEMP = "D:\WorkSpace\Project2-Data-Agents-Pro\frontend-react\.esbuild-tmp"
$env:TMP  = $env:TEMP
npm run build
```

`node_modules/.vite` 删不掉时用 `Rename-Item` 移走再启动，不要强行删除。

## 8. 新增一个消息类型

1. `sdk/protocol.ts`：`Msg.kind` 加类型、`SSEEvent` 加字段。
2. `sdk/reducer.ts`：事件 → `Msg`。
3. `sdk/blocks.ts`：判断它属于过程类还是独立块。
4. `components/chat/MessageItem.tsx`：加渲染分支。
5. `sdk/history.ts`：如果它需要历史回放，补投影映射。
6. 加一个纯函数单测；再用真实 SSE 验证。
