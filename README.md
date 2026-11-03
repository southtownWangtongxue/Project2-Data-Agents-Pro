<p align="center">
  <img src="assets/logo.png" alt="DataAgent Pro Logo" width="180" />
</p>

# DataAgent Pro

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License" />
  <img src="https://img.shields.io/badge/Python-3.12-3776AB.svg" alt="Python" />
  <img src="https://img.shields.io/badge/React-18.3-61dafb.svg" alt="React" />
  <img src="https://img.shields.io/badge/FastAPI-async-009688.svg" alt="FastAPI" />
  <img src="https://img.shields.io/badge/LangGraph-1.x-ff6f61.svg" alt="LangGraph" />
  <img src="https://img.shields.io/badge/Ant%20Design%20X-2.9-7056f8.svg" alt="Ant Design X" />
</p>

<p align="center">
  <b>面向业务人员的多智能体数据分析平台 · 用自然语言对话即可查询、分析与可视化企业数据</b>
</p>

<p align="center">
  Text-to-SQL · Multi-Agent · Human-in-the-Loop · 流式响应 · 暗色 UI
</p>

---

## ✨ 特性

- 🤖 **多智能体协作架构（Harness 模式）**：编排 Agent + 专家 Worker（Schema / SQL Coder / Security / Analyst / Reporter / RAG / Misc），自动意图路由与任务分解。
- 💬 **自然语言对话式分析（Text-to-SQL）**：把"统计各表数据量"这类问题自动转换为方言特定的 SQL（MySQL / PostgreSQL / Oracle / SQL Server）。
- 🔒 **"读数据随意，改数据必批"**：写类 SQL（INSERT/UPDATE/DELETE/DROP）自动拦截并进入人工审批流，敏感字段（手机号/身份证）自动脱敏。
- 📊 **即时可视化与导出**：自动生成 ECharts 图表配置，支持 Excel / CSV 导出。
- ⚡ **流式响应（SSE）**：执行计划、SQL、工具调用、分析结论逐 token 流式呈现，首字节 < 1s。
- 🧠 **深度思考（reasoning 流式）**：模型思考内容实时流入「深度思考」卡——生成中自动展开、
  实时计时、多轮思考逐条列表（进行中脉冲 / 完成勾选），完成后折叠；受「深度思考」开关控制。
- 📈 **可观测性三弹窗**：底部读数条常驻「会话统计 / Token 用量 / 上下文已用」——
  轮次步数、模型耗时、TTFT、TPS、真实 token 与缓存命中、上下文三段构成与占比圆环；
  **上下文窗口可在模型菜单或配置中心调整并实时联动**。
- 🧭 **多轮节点切换**：历史会话按「第 N/M 轮」切换查看，轮次下拉直达；思考卡只聚合当前轮。
- 🗂️ **会话管理**：独立「选择对话」弹窗批量删除（分组 + 圆形复选 + 标题与时间），失败可见。
- 🎨 **dsh 风格深色工作台**：单深色令牌体系（弱描边、无多余分隔线）、官方图标、
  MiSans + JetBrains Mono 自托管字体、React Bits 动效（扫光标题 / 聚光卡片 / 星轨描边）；
  基于 **React 18.3 + Ant Design 6 + Ant Design X 2.9**（Bubble.List、Sender、Conversations、
  Welcome、Prompts、ThoughtChain、x-markdown）构建，交互对齐官方独立式样板间。
- 🔌 **动态模型路由与运行时参数**：provider 配置热加载，前端统一选择；
  每个模型可配上下文窗口（192K/300K/600K/1M）与思考强度（Low/High/Max）。
- 📚 **可治理的知识库**：`personal / team / org` 知识空间 + `viewer/editor/publisher/owner`
  RBAC；OpenWiki GitOps 生成 Wiki，按版本发布/回滚，回答带页面/章节引用。
- 🧱 **SQL 资源护栏**：查询长度、60s 超时、200 行 / 1MB 输出上限；大结果集返回
  `truncated=true`，避免拖垮进程/上下文。
- 🧠 **可事件化压缩**：70% 裁剪工具结果、85% 摘要历史；`/compact` 手动压缩，
  压缩过程通过 `context_compressed` 实时可见。
- 🐳 **一键容器化**：Docker Compose 启动 Redis + Milvus + MySQL + 基础设施全套依赖。

