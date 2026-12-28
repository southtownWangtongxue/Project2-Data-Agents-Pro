# OpenWiki GitOps 接入

> **状态**：现行 · **最后核对**：2026-11-12
> **核对依据**：`.github/workflows/knowledge-openwiki-generate.yml`、`knowledge-wiki-publish.yml`、`scripts/validate_openwiki.py`、`backend/app/api/v1/knowledge_api.py`。

知识库采用「Git 生成 → OpenWiki 编译 → PR 评审 → 发布 API → Milvus」的流水线。OpenWiki 不进入 FastAPI 请求链路。

## 1. 目录约定

```text
knowledge/
  <space_slug>/                 # 必须与 kb_space.slug 一致
    source/                     # 人工维护的知识源（唯一事实来源）
      data-dictionary.md
      metrics.md
      sop.md
      architecture.md
    openwiki/                   # OpenWiki 产物（发布 API 读取这里）
      index.md
      concepts/*.md
      .claims/**/*.json
      .page-manifest.json
```

后端路径由 `KNOWLEDGE_WIKI_ROOT` 决定：

| 环境 | 取值 | 说明 |
|---|---|---|
| 本地（`cd backend` 启动） | `../knowledge` | 指向项目根 `knowledge/` |
| Docker 容器 | `/app/knowledge` | `ENV` + compose 覆盖，镜像内 `COPY knowledge/` |
| 自定义部署 | 自定义 | 只能指向受控目录，禁止用户传入 |

后端只读取 `KNOWLEDGE_WIKI_ROOT/<space_slug>`，不接受请求参数指定任意路径。

## 2. 角色与职责

| 角色 | 职责 |
|---|---|
| `editor` | 修改 `source/`，提交 PR |
| `publisher` | 评审生成结果、触发发布、执行回滚 |
| `owner` | 管理空间成员、归档空间 |
| 平台管理员 | 跨空间兜底、处理发布事故 |

## 3. 生成（OpenWiki → PR）

工作流：`.github/workflows/knowledge-openwiki-generate.yml`

- 触发：手动 `workflow_dispatch` 或每周一 02:00 UTC；
- 步骤：
  1. 在临时目录用 `source/` 初始化独立 Git 仓库（只扫描知识源，不扫描主仓库代码）；
  2. 运行 `openwiki code --update --print --language zh-CN`；
  3. 校验产物：`python scripts/validate_openwiki.py --root knowledge/data-platform/openwiki`；
  4. 用 `peter-evans/create-pull-request` 提交 PR（分支 `knowledge/openwiki-data-platform`）。

校验脚本会检查：frontmatter `title`、Claims 结构与 `repo://` 证据、manifest 与页面一致、疑似密钥。

## 4. 评审与发布（PR → publish-wiki）

工作流：`.github/workflows/knowledge-wiki-publish.yml`

- PR：只校验已提交的 `openwiki/` 产物；
- push 到 `data_agent_pro`：校验通过后打包 zip 调用发布接口。

发布接口（不依赖共享文件系统）：

```bash
curl --fail -X POST \
  "$KNOWLEDGE_API_URL/api/v1/knowledge/spaces/by-slug/data-platform/publish-wiki/archive" \
  -H "X-Publish-Token: $KNOWLEDGE_PUBLISH_TOKEN" \
  -F "version=$(date -u +%Y%m%d%H%M)-${GITHUB_SHA::7}" \
  -F "commit_sha=${GITHUB_SHA::7}" \
  -F "archive=@openwiki-data-platform.zip"
```

- zip 根目录应为 `openwiki/`（后端也兼容平铺 Markdown）；
- 服务端限制：30MB 归档、2000 文件、解压后 100MB，拒绝路径穿越；
- 解压到临时目录后按 section 切片 → embedding → 写入 `kb_chunks`；
- 成功才切换 `kb_space.active_version`，失败保留旧版本。

