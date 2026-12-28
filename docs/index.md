---
layout: home
hero:
  name: "DataAgent Pro"
  text: "智能业务数据交互平台"
  tagline: 用自然语言查数据：Harness 主 Agent 自主调用工具，流式返回 SQL、表格、图表与分析结论
  actions:
    - theme: brand
      text: 快速开始
      link: /guide/quick-start
    - theme: alt
      text: 架构设计
      link: /guide/architecture

features:
  - icon: 💬
    title: 零门槛交互
    details: 业务人员无需掌握 SQL，直接用自然语言提问即可获得查询结果、可视化图表和数据分析结论。
  - icon: ⚡
    title: 流式体验
    details: SQL、工具调用、分析正文全程 SSE 推送；15 秒心跳保活，长任务不中断。
  - icon: 🛡️
    title: 安全可控
    details: 读数据随意，改数据必批——只读白名单 + 档位策略 + 对话内人工审批，deny-by-default。
  - icon: 🧠
    title: 单 Agent 自主循环
    details: 主 Agent 自行决定查哪张表、SQL 怎么写、是否检索知识库；中间件负责 Todo、压缩与安全闸。
  - icon: 📊
    title: 智能可视化
    details: 自动生成 ECharts 配置，查询结果可导出 CSV / Excel。
  - icon: 🔌
    title: 多数据源适配
    details: 运行时支持 MySQL / PostgreSQL；方言提示覆盖 SQL Server / Oracle，扩展方式见文档。
  - icon: 🧾
    title: 对话内审批
    details: 高危 SQL 在 SSE 流内挂起，管理员通过、拒绝或修改后同一条流续跑。
  - icon: 🎛️
    title: 配置中心
    details: 模型、技能、插件、MCP、审批策略统一配置；全局启用 ∩ 个人启用 ∩ 本轮显式选择。
  - icon: 📚
    title: 知识库与 ACL
    details: personal / team / org 空间 + viewer/editor/publisher/owner；OpenWiki GitOps 发布，回答带引用。
  - icon: 🧱
    title: 资源与上下文护栏
    details: SQL 200K 字符 / 60s / 200 行 / 1MB 上限；上下文 70% 裁剪、85% 摘要，支持 /compact。
  - icon: 🧩
    title: React 工作台
    details: React 18.3 + Ant Design X 2.9；单深色主题，过程消息聚合为可折叠思考链。
  - icon: 🗂️
    title: 可追溯会话
    details: append-only 事件日志，支持轨迹、导出、Fork 与「第 N/M 轮」切换。
---

## 从这里开始

| 你想… | 去看 |
|------|------|
| 本地跑起来 | [快速开始](/guide/quick-start) |
| 理解整体架构 | [架构设计](/guide/architecture) · [运行时与流式协议](/guide/runtime) |
| 接 API / 审批 / 安全 | [鉴权](/api/introduction) · [对话接口](/api/chat-api) · [安全机制](/advanced/security) |
| 改前端或 Agent | [前端开发](/develop/frontend-dev) · [Agent 开发](/develop/agent-dev) |
| 维护文档 | [文档系统设计与写作规范](/develop/documentation) |
| 查历史设计/研究笔记 | [归档说明](/archive/) |

::: tip 核心原则
**读数据随意，改数据必批** — 只读查询自动执行；DML/DDL 等写操作由 SQL 闸门按档位判定，必要时在对话内挂起等待审批。
:::

::: warning 当前主路径
`HARNESS_MODE=on`（`backend/configs/patch.json`）。`data / report / doc` 走 Harness 主循环，`task` 走独立 DeepAgent；`graph/` 的 13 节点编排已归档，仅作回退。
:::