## 🏗️ 系统架构

**控制面 + 数据面 + 专家 Worker（Harness Pattern）**

```
用户自然语言
     │
     ▼
┌──────────────────────────────────────────────────────────┐
│                      Orchestrator Agent                     │
│              意图解析 · 任务分解 · 动态路由 · 状态管理         │
└──────────────────────────────────────────────────────────┘
     │
     ├─ 通用/闲聊 ──────────────► Misc Agent ──────► 流式输出
     │
     └─ 数据分析 ──► Schema Agent (动态加载表结构)
                       │
                       ▼
                   SQL Coder Agent (方言 SQL + 自纠错重试)
                       │
                       ▼
                  Security Agent (读/写分类)
                       ├─ SELECT ─► 执行 SQL ─► Analyst Agent (统计/同比/环比/异常)
                       │                │
                       │                ▼
                       │           Reporter Agent (ECharts / Excel / CSV)
                       │                │
                       │                ▼
                       │           流式输出 ◄── 思维链可视化
                       │
                       └─ 写类 DML/DDL ─► 挂起 Graph ─► 审批流 ─► 管理员通过/拒绝
```

工作流以 **LangGraph 1.x 状态图**实现，通过 Redis `checkpointer` 持久化中断状态（默认 TTL 1 小时），支持 Human-in-the-Loop 的 interrupt / resume。

此外，项目借鉴 **DeepSeek Harness** 的工程设计，落地了事件溯源（会话 append-only 事件日志 + 投影 + Fork）、分层提示词组装、能力接缝（search/storage 后端可替换）与类型化流式协议四项能力，均以 feature flag 门控灰度（详见 `docs/reference/harness-landing-gap-analysis.md`）。

### 知识库与 ACL

```text
knowledge/<space_slug>/source/      人工维护：数据字典 / 指标口径 / SOP
        │  OpenWiki（CI，Node 22）
        ▼
knowledge/<space_slug>/openwiki/     Markdown + .claims + manifest
        │  publish-wiki（X-Publish-Token）
        ▼
kb_space / kb_document / kb_wiki_version
        │
        ▼
kb_chunks（Milvus：space_id / doc_id / status / version）
        │
        ▼
KnowledgePrincipal → 可访问空间过滤 → 引用回答
```

- `personal` 仅本人；`team` 按成员角色；`org` 全员只读；
- `viewer < editor < publisher < owner`，平台管理员跨空间兜底；
- 发布失败保留旧 `active_version`，回滚只切换版本指针；
- 发布/回滚/成员/文档操作写 `kb_audit`。

## 🧩 技术栈

| 层 | 技术 |
|---|---|
| 后端框架 | Python 3.12 · FastAPI（异步 + SSE 流式） |
| Agent 编排 | LangGraph 1.2.x（状态图 · Human-in-the-Loop） |
| Agent 框架 | LangChain 1.4.x · deepAgents 0.7.x（`create_deep_agent`）· langchain-openai 1.7.x |
| 前端 | React 18.3 · Vite 5 · TypeScript · Ant Design 6 · Ant Design X 2.9（x-markdown）· zustand · ECharts |
| 前端视觉 | 单深色令牌 · `@ant-design/icons` · MiSans VF（`misans`）· JetBrains Mono（`@fontsource`）· `motion`（React Bits 组件） |
| ORM / 驱动 | SQLAlchemy（多方言：MySQL / PostgreSQL / SQL Server / Oracle） |
| 向量库 | Milvus 2.x（`kb_chunks`，space_id/version 标量过滤） |
| Embedding | 阿里云 DashScope `qwen3.7-text-embedding-flash`（1024 维，批量 10 条） |
| 缓存 / 状态 | Redis（Graph 中断状态快照，TTL 1h） |
| LLM | OpenAI 兼容 provider（DashScope/Qwen、OpenRouter 等），配置热加载 |
| 知识编译 | OpenWiki 0.7.x（CI 离线生成，不进请求链路） |
| 部署 | Docker / Docker Compose · Nginx · GitHub Actions（镜像 + 知识库发布） |
| 文档 | VitePress |

## 🚀 快速开始

### 前置条件

- Python 3.11+（当前验证 3.12）、Node.js 18+（OpenWiki 生成需要 Node.js 22.22）
- Redis、MySQL、Milvus（可直接用 Docker Compose 启动）
- 可用的 LLM provider（Qwen / GLM 等）API Key
- Embedding：默认阿里云 DashScope `qwen3.7-text-embedding-flash`，需 `DASHSCOPE_API_KEY`