未配置公网 `KNOWLEDGE_API_URL` 时（CI 自动发布会跳过），本地一键发布已提交的产物：

```powershell
# 在项目根目录执行（需本地后端已在 8001 端口运行，token 自动从 .env 读取）
backend/.venv/Scripts/python.exe scripts/publish_openwiki.py
# 指定其它空间或后端地址：
backend/.venv/Scripts/python.exe scripts/publish_openwiki.py --slug data-platform --url http://127.0.0.1:8001
```

本地自建仓库（后端已挂载 `knowledge/`）也可直接调用 JSON 接口：

```bash
curl -X POST \
  -H "X-Publish-Token: $KNOWLEDGE_PUBLISH_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"version":"20261102-1","commit_sha":"<sha>"}' \
  "$KNOWLEDGE_API_URL/api/v1/knowledge/spaces/<space_id>/publish-wiki"
```

## 5. 发布 token

```bash
# 生成
openssl rand -base64 32
# 写入本地 .env（已被 .gitignore 忽略）
KNOWLEDGE_PUBLISH_TOKEN=<随机串>
```

- CI 只使用该 token，**不允许把管理员 JWT 或管理员密码写进仓库/流水线日志**；
- `KNOWLEDGE_PUBLISH_TOKEN` 为空时，发布接口只接受管理员或空间 `publisher`；
- token 泄露时轮换 `.env` 与 GitHub Secret 即可，旧 token 立即失效。

GitHub 侧配置（仓库 Settings → Secrets and variables → Actions）：

| 类型 | 名称 | 用途 |
|---|---|---|
| Secret | `KNOWLEDGE_PUBLISH_TOKEN` | 调用发布接口，与后端 `.env` 一致 |
| Secret | `DASHSCOPE_API_KEY` | 默认模型源（DashScope）凭据 |
| Secret | `OPENAI_COMPATIBLE_API_KEY` | 可选，第三方 OpenAI 兼容平台 Key（配置后优先于 `DASHSCOPE_API_KEY`） |
| Variable | `KNOWLEDGE_API_URL` | 后端公网地址，例如 `https://data-agent.example.com`；留空则跳过 CI 自动发布 |
| Variable | `OPENWIKI_MODEL_ID` | 可选，默认 `qwen3.8-flash` |
| Variable | `OPENAI_COMPATIBLE_BASE_URL` | 可选，默认 `https://dashscope.aliyuncs.com/compatible-mode/v1`，可改为第三方兼容接口地址 |

设置示例：

```bash
gh secret set KNOWLEDGE_PUBLISH_TOKEN --body "$(grep KNOWLEDGE_PUBLISH_TOKEN .env | cut -d= -f2-)"
gh secret set DASHSCOPE_API_KEY --body "sk-xxx"
gh variable set KNOWLEDGE_API_URL --body "https://data-agent.example.com"
```

## 6. 发布语义

- 只有 `status=published` 且 `version=active_version` 的片段参与问答；
- 上传文档固定使用 `uploads` 版本，与 Wiki 版本并存；
- 发布失败：版本标记 `failed`，旧 `active_version` 不变；
- 回滚：切换 `active_version` 指回历史版本，不重新 embedding；
- 审计：发布、失败、回滚、成员变更、文档删除都会写 `kb_audit`。

## 7. 权限边界

- OpenWiki 本身没有 ACL；空间与角色全部由本平台 `kb_space` / `kb_space_member` 管理；
- Wiki 目录对运行后端的账号只读；
- Claims 只允许 `repo://` 证据；
- 归档发布接口需要 token + 空间 `publisher` 角色。

## 8. 本地验证

```bash
cd backend
.venv/Scripts/python.exe -m pytest tests/test_wiki_ingest.py tests/test_knowledge_archive.py -q
cd ..
backend/.venv/Scripts/python.exe scripts/validate_openwiki.py --root knowledge/data-platform/openwiki
```
