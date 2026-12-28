# 快速开始

> **状态**：现行 · **最后核对**：2026-11-12
> **核对依据**：`backend/pyproject.toml`、`backend/app/main.py`、`frontend-react/vite.config.ts`、`backend/configs/patch.json`。

本文档将指导你从零搭建 DataAgent Pro 的本地开发环境。

## 环境要求

| 组件 | 最低版本 | 说明 |
|------|---------|------|
| Python | 3.11+ | 当前验证 3.12，使用 uv 管理依赖 |
| Node.js | 18+ | 前端构建与开发服务器；OpenWiki 生成使用 22.22 |
| Docker | 20.10+ | 运行 Redis、Milvus、测试数据库 |
| Docker Compose | 2.0+ | 编排多容器服务 |
| Git | 2.30+ | 版本控制 |

## 第一步：克隆项目

```bash
git clone <your-repo-url> data-agent-pro
cd data-agent-pro
```

## 第二步：配置环境变量

```bash
cp .env.example .env
```

### 配置中心 JSON（本地生成）

`backend/configs/*.json` 为运行时配置，**不入库**。仓库只提供同名的 `*.example.json`。

- 后端首次启动时，若缺少运行时文件，会自动从 example 拷贝生成。
- 密钥请在管理台「模型配置」中填写，或写入 `.env` 中对应的环境变量名（如 `OPENROUTER_API_KEY`），**不要**把明文 key 提交到 git。
- 启动日志若出现 `[Setup]` 警告，表示尚未配置可用 LLM；打开管理台按提示完成配置即可。

编辑 `.env` 文件，至少需要配置以下变量：

```ini
# LLM / Provider（实际 provider 配置优先从 configs/llm_providers.json 读取）
LLM_BASE_URL=http://your-llm-server:8000/v1
LLM_API_KEY=your-api-key
LLM_MODEL_NAME=qwen2.5-72b-instruct

# MySQL / Milvus / Redis（docker-compose 会覆盖容器内地址）
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=your-password
MYSQL_DATABASE=business_db

MILVUS_HOST=localhost
MILVUS_PORT=19530

REDIS_URL=redis://localhost:6379/0

# Embedding（阿里云 DashScope）
DASHSCOPE_API_KEY=sk-xxx
EMBEDDING_MODEL=qwen3.7-text-embedding-flash
EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
EMBEDDING_BATCH_SIZE=10

# 知识库
KNOWLEDGE_COLLECTION_NAME=kb_chunks
KNOWLEDGE_WIKI_ROOT=../knowledge
# CI 发布 token，不要提交到仓库
KNOWLEDGE_PUBLISH_TOKEN=<openssl rand -base64 32>
```

## 第三步：启动基础设施

```bash
# 启动 Redis + Milvus + 测试数据库（MySQL + PostgreSQL）
docker-compose up -d

# 验证服务状态
docker-compose ps
```

预期看到 `redis`、`milvus-standalone`、`mysql`、`postgres` 均为 `Up` 状态（另含 etcd / minio 作为 Milvus 的依赖）。

## 第四步：安装后端依赖

```bash
cd backend

# 安装 uv（如果尚未安装）
pip install uv

# 同步所有依赖（含开发依赖）
uv sync --group dev
```

`uv` 会自动创建虚拟环境并安装 `pyproject.toml` 中定义的所有依赖。

## 第五步：启动后端

```bash
# 推荐：显式指定端口 8001（8000 常被系统占用）
uv run uvicorn app.main:app --reload --port 8001

# 或使用入口脚本（固定 8000 + reload，前端需 BACKEND_PORT=8000）
uv run data-agent
```

启动成功后，后端服务运行在 `http://localhost:8001`，API 文档自动生成在：

- Swagger UI：`http://localhost:8001/docs`
- ReDoc：`http://localhost:8001/redoc`

::: tip 当前运行模式
`backend/configs/patch.json` 已设置 `HARNESS_MODE=on`：`data / report / doc` 走 Harness 主循环，`task` 走独立 DeepAgent。修改后可通过 `POST /api/v1/config/patch/reload` 热生效。
:::

## 第六步：安装前端依赖

```bash
cd frontend-react
npm install
```

::: tip 前端目录说明
当前维护的前端位于 `frontend-react/`（React 18.3 + Ant Design X）。仓库中的 `frontend/` 是已冻结的历史 Vue 3 版本，仅作归档参考，镜像构建与开发脚本均不再引用。
:::

## 第七步：启动前端

```bash
npm run dev
```

前端开发服务器运行在 `http://localhost:5173`。

## 第八步：验证

打开浏览器访问 `http://localhost:5173`，根路由会自动进入 `/chat` 对话工作台，你会看到：

1. 左侧会话栏 —— 新建 / 切换 / 删除会话，设置会话长期目标
2. 中间消息区 —— 输入自然语言问题（例如"上个月销售额最高的 10 个产品"），流式展示步骤链、SQL 卡片、数据表格与可视化图表
3. 底部输入区 —— 切换「分析 / 报告」模式、联网搜索开关、深度思考开关、模型选择；生成中显示停止按钮
4. 对话内审批 —— 命中高危 SQL 时，流会在断点挂起并在对话中弹出审批卡片，管理员通过、拒绝或修改 SQL 后同一条流继续输出

## 常见问题

### Docker 服务启动失败

```bash
# 清理旧容器和卷，重新启动
docker-compose down -v
docker-compose up -d
```

### 前端无法连接后端

前端代理默认指向 `http://localhost:8001`，可用 `BACKEND_PORT` 覆盖：

```bash
# 后端跑在 8000 时
BACKEND_PORT=8000 npm run dev
```

对应配置在 `frontend-react/vite.config.ts`：

```typescript
proxy: {
  '/api': {
    target: `http://localhost:${process.env.BACKEND_PORT || 8001}`,
    changeOrigin: true,
  },
}
```

### LLM 连接失败

- 实际 provider 优先从 `backend/configs/llm_providers.json` 读取，`.env` 只提供密钥兜底；
- 打开配置中心确认模型已启用，并用「测试连接」探测地址/鉴权/模型名；
- 若报 `Connection error.`，先确认 `truststore` 注入生效（`app/main.py` 最早期），
  这是上游证书链无法被 certifi 验证的已知问题。

### 测试与构建

```bash
# 后端（当前 72 项）
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q

# 前端（27 项）
cd frontend-react && npx vitest run && npx tsc -b --pretty false && npm run build
```

## 第九步：验证知识库（可选）

启动后打开 `http://localhost:5173/admin/knowledge`：

1. 确认空间列表出现 `personal-<user>`；
2. 管理员可创建 `team` / `org` 空间；
3. `data-platform` 若已有 `active_version`，在「检索测试」输入
   「会话数口径是什么」应返回 Wiki 引用；
4. 发布/回滚需要 `publisher` 或管理员权限。

GitOps / CI 配置见 [知识库文档](../knowledge/openwiki.md)。

## 下一步

- 阅读[架构设计](./architecture.md)了解系统整体设计
- 阅读[运行时与流式协议](./runtime.md)了解 Agent 循环与 SSE 契约
- 阅读 [API 鉴权](../api/introduction.md) 与 [对话接口](../api/chat-api.md)了解接口规范
