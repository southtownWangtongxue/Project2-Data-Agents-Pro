---
type: ci-integration
title: OpenWiki 生成与 GitHub Actions 定时更新
description: 说明 .github/workflows/openwiki-update.yml 的定时调度与手动触发、Node 22 与 openwiki@0.7.2 的安装方式、provider/模型/密钥环境变量来源、continue-on-error 下失败仍保留部分生成结果并开 PR 的语义，以及 AGENTS.md 中对生成 wiki 的读取与不手改约定。
tags: [ci, github-actions, openwiki, automation, secrets, operations]
verified:
  - by: openwiki/0.7.2
    at: 2026-12-28T03:07:14.186Z
sources:
  - id: openwiki-source-6d4b4e707b8d60b6ccfa3425
    resource: repo://.github/workflows/openwiki-update.yml
  - id: openwiki-source-8037e2358a2c4f9b2c722a11
    resource: repo://AGENTS.md
  - id: openwiki-source-dea6972e3c9dce47582284c2
    resource: repo://architecture.md
  - id: openwiki-source-1e070bd06f56236976f663d8
    resource: repo://sop.md
generated: { by: "openwiki/0.7.2", at: "2026-12-28T03:07:14.186Z" }
---

# OpenWiki 生成与 GitHub Actions 定时更新

本页聚焦仓库内**唯一**的自动化工作流 [`.github/workflows/openwiki-update.yml`](../../.github/workflows/openwiki-update.yml)：它如何被触发、装了什么、用哪些凭据调用模型、失败时为什么仍然会开 PR，以及 `AGENTS.md` 对"生成的 wiki 该怎么读、能不能手改"给出的约定。

> **证据边界**：本页所有命题都来自仓库内可核对的事实——工作流 YAML、`AGENTS.md` 与 `openwiki/` 下的运行态/运行记录文件。工作流调用的 `openwiki` CLI 是外部 npm 包（`openwiki@0.7.2`），其内部实现不在本仓库中，相关描述只到"命令行参数与观测到的产物"为止。

## 触发方式与权限

工作流名为 `OpenWiki Update`，有两条触发路径：

| 触发 | 配置 | 用途 |
|---|---|---|
| 定时 | `schedule: cron "0 8 * * *"` | 每天 08:00 UTC 自动刷新 wiki |
| 手动 | `workflow_dispatch` | 需要立即刷新时由人触发 |

工作流级权限被显式收敛为 `contents: write` 与 `pull-requests: write`——这两项正是"提交分支并创建 PR"所需的最小集合，与 `architecture.md` 中"CI 不持有管理员 JWT"的安全边界一致：CI 只用 GitHub 自带的 `GITHUB_TOKEN` 类权限与发布令牌，不接触业务系统账号。

## 执行步骤与顺序

job `update` 在 `ubuntu-latest` 上顺序执行六个步骤，其中"运行 OpenWiki"是唯一允许失败的核心步骤：

<!-- openwiki: mermaid parse failed and this diagram was converted to a text fence so it does not break rendering. Fix the diagram source and restore the mermaid fence. Parser error: Heuristic: an unescaped angle bracket inside a label breaks rendering; rephrase the label. -->
```text
flowchart TD
    A["checkout fetch-depth 0"] --> B["setup-node 22"]
    B --> C["npm install -g openwiki@0.7.2 mermaid jsdom"]
    C --> D["openwiki code --update --print<br/>continue-on-error true"]
    D --> E["rm -f openwiki/.run.json"]
    E --> F["计算 add-paths 列表"]
    F --> G["create-pull-request<br/>分支 openwiki/update"]
    G --> H{"openwiki outcome 是 failure"}
    H -- "是" --> I["exit 1 让 job 失败"]
    H -- "否" --> J["job 成功"]
```

图说明：核心步骤被 `continue-on-error: true` 包裹，后续清理、建 PR、注释步骤用 `if: ${{ !cancelled() }}` 保证尽量执行，最后一步再把失败显式传播给 job 状态。

### 为什么必须 `fetch-depth: 0`

checkout 步骤显式设置了 `fetch-depth: 0`，注释给出了理由：`openwiki code --update` 需要把 `HEAD` 与"上次已文档化的那个 commit"做 diff，浅克隆会把这个 commit 藏起来，导致更新在**空变更摘要**上运行（即无法判断该更新哪些页面）。这是本工作流最容易踩的坑——把 `fetch-depth` 改回默认值会使定时更新静默退化为"看起来成功但没有真正更新"。

### Node 版本与安装内容

- `actions/setup-node` 固定 `node-version: "22"`。这与 `architecture.md` 的组件图中"OpenWiki（CI，Node 22）"的表述一致，是流水线生成侧的运行时前提。
- 安装命令为：

