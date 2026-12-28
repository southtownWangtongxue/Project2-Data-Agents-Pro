# 文档归档

> **状态**：现行（索引） · **最后核对**：2026-11-12

本目录存放**历史计划、研究报告、测试报告与已被替代的文档**。归档内容不参与 VitePress 站点构建，只作为仓库中的历史证据保留；请在仓库里直接打开对应 Markdown。

**现行文档请从[首页](/)导航进入。**

## 1. 归档规则

- 归档文档不再修改；如需更新，写新文档并在下方登记“替代”。
- 新归档命名：`<YYYY-MM-DD>-<slug>.md`，日期取文档产生日期。
- 每篇归档文档顶部应有一行：`> 已归档：<日期> · 原因：<一句话> · 替代：<文档或“无”>`。
- 2026-11 之前的历史文件未强制回填该行。

## 2. 本次归档（2026-11-12）

| 文档 | 原因 | 替代 |
|---|---|---|
| `archive/reference/2026-06-26-legacy-workflow-13node.md` | 描述已归档的 legacy 13 节点图，与当前 Harness 主循环不符 | [架构设计](/guide/architecture) · [运行时与流式协议](/guide/runtime) |
| `archive/plans/2026-10-16-next-steps-roadmap.md` | 一次性路线图；L1/L2 已完成，L6 作废，其余转为按需提案 | [项目交接](/HANDOVER) |
| `archive/plans/2026-10-14-harness-agent-architecture-design.md` | Harness 重构设计，已完成 | [架构设计](/guide/architecture) |
| `archive/plans/2026-10-14-harness-phase0-tools.md` | Phase 0 实施计划，已完成 | [Agent 开发指南](/develop/agent-dev) |
| `archive/plans/2026-10-14-harness-phase1-mainloop.md` | Phase 1 实施计划，已完成 | [运行时与流式协议](/guide/runtime) |
| `archive/qa/01_功能测试用例集.md` | 2026-09 的用例集，针对 Vue 前端与 8000 端口环境 | 现行验证见 [项目交接](/HANDOVER) |
| `archive/qa/02_测试执行报告.md` | 一次性执行报告，环境与版本已变 | 同上 |
| `archive/qa/03_对比分析与改进方案.md` | 时间点对比分析，结论已落地或作废 | 同上 |
| `archive/qa/04_架构专项设计_R12-R23.md` | 专项设计已完成 | [架构设计](/guide/architecture) |
| `archive/reference/2026-10-10-harness-landing-gap-analysis.md` | 2026-10-10 的差距分析，后续交付已覆盖多数结论 | [项目交接](/HANDOVER) |
| `archive/handover/2026-11-02-handover-history.md` | 2026-10 ~ 11 的编年史交接（49KB），保留细节 | [项目交接](/HANDOVER) |

## 3. 历史归档（2026-10 之前）

### 3.1 计划与设计

| 文档 | 内容 |
|---|---|
| `archive/plans/2026-07-02-phase7-multi-mode.md` | 多模式（data/report/doc/task）设计 |
| `archive/plans/2026-08-05-ant-design-x-vue-integration.md` | Vue 版 Ant Design X 集成 |
| `archive/plans/2026-08-19-harness-ui-alignment-design.md` | Harness UI 对齐设计 |
| `archive/plans/2026-08-19-issues-fix-design.md` | 问题修复设计 |
| `archive/plans/2026-10-12-chat-antdx-refactor-design.md` | React 对话渲染层重构 |
| `archive/plans/2026-10-16-legacy-graph-13node-archive.md` | legacy 图归档说明（tag `legacy-graph-13node`） |

### 3.2 研究笔记

| 文档 | 内容 |
|---|---|
| `archive/reference/deepseek-harness-hands-on.md` | Harness 实操笔记 |
| `archive/reference/deepseek-harness-integration-analysis.md` | 集成评估 |
| `archive/reference/deepseek-harness-notes.md` | 源码阅读笔记 |
| `archive/reference/harness-ui-analysis.md` | UI 分析 |
| `archive/reference/runtime-architecture.md` | 旧运行时架构 |

### 3.3 根目录旧文

| 文档 | 内容 |
|---|---|
| `archive/root/项目需求规格说明书.md` / `-V2.md` | 早期需求规格 |
| `archive/root/开发计划.md` | 早期开发计划 |
| `archive/root/配置体系说明书.md` | 旧配置体系 |
| `archive/root/项目审计与改进计划.md` | 审计与改进计划 |
| `archive/root/design-redesign.md` / `phase-e-redesign.md` | 界面重做 |
| `archive/root/project-structure-and-backend-issues.md` | 结构与后端问题清单 |
| `archive/root/AntDesignXVue集成方案.md` / `DataAgent Pro V2.0 开发提示词.md` | 历史方案与提示词 |

### 3.4 测试

| 文档 | 内容 |
|---|---|
| `archive/tests/README.md` | 纯逻辑测试套件归档说明（当前门禁以真实 SSE / MCP 端到端为主） |