### 1. 克隆并启动基础设施

```bash
git clone <your-repo-url> DataAgent-Pro
cd DataAgent-Pro

cp .env.example .env          # 按需填写 LLM Key 与数据库密码
docker-compose up -d          # 启动 Redis / MySQL / Milvus 等
```

### 2. 启动后端

```bash
cd backend
uv sync --group dev                          # 安装依赖（建议使用 uv）
uv run uvicorn app.main:app --reload --port 8001
```

> 默认示例端口写 **8001**：部分环境（如公司电脑）`8000` 被系统占用，前端 dev 代理默认也指向
> `8001`（可用 `BACKEND_PORT` 覆盖）。若你的 8000 空闲，改成 8000 并同步设置前端 `BACKEND_PORT=8000` 即可。

后端启动后接口文档：`http://localhost:8001/docs`

知识库相关配置（`.env`）：

```ini
DASHSCOPE_API_KEY=sk-xxx
EMBEDDING_MODEL=qwen3.7-text-embedding-flash
EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
EMBEDDING_BATCH_SIZE=10

KNOWLEDGE_COLLECTION_NAME=kb_chunks
KNOWLEDGE_WIKI_ROOT=../knowledge
# CI 专用，不要提交；生成方式：openssl rand -base64 32
KNOWLEDGE_PUBLISH_TOKEN=replace-with-random-token
```

`EMBEDDING_API_KEY` 未单独配置时会自动复用 `DASHSCOPE_API_KEY`。知识库业务说明见
[docs/advanced/rag-config.md](docs/advanced/rag-config.md) 与
[docs/knowledge/openwiki.md](docs/knowledge/openwiki.md)。

### 3. 启动前端

```bash
cd frontend-react
npm install
npm run dev                   # 开发服务器，默认 http://localhost:5173
# 后端不在 8001 时：
# BACKEND_PORT=8000 npm run dev
```

> 历史 Vue 3 前端已冻结归档在 `frontend/`（tag `vue-legacy`），不再维护；镜像与 CI 均以 `frontend-react/` 为准。
> 前端为**单深色主题**（无亮色切换）；MiSans / JetBrains Mono 为自托管字体，构建产物含 unicode-range 切片。

登录默认管理员账号：`admin` / `12345678`

### 4. 开始对话

打开 `http://localhost:5173`，登录后直接进入对话工作台（根路由 `/` 已重定向到 `/chat`，无独立介绍首页），即可用自然语言提问，例如：

> 「统计数据库总表数」「帮我分析各区域销售额的同比变化」

## 🐳 Docker 部署

DataAgent Pro 采用**单体镜像**（前端 + 后端一体，`nginx + uvicorn + supervisord` 同容器管理），由 GitHub Actions 自动构建并发布到 Docker Hub，生产环境一个 Compose 文件全量部署全部服务。

### 本地构建单体镜像

```bash
# 构建上下文为项目根目录（多阶段：前端 dist 构建 + 后端 uv 依赖）
docker build -t <username>/data-agent:latest .
```

### 使用 GitHub Actions 自动发布到 Docker Hub

仓库内置 `.github/workflows/docker-image.yml`，触发即自动构建并发布到 Docker Hub（多架构 `amd64` + `arm64`）：

| 触发方式 | 生成的 tag |
|---|---|
| push `data_agent_pro` 分支 | `sha-<短哈希>` |
| push `v*` tag（如 `v1.0.0`） | `v1.0.0` + `latest` |
| 手动 `workflow_dispatch` | `sha-<短哈希>` |

**① 配置 Secrets**（GitHub 仓库 → Settings → Secrets and variables → Actions）：

| Secret | 值 |
|---|---|
| `DOCKERHUB_USERNAME` | Docker Hub 用户名 |
| `DOCKERHUB_TOKEN` | Docker Hub Access Token（勿用登录密码） |

**② 推送 tag 触发构建**：

```bash
git tag v1.0.0
git push origin --tags
```

**③ 构建产物镜像**：

```
<username>/data-agent:latest
<username>/data-agent:v1.0.0
```

### 生产部署（一条命令全量）