```bash
npm install --global openwiki@0.7.2 mermaid@11.16.0 jsdom@29.1.1
```

  `openwiki` 被**钉死在 0.7.2**，因此升级 OpenWiki 是一次显式的、需要评审工作流改动的动作，而不是定时任务悄悄漂移。`mermaid` 与 `jsdom` 是可选依赖，按注释说明它们让 Mermaid 图在生成后被高保真校验（解析失败的 mermaid 围栏会被降级为纯文本围栏）；若某个 wiki 不含任何 Mermaid 图，这两项可以从安装命令中移除。本仓库的 wiki 页面含 Mermaid 图，因此这里保留它们。

## 模型与凭据配置

运行步骤通过环境变量注入 provider、模型与密钥，全部来自 GitHub 仓库级的 Secrets/Vars，不写在仓库文件里：

| 环境变量 | 来源 | 作用 |
|---|---|---|
| `OPENWIKI_PROVIDER` | 工作流字面量，值为 `openai-compatible` | 选择 OpenAI 兼容协议的 provider |
| `OPENAI_COMPATIBLE_API_KEY` | `secrets.OPENAI_COMPATIBLE_API_KEY` | 模型 API 密钥 |
| `OPENAI_COMPATIBLE_BASE_URL` | `vars.OPENAI_COMPATIBLE_BASE_URL` | API 网关地址 |
| `OPENWIKI_MODEL_ID` | 工作流字面量，值为 `deepseek-chat` | 生成所用模型 |
| `OPENWIKI_LANGSMITH_API_KEY` | `secrets.OPENWIKI_LANGSMITH_API_KEY` | LangSmith 连接器在 code 模式下拉取上下文时的认证 |
| `LANGSMITH_API_KEY` | `secrets.LANGSMITH_API_KEY` | 可选：把本次 OpenWiki 运行本身 trace 到 LangSmith |
| `LANGCHAIN_PROJECT` | `openwiki` | trace 归属项目 |
| `LANGCHAIN_TRACING_V2` | `"true"` | 开启 tracing |

运维要点：

- 注意 `OPENAI_COMPATIBLE_BASE_URL` 取自 **vars** 而非 secrets——地址不是机密，密钥才是。这两者在仓库设置中是两处不同的配置入口，配置新环境时不要漏配 `vars` 侧。
- LangSmith 连接器使用独立密钥 `OPENWIKI_LANGSMITH_API_KEY`；工作流注释说明若需接入额外 workspace，应新增 `OPENWIKI_LANGSMITH_API_KEY_2`、`_3` …… 形式的仓库 secret 并在此处补对应的 env 条目，这是该工作流的扩展点。
- `LANGSMITH_API_KEY` / `LANGCHAIN_*` 只影响可观测性（把这次 Agent 运行 trace 到 LangSmith 的 `openwiki` 项目），与生成内容无关，缺失时不应阻断生成。

## 临时运行态：openwiki/.run.json

`openwiki/.run.json` 是 OpenWiki 的**临时运行态**文件（记录 `runId`、`mode`、`phase`、`startedAt`、语言、目标 `targetGitHead`、页面计划 `plan.pages` 等），只在一次生成过程中有意义。工作流专门用一个步骤清理它：

```bash
rm -f -- openwiki/.run.json
```

该步骤使用 `if: ${{ !cancelled() }}` 且不依赖生成步骤成功，因此**即使 OpenWiki 失败，运行态文件也不会被提交**。这带来两个重要后果：

1. 本仓库检出中看到的 `openwiki/.run.json` 不是被 commit 的产物，而是某次本地/中断运行留下的痕迹（它记录的 `phase: generating` 与 `.last-update.json` 中的 `status: interrupted` 一致）。修改工作流或排查时不要把它的存在当成"应该提交的文件"。
2. `.run.json` 里的 `plan.pages` 与 `sourceFingerprint`、`targetGitHead` 是**本地推断生成计划**的好线索，但不属于仓库的持久契约；持久化的页面元信息在 `openwiki/.page-manifest.json` 与 `openwiki/.last-update.json` 中。

## 提交范围与 PR 语义

### add-paths 列表

`List OpenWiki update paths` 步骤动态拼出 `add-paths`：

```bash
paths=openwiki,AGENTS.md,.github/workflows/openwiki-update.yml
if [ -e CLAUDE.md ]; then paths="$paths,CLAUDE.md"; fi
```

也就是说，一次更新 PR 只会暂存 `openwiki/`、`AGENTS.md`、工作流自身，以及（当存在时的）`CLAUDE.md`。这里的注释点出一个坑：`CLAUDE.md` 必须先判断存在再拼进列表，否则 `git add` 遇到不存在的路径会失败并**什么都不暂存**。`AGENTS.md` 与 `CLAUDE.md` 被纳入，是因为 OpenWiki 会写入带 `<!-- OPENWIKI:START -->` / `<!-- OPENWIKI:END -->` 标记的引导段落。

### 分支与提交

PR 由 `peter-evans/create-pull-request` 创建，固定使用分支 `openwiki/update`、提交信息与标题 `docs: update OpenWiki`。固定分支名意味着后续定时运行会**复用同一个 PR 分支**并追加提交，而不是每天堆一个新 PR。

创建后还有一个 `Annotate` 步骤，用 `::notice` 注解把 `pull-request-url` 打到 Actions 日志里，方便在时序日志中直接点开 PR。

### 失败时仍保留部分生成结果

这是本工作流最需要理解的设计：

- `Run OpenWiki` 步骤带 `continue-on-error: true`，所以生成失败**不会**让后续步骤跳过。
- 清理、计算路径、创建 PR 三步都带 `if: ${{ !cancelled() }}`，会照常执行——于是失败前已经写出的页面仍然会被提交进 PR。
- PR 正文显式写入 `OpenWiki result: ${{ steps.openwiki.outcome }}`，并声明：当结果为 `failure` 时，该 PR **有意只保留失败前已完成的页面**；合并它即可让这部分进度成为下一次定时运行的基线。
- 但这不等于"失败被吞掉"：最后一步 `Propagate OpenWiki failure` 在 `steps.openwiki.outcome == 'failure'` 时 `exit 1`，把 job 标红，保证失败在 Actions 侧可见。

因此正确的运维读法是：**PR 存在 ≠ 生成成功**，必须同时看 job 结论与 PR 正文里的 `OpenWiki result`。若两者冲突，以 job 失败为准——PR 只是部分进度快照，合并它是为了给下一次运行建立基线，而不是宣布 wiki 已完整更新。

## AGENTS.md 中的读取与不手改约定

`AGENTS.md` 中由 OpenWiki 维护的段落（`<!-- OPENWIKI:START -->` … `<!-- OPENWIKI:END -->`）规定了两件事：

**读取约定**——`openwiki/` 被定性为"可选的、just-in-time 的上下文，不是必需的启动阅读材料"：

- 不要在任务开始时枚举、预加载或搜索 wiki；
- 只在用户主动要求、或遇到不熟悉的架构/依赖行为、或读源码后仍有重要不确定性时才检索；问题被证伪/坐实后就停止；
- 有 OpenWiki 检索工具时用 `openwiki_search` 取上下文、`openwiki_read` 读完整小节；搜索返回 `workspace_required` 时要向用户确认 workspace 后重试；需要发现 workspace/wikis 归属时用 `openwiki_list_workspaces` / `openwiki_list_wikis`；
- 检索工具不可用时，退化为读 `openwiki/quickstart.md` 并沿其链接跳转；
- 源码与测试始终是权威，简报中的未知项与待评审项是验证缺口，不是自动需求。

**不手改约定**——`AGENTS.md` 明确写着：定时工作流会刷新 wiki，**除非被明确要求，否则不要手工编辑生成的 OpenWiki 页面；优先修改源代码/文档，让 OpenWiki 重新生成**。这与 `sop.md` 中"不要手工修改已发布的历史版本"是同一类约束的两个层面：前者约束本地/Agent 对生成物的写操作，后者约束已发布版本。

## 变更与排错速查

| 症状 | 优先检查 |
|---|---|
| 更新 PR 内容为空或明显没更新 | checkout 是否仍为 `fetch-depth: 0` |
| 生成步骤失败但仍有 PR | 正常现象；读 PR 正文 `OpenWiki result` 与 job 红色结论，判断是部分进度 |
| 模型认证失败 | 仓库 secret `OPENAI_COMPATIBLE_API_KEY` 与 var `OPENAI_COMPATIBLE_BASE_URL` 是否齐备 |
| LangSmith 连接器拉取失败 | secret `OPENWIKI_LANGSMITH_API_KEY`；多 workspace 时是否补了 `_2`/`_3` 及对应 env |
| Mermaid 图被降级为纯文本 | 安装步骤是否仍带 `mermaid` + `jsdom` |
| 提交里出现 `openwiki/.run.json` | 清理步骤是否被误删或加上成功条件 |
| `git add` 什么都没暂存 | `add-paths` 中是否有本不存在的路径（如未做 `CLAUDE.md` 存在性判断） |

## 相关页面

- [知识库端到端架构与发布入库链路](../architecture/publish-and-ingest-pipeline.md)：本工作流产出的 `openwiki/` 在整条发布入库链路中的位置。
- [知识库发布、回滚与事故处理 SOP](../operations/release-rollback-sop.md)：合并 PR 之后的发布/回滚职责与禁止事项。
- [Quickstart：本仓库导航](../quickstart.md)：源码（知识源文件）与生成物（`openwiki/`）的边界与任务路由。