`docker-compose.yml` 同时编排基础设施（Redis / etcd / MinIO / Milvus / MySQL / PostgreSQL）与应用单体容器：

```bash
# 1. 准备 .env（数据库密码 + LLM 密钥）
cp .env.example .env

# 2. 设置镜像参数并拉起全部服务
export DOCKERHUB_USERNAME=<你的用户名>
export IMAGE_TAG=latest          # 或发布版本号 v1.0.0
docker compose up -d
```

部署完成后访问 `http://localhost`（默认管理员 `admin` / `12345678`）。

**配置持久化**：应用容器挂载 `agent_configs` / `agent_skills` / `agent_resources` / `agent_logs` 四个卷，MCP/LLM/Skill 配置 JSON 支持 watchdog 热更新（改文件即生效），首次启动自动初始化默认配置，容器重建不丢。

**知识库产物**：镜像构建时会把 `knowledge/` 复制到 `/app/knowledge`，并通过
`KNOWLEDGE_WIKI_ROOT=/app/knowledge` 读取。生产环境更新 Wiki 推荐走 CI 的
`publish-wiki/archive`（上传 zip），不依赖容器文件系统；本地/手工发布也可直接改
`knowledge/<space_slug>/openwiki/` 后调用 JSON 发布接口。

完整部署说明见 [docs/guide/deployment.md](docs/guide/deployment.md)。

## 📁 项目结构

```
DataAgent-Pro/
├── backend/                  # FastAPI 后端
│   ├── app/
│   │   ├── harness/          # **主路径**：stream_harness / agent_factory / sse_bridge / sql_gate / tools
│   │   ├── knowledge/        # 空间 ACL / 引用 / Wiki 发布 / 回滚
│   │   ├── core/             # LLM 路由（含 reasoning 补丁）/ usage_metrics / event_sourcing / hitl / config
│   │   ├── api/v1/           # chat、config_api、knowledge_api、approve、skills/plugins…
│   │   ├── models/           # ChatSession / ChatNode / SessionEvent / KbSpace 等
│   │   ├── rag/              # embeddings / retriever / wiki_ingest / citations
│   │   ├── agents/           # legacy 13 节点专家（Misc/RAG/Schema/SQL Coder/Security/Analyst/Reporter）
│   │   ├── graph/            # legacy LangGraph 状态图（tag legacy-graph-13node）
│   │   ├── deepagent/        # 独立 DeepAgent 路径（mode=task）
│   │   ├── db/ skills/ utils/
│   │   └── tests/            # 当前 72 个回归测试
│   └── configs/              # llm_providers.json 等（热加载）
├── frontend-react/           # React 18.3 前端（当前维护版本）
│   └── src/
│       ├── pages/Chat.tsx         # 对话工作台
│       ├── pages/admin/           # 模型 / 技能 / 插件 / MCP / 知识库
│       ├── components/chat/       # ProcessPanel / 消息卡片 / StatPopovers / TurnNavigator…
│       ├── components/knowledge/  # 空间详情 / 文档 / 成员 / 版本 / 检索测试
│       ├── components/bits/       # Icon / Markdown / reactbits
│       ├── sdk/                   # protocol / reducer / history / blocks
│       └── stores/                # zustand：chat / auth / config / admin / knowledge
├── knowledge/                # 知识源 + OpenWiki 产物（<space_slug>/source + openwiki）
├── frontend/                 # Vue 3 前端（已冻结，tag vue-legacy 归档）
├── docs/                     # VitePress 文档 + HANDOVER + 知识库文档
├── deploy/                   # nginx.conf / supervisord.conf / entrypoint.sh
├── init-scripts/             # 数据库初始化 SQL
├── scripts/                  # validate_openwiki.py 等
├── .github/workflows/        # 镜像发布 + 知识库生成/发布
├── Dockerfile                # 单体镜像（含 knowledge/ → /app/knowledge）
└── docker-compose.yml        # 基础设施 + 单体应用，IMAGE_TAG 参数化
```

## 🔌 核心 API

| 方法 | 路径 | 说明 |
|---|---|---|
| `POST` | `/api/v1/chat/completions` | 核心对话（SSE：文本 / 图表配置 / 中间状态） |
| `POST` | `/api/v1/chat/approve` | 对话内审批决策（高危 SQL，流内挂起后恢复续流） |
| `POST` | `/api/v1/chat/cancel` | 中断 Agent 执行 |
| `GET` | `/api/v1/chat/sessions` | 会话列表（支持 `limit/offset/archived`）/ 详情 / 重命名 / 删除 |
| `PATCH` | `/api/v1/chat/sessions/{id}/archive` | 归档 / 恢复（前端当前不展示，接口保留） |
| `GET`/`PUT` | `/api/v1/chat/sessions/{id}/goal` | 会话长期目标（注入 system prompt） |
| `PATCH` | `/api/v1/config/llm/{id}/runtime` | 模型运行时参数：上下文窗口 / 思考强度 |
| `GET` | `/api/v1/datasource/list` | 列出可访问数据源 |
| `POST` | `/api/v1/export/{csv,excel}` | 异步导出 Excel / CSV |
| `GET` | `/api/v1/knowledge/spaces` | 当前用户可访问空间 |
| `POST` | `/api/v1/knowledge/spaces` | 管理员创建 team/org 空间 |
| `GET`/`POST` | `/api/v1/knowledge/spaces/{id}/documents` | 文档列表 / 上传 |
| `POST` | `/api/v1/knowledge/spaces/{id}/publish-wiki` | 发布本地 Wiki 目录 |
| `POST` | `/api/v1/knowledge/spaces/by-slug/{slug}/publish-wiki/archive` | CI 上传 zip 发布 |
| `POST` | `/api/v1/knowledge/spaces/{id}/rollback` | 切换 `active_version` |
| `POST` | `/api/v1/knowledge/search` | 按当前用户 ACL 检索 |

SSE 事件类型（20 类，只增不改）：`thread_id` · `status` · `thinking` · `reasoning` · `token` · `tool_call` · `tool_result` · `sql` · `result` · `chart` · `plan` · `clarification` · `error` · `title` · `done` · `approval_required` · `quality_feedback` · `node_started` · `usage` · **`context_compressed`**。

> `usage` 为扁平结构：token 明细（input/output/cached/uncached/total/cache_hit_ratio）+ `context`
> 三段估算（system_prompt/tool_defs/messages/window/used_pct）。窗口取当前 provider 的
> `context_window`（模型菜单与配置中心可改，默认 1M），前端三弹窗与分母据此实时联动。
>
> `context_compressed` 用于工具结果裁剪与历史摘要，`stage=trim_tools|summarize`；
> `/compact` 手动压缩后仍以该事件反馈状态。

## 📚 文档

完整文档（需求规格、配置体系、开发计划）基于 VitePress 构建，位于 `docs/`：

- **项目交接文档**（架构现状 / 踩坑 / 待办）：`docs/HANDOVER.md`
- **Harness 架构落地差距分析**：`docs/reference/harness-landing-gap-analysis.md`
- **智能体协作指南**（跨工具通用）：`AGENTS.md` · Claude 专属：`CLAUDE.md`
- **知识库 GitOps / 权限**：`docs/knowledge/openwiki.md` · `docs/knowledge/permissions.md`
- **RAG 配置**：`docs/advanced/rag-config.md`
- 对话渲染层重构设计（归档）：`docs/archive/plans/2026-10-12-chat-antdx-refactor-design.md`
- 对话界面对齐官方样板间规范：`docs/reference/chat-ui-playground-alignment.md`
- 需求规格说明书、配置体系说明书：`docs/`

本地预览文档：

```bash
cd docs
npm install
npm run docs:dev
```

## ✅ 质量验证

- 前端 `tsc -b` 类型检查 + `vite build` 通过；`vitest` **27 passed**
- 后端 `pytest tests/ -q` **72 passed**（usage 计量 / 事件投影 / SQL 护栏 / 压缩 / 知识库 ACL / 归档安全）
- **MCP 端到端为主门禁**（chrome-devtools 走真实页面 + 真实 HTTP/SSE/DB）：会话列表与切换、
  流式对话（含思考/工具/SQL/结果/图表）、三弹窗真实数据、多轮切换、选择对话删除、模型运行时参数
- Windows 构建提示：`vite build` 需把 `TEMP/TMP` 指向仓库内目录（沙箱限制写系统临时目录）

## 🤝 贡献

欢迎提交 Issue 与 Pull Request。开发前请阅读 `CLAUDE.md` 了解架构约定与约束（尤其是"读数据随意、改数据必批"的安全红线）。

## 📄 License

[MIT](./LICENSE)
