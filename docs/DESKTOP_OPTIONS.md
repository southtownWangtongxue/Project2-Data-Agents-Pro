# DataAgent Pro 桌面端可行性与路线选择

> **状态**：方案评估（未实施）
> **日期**：2026-11-26
> **结论先行**：**可以做，而且不需要重写现有业务前端。** 推荐用 Electron 做桌面壳，复用 `frontend-react` 的深色工作台，后端仍由 FastAPI 提供；先做“远程后端 / 本机后端 sidecar”两种连接模式，不建议为了桌面化重写 Tauri/Qt 版本或重写 Agent 后端。
>
> 本文只做路线评估与取舍，不是最终设计文档。选定路线后，再写实施设计与计划。

---

## 1. 为什么“能做”

| 条件 | 现状 | 对桌面化的含义 |
|---|---|---|
| 前后端分离 | React SPA ↔ FastAPI `/api/v1`，HTTP + SSE | Electron 只要承载 SPA，并让 `/api` 可达即可 |
| 协议稳定 | SSE 20 类事件、REST 路由、JWT 鉴权都已成文 | 不需要为桌面端另造一套协议 |
| 前端是标准 Web | Vite 构建、`BrowserRouter`、相对 `/api/v1`、`localStorage` token | 需要处理路由/base/token 三处，但都是小改动 |
| 后端是 Python | FastAPI + uvicorn，依赖 MySQL/Redis/Milvus | 可作为本机 sidecar 启动；重依赖是桌面化的主要成本 |
| 已有事件溯源 | `session_events` + 投影 + fork | 桌面端的“历史恢复/会话分支/离线回放”天然有底座 |
| 已有单进程 HITL | `core/hitl.py` waiter 是进程内字典 | 桌面端单实例单进程反而比多副本部署更安全 |

**不能直接做的事**：把 `frontend-react/dist` 双击 `index.html` 打开。`BrowserRouter` 的 history 路由、相对 `/api/v1`、`localStorage` token、CORS 都会失效。必须有一个桌面宿主（Electron）或同源本地服务。

---

## 2. 本机 SCNet 客户端是怎么做的（已实际核对安装包）

安装位置：`D:\program\scnet\scnet-client`。以下是**对已安装产物的只读观察**，不是源码结论。

| 观察项 | 实际内容 | 说明 |
|---|---|---|
| 应用形态 | `计算服务.exe` + `resources/app.asar` + `app.asar.unpacked` | 典型 Electron 打包 |
| 版本 | `scnet-client` 4.2.2-beta.1 | `package.json` |
| 主进程 | `dist-electron/main/index.js`（约 2.09 MB） | 窗口、协议、登录、Agent Runtime、更新等都在主进程侧 |
| 预加载 | `dist-electron/preload/index.js`（约 3.9 KB） | 通过 `contextBridge` 暴露 `window.host` |
| Host API | `sacp:host:context` / `sacp:host:invoke` / `sacp:host:event` | 窄口 IPC；带 `schemaVersion`、错误码、`ok/value` 信封 |
| 渲染层 | `dist/` + `dist/compat/` | `compat` 是“兼容渲染层”，`compat-manifest.json` 声明 `kind=scnet-compat-renderer`、`compatVersion=3.2.2`、`hostApiVersion=1.0.0`、274 个文件、约 20 MB（未压缩） |
| Host 契约 | `requiredOperations` 约 40 项、`requiredEvents` 8 项 | 登录、窗口控制、更新、文件、诊断、传输、导航、存储等；渲染层只依赖契约，不直接碰 Node |
| 本地运行时 | `resources/bin/uv.exe`、`resources/cli/index.js`、`agent-skills/`、`agent-plugins/` | 桌面端自带 Python/uv 与 Agent 能力，不要求用户先装环境 |
| 原生模块 | `node-pty`、`@trycua/cua-driver`、`@napi-rs/canvas`、`@ubjs`、`jszip` | 终端、桌面自动化、画布、Office/压缩处理 |
| 更新/托盘 | `app-update.yml`（generic OSS）、`tray*.png` | 自动更新 + 托盘常驻 |
| 依赖取向 | `electron-store`、`electron-updater`、`node-pty`、`ssh2`、`ws`、`docx`、`exceljs`、`unpdf`、`mammoth`、`msedge-tts` | 桌面端不是“套壳网页”，而是把本地能力做进主进程 |

**从 SCNet 客户端可以学到的三点**

1. **不是重写，而是“兼容渲染层 + Host 契约”**：旧 Web UI 以 `compat` 形式装进桌面端，渲染层通过版本化 Host API 使用原生能力。
2. **主进程持有高权限**：登录、文件、窗口、更新、终端、Agent Runtime 都在主进程；渲染层只拿窄口能力。
3. **安装包自带运行时**：`uv.exe` + CLI + skills/plugins，用户不需要先配 Python 环境。这一点对 DataAgent Pro 的 Python 后端尤其有参考价值。

---

## 3. DeepSeek Harness Desktop 的做法（外部资料，未在本机验证）

仓库内的 `docs/archive/reference/deepseek-harness-integration-analysis.md` 已经分析过 DSH 的 **Agent Runtime / 事件溯源 / 能力接缝**；这里补的是“桌面端”层。

| 资料 | 关键信息 |
|---|---|
| 腾讯新闻《DeepSeek Harness Desktop 源码解析》（2026-09-25） | 官方 Desktop 复用现有 Web UI 与 Agent Runtime；核心抽象是 `dsh-app://app/` 自定义协议，本质是 **Application Gateway / 反向代理**：Web Frontend 不直接持有高权限 Runtime 的认证与 Native Capability |
| 36氪（2026-09-25） | 官方 `apps/desktop` 用 Electron，目标不是重写 Harness，而是复用 Web UI 与 Agent/会话/工具/插件逻辑 |
| CSDN《DSH Desktop 开箱即用》 | 社区版 `mkt-agents/dsh-desktop`：Electron 43.4.0 + electron-builder 26.15.3，纯 JS，内嵌 `@deepseek-ai/dsh`，NSIS |
| CSDN《如何围绕上游演进》 | 安全策略：main 进程承担原生权限与 Host；renderer 保持 `contextIsolation`、Chromium sandbox、`webSecurity`，关闭 Node integration，不建立面向页面的宽泛 preload bridge；导航锁定 loopback origin，外部链接交给 OS，新窗口拒绝 |

> 以上为公开报道/社区分析，**不是官方文档逐条核实**；只作为设计参考，不作为兼容性承诺。

**从 DSH Desktop 可以学到的三点**

1. **协议网关**：`dsh-app://app/` 把“静态资源 + API + 认证 + 原生能力”收在一个受控入口，渲染层仍按标准 Web 应用方式运行。
2. **渲染层不碰 Node**：`contextIsolation + sandbox + nodeIntegration=false`，页面不直接拿 `require`/`fs`/`child_process`。
3. **共享 UI，而不是复制 UI**：Web 与 Desktop 共用同一套前端，桌面层只加 Host 能力与窗口壳。

---

## 4. 三条可落地路线

### 路线 A：薄壳 + 远程后端（最快）

```text
Electron 壳
  └─ BrowserWindow → 现有 React dist
       └─ /api/v1 → 公司服务器上的 FastAPI（HTTPS/SSE）
```

- **改动**：Electron 主进程 + 打包；前端只改 API base/token/router；后端不动。
- **优点**：1 周级；不碰 MySQL/Redis/Milvus；天然多用户、集中升级、数据不出服务器。
- **缺点**：必须联网；离线不可用；本地文件/托盘等桌面能力有限。
- **适合**：内网/企业统一部署，桌面端只是“更稳的浏览器窗口 + 系统集成”。

**粗估**：5–10 个工作日（不含签名/发布流程）。

### 路线 B：桌面壳 + 本机 FastAPI sidecar（推荐）

```text
Electron 主进程
  ├─ 启动/守护 uvicorn（127.0.0.1，随机端口）
  ├─ 等待 /health → 加载窗口
  ├─ 退出时优雅停止后端
  └─ 原生能力：托盘/通知/文件保存/更新/日志
       │
       ▼
  本机 FastAPI（现有 backend，不改业务逻辑）
       ├─ MySQL / Redis / Milvus（远程或本机 Docker）
       └─ LLM provider（配置中心）
```

- **改动**：Electron 主进程 + sidecar 管理 + 首次配置向导 + 打包 Python 运行时；前端改动同 A。
- **优点**：真正的“桌面程序”；可离线（在依赖可用的前提下）；数据/密钥可留在本机；与 SCNet 客户端的 `uv.exe + 本地 Agent` 思路一致。
- **缺点**：MySQL/Redis/Milvus 是重依赖；要么要求 Docker，要么连接公司服务；Python 打包（PyInstaller/嵌入式解释器）需要专门验证。
- **适合**：希望“装完就能用”、数据在本机/内网、需要本地文件与系统集成。

**粗估**：3–5 周做出可用 v1（不含 Milvus/MySQL 的一键内置）；若要求“零依赖一键全栈”，再加 3–6 周。

### 路线 C：本地优先重写（不推荐）

- Tauri/Qt/Flutter 重写 UI + Rust/Go 重写后端 + SQLite/DuckDB 替换 MySQL/Milvus。
- **优点**：安装包小、内存低、完全离线。
- **缺点**：等于重做 19k 行 Python 后端与 12k 行前端；LangGraph/deepagents、SQL 方言、知识库 ACL、SSE 协议都要重来；风险与周期远超收益。
- **结论**：除非产品决定“抛弃现有技术栈”，否则不做。

### 路线对比

| 维度 | A 远程薄壳 | B 本地 sidecar | C 重写 |
|---|---|---|---|
| 交付速度 | 最快 | 中 | 最慢 |
| 离线 | 否 | 取决于依赖 | 是 |
| 安装包 | 最小（~100 MB） | 大（Python + 依赖，数百 MB～GB） | 中 |
| 后端改动 | 无 | 少量（启动/健康检查/静态资源） | 全部重写 |
| 多用户/集中升级 | 好 | 各自升级 | 各自升级 |
| 数据留在本机 | 否 | 可 | 可 |
| 推荐度 | 适合内网 | **推荐作为主路线** | 不建议 |

---

## 5. 推荐路线：B，但分两段走

### B1：先做“同源本地服务”的桌面壳（低风险）

不让 Electron 直接 `loadFile(dist/index.html)`，而是让 FastAPI 在桌面模式下顺便托管前端静态文件：

```text
Electron main
  └─ spawn: python -m uvicorn app.main:app --host 127.0.0.1 --port <随机>
       └─ FastAPI 挂载 frontend-react/dist（仅 DESKTOP_MODE=1）
            ├─ GET /            → index.html
            ├─ GET /assets/*    → 静态资源
            ├─ GET /chat        → SPA fallback index.html
            └─ /api/v1/*        → 现有 API + SSE
  └─ BrowserWindow.loadURL('http://127.0.0.1:<port>/')
```

**好处**：

- 同源：`/api/v1`、`BrowserRouter`、`localStorage`、SSE 全部按现有方式工作；
- 不需要改 CORS；不需要自定义协议；不需要在前端到处注 API base；
- 桌面壳只负责窗口、托盘、更新、文件、通知、sidecar 生命周期；
- Web 部署仍走 nginx，互不影响。

**代价**：本机多一个 loopback HTTP 服务；需要把后端绑定 `127.0.0.1` 并加桌面模式开关。安全上可接受，后续可升级到 B2。

### B2：需要更强隔离时，再上自定义协议网关

如果安全要求是“渲染层完全不直接访问 HTTP / 不暴露 loopback 端口”，再参考 SCNet/DSH：

```text
renderer（dataagent://app/）
  └─ fetch('/api/v1/...') → main 进程 protocol.handle 代理 → 127.0.0.1 sidecar
       └─ Host Bridge：window.dataagent（窄口 invoke/on）
```

- 需要处理 SSE 流式代理、CORS/Origin、静态资源 SPA fallback、Host API 版本化。
- 工作量比 B1 多 2–3 周；除非有明确安全合规要求，否则不建议第一版就做。

**建议**：**B1 先落地，B2 作为安全增强预留。** 如果最终只需要“内网统一后端”，路线 A 就够，直接把 B1 的 sidecar 换成远程 URL 即可。

---

## 6. 目标架构（B1，待确认）

```text
┌──────────────────────────────────────────────────────────────┐
│ Electron Main                                                 │
│  ├─ SingleInstanceLock / WindowManager / Tray                 │
│  ├─ BackendSupervisor：spawn → /health → 退出时 kill 进程树     │
│  ├─ NativeBridge：保存导出、打开文件、通知、最近会话            │
│  ├─ Updater：electron-updater（generic/S3/OSS）                │
│  ├─ Logs：userData/logs/{main,backend}.log                     │
│  └─ preload（最小面）：window.dataagent { version, invoke, on } │
└───────────────┬──────────────────────────────────────────────┘
                │ loadURL 127.0.0.1:<port>
                ▼
┌──────────────────────────────────────────────────────────────┐
│ FastAPI（现有 backend，DESKTOP_MODE=1）                        │
│  ├─ 静态托管 frontend-react/dist + SPA fallback                │
│  ├─ /api/v1/*（现有路由，不改业务）                             │
│  ├─ /health（sidecar 就绪探测）                                 │
│  └─ CORS 仅在非桌面模式需要                                     │
└───────────────┬──────────────────────────────────────────────┘
                │
                ▼
   MySQL / Redis / Milvus（远程或本机 Docker）
   LLM provider（配置中心 / 本机安全存储）
```

**进程生命周期**

1. 主进程创建窗口前先选端口（`0` 让 OS 分配，避免 8000/8001 冲突）。
2. `spawn` Python（开发：`.venv/Scripts/python.exe -m uvicorn`；生产：内置运行时）。
3. 轮询 `/health`（最多 30–60s；LLM 预热可异步，不阻塞窗口）。
4. 就绪后 `loadURL`；失败显示可诊断的错误页（日志路径/重试/退出）。
5. 退出时先 `POST /chat/cancel`? 不需要；直接优雅 terminate，等待子进程退出，超时 kill 进程树。
6. 单实例锁：第二次启动聚焦已有窗口，不重复起后端。

---

## 7. 代码改造点（按文件）

| 文件 | 改什么 | 为什么 |
|---|---|---|
| `frontend-react/src/api/client.ts` | API base 可配置；token 读写改为适配器（localStorage → 可选 Host 安全存储）；401 不直接 `window.location.href` | 桌面壳下 origin/路由可能变化；安全存储是后续增强 |
| `frontend-react/src/sdk/DataAgentProvider.ts` | 同样使用 API base；401 交给上层导航 | SSE 入口目前硬编码 `/api/v1/chat/completions` |
| `frontend-react/src/main.tsx` | 若走 `file://` 或自定义协议，`BrowserRouter` → `HashRouter`；B1 同源方案可不动 | B1 同源时保持 `BrowserRouter` 即可 |
| `frontend-react/vite.config.ts` | 增加 `base: './'`（仅自定义协议/相对资源需要）；保留 `/api` dev 代理 | B1 同源时可不改；B2 需要 |
| `backend/app/main.py` | `DESKTOP_MODE=1` 时挂载 `StaticFiles` + SPA fallback；CORS 增加桌面 origin（仅 B2 需要）；绑定 `127.0.0.1` | 让桌面壳同源加载，避免 CORS/路由问题 |
| `backend/app/core/config.py` | 新增 `DESKTOP_MODE`、`DESKTOP_STATIC_DIR` 等开关 | 不影响 Web 部署 |
| 新增 `desktop/` | Electron main / preload / builder 配置 / 图标 / 安装脚本 | 与前后端仓库同仓管理，但不混入 `src` |
| `backend/app/api/v1/chat.py` | 不需要改业务；桌面端仍用同一 SSE | 保持协议稳定 |
| `backend/app/core/hitl.py` | 不需要改；桌面端单实例即可 | 多 worker 才需要 Redis pub/sub |

**不建议改的**：Agent 主循环、SSE 事件名、SQL 闸门、知识库 ACL、数据库模型。桌面化是“承载方式”的变化，不是业务重构。

---

## 8. 桌面 UI：保留现有工作台，做“桌面化”而不是“重设计”

现有前端已经是深色、单窗口、对话工作台，和桌面端很接近。建议**保留视觉语言**（`#0a0a0b / #101012 / #141416 / #1c1c1f`、弱描边、MiSans + JetBrains Mono），只加桌面壳层：

```text
┌──────────────────────────────────────────────────────────────┐
│  ● DataAgent Pro            [会话标题]        ─  □  ×       │ 36px 自定义标题栏（可拖拽）
├───────────────┬──────────────────────────────────────────────┤
│ 会话           │  消息区（现有 MessageList）                   │
│  ＋ 新对话     │   ┌──────────────────────────────────────┐   │
│  今天          │   │ 用户消息                              │   │
│  昨天          │   │ 助手：思考 / 工具 / SQL / 结果 / 图表  │   │
│  更早          │   └──────────────────────────────────────┘   │
│               │                                              │
│  [设置] [头像] │  ┌──────────────────────────────────────┐   │
│               │   │ SenderInput（模式/模型/思考/附件/@）  │   │
│               │   └──────────────────────────────────────┘   │
│               │  读数条：会话统计 · Token · 上下文            │
└───────────────┴──────────────────────────────────────────────┘
```

**桌面专属交互（建议 v1 就做）**

- 自定义标题栏 + 窗口控制；macOS 用 `titleBarStyle: hiddenInset`，Windows 用 `titleBarOverlay`。
- 托盘：显示主窗口 / 新建对话 / 最近会话 / 退出；长任务完成发系统通知。
- 快捷键：`Ctrl+N` 新对话、`Ctrl+K` 会话搜索/命令面板、`Ctrl+Enter` 发送、`Ctrl+,` 设置。
- 文件：从资源管理器拖入附件；导出 CSV/Excel 走原生“另存为”；“打开日志目录”。
- 最近会话/窗口状态持久化；单实例。
- 设置：复用现有 `/admin` 页面，或做成独立 `BrowserWindow`；不要重做一套配置 UI。

**如果要重新设计**，参考的是“桌面工作台”而不是“网页后台”：

- SCNet 客户端：信息密度高、左侧导航 + 主工作区、托盘常驻、顶部自定义标题栏、Host 能力入口（文件/终端/更新）。
- DSH Desktop：共享 Web UI，桌面层只加窗口壳与 Host 网关；不做第二套设计系统。
- 不建议：把现有 Ant Design X 对话组件全部换掉；成本高、收益低，且会丢失已经调好的流式/思考/审批交互。

---

## 9. 安全清单（Electron 基线）

| 项 | 建议 |
|---|---|
| `nodeIntegration` | `false` |
| `contextIsolation` | `true` |
| `sandbox` | `true`（preload 只用最小 API） |
| `webSecurity` | `true` |
| 导航 | `will-navigate` 只允许应用自身 origin；`setWindowOpenHandler` 默认 deny |
| 外链 | `shell.openExternal`，只允许 http/https/mailto |
| preload | 只暴露 `window.dataagent` 的窄口方法；不暴露 `fs`/`child_process`/`ipcRenderer` 全量 |
| 后端 | 绑定 `127.0.0.1`；随机端口；可选每次启动生成临时 token |
| Token | v1 可沿用 localStorage；v2 用 `safeStorage` 加密后由 preload 提供 |
| CSP | `default-src 'self'`；`connect-src 'self'`；按需放行字体/图片；禁止远程脚本 |
| 更新 | 只从 HTTPS 更新源；校验签名；保留回滚版本 |
| 日志 | 不记录 API key/JWT；日志目录可一键打开 |
| 单实例 | `app.requestSingleInstanceLock()`；避免双后端/双 HITL waiter |

---

## 10. 主要风险与未知

1. **重依赖**：MySQL + Redis + Milvus 是桌面“一键安装”的最大障碍。Milvus 尤其重（etcd/MinIO 等）。如果用户不能接受 Docker，路线 B 的“全本地”成本会显著上升。
2. **Python 打包**：PyInstaller 对 langchain/deepagents 的动态导入、`truststore`、native 依赖不一定一次成功。更稳的是“内置 Python + venv/uv”，但包体大。需要先做 spike 验证。
3. **后端启动时间**：`main.py` lifespan 会建表、起 watcher、初始化 checkpointer、异步预热 LLM/DB；首屏需要 splash/健康检查，不能白屏。
4. **代码签名/公证**：Windows SmartScreen、macOS notarization 都需要证书与流水线；内部试用可先跳过，公开发布不能省。
5. **自动更新与协议兼容**：桌面壳版本、后端版本、SSE 协议、Host API 要版本化；参考 SCNet 的 `hostApiVersion` / `compatVersion`。
6. **HITL 单进程**：桌面端必须单实例；不要在同一台机器起多个后端副本。
7. **端口/防火墙**：用随机端口 + `127.0.0.1`，避免公司电脑 8000 被占；不要监听 `0.0.0.0`。
8. **Windows 构建坑**：`vite build`/`vitest` 需要把 `TEMP/TMP` 指到仓库内目录；Electron 打包同样要注意路径/长路径/杀软。
9. **前端路由/Token**：`BrowserRouter`、相对 `/api/v1`、`localStorage` 是桌面化三处必改点；B1 同源方案能把影响降到最低。
10. **桌面端不该做的事**：不要在 renderer 里 `require('fs')`；不要把 provider key 写进前端；不要把后端做成多 worker。

---

## 11. 需要你定的三件事

这三点会直接改变实现方案与工作量，先定方向，我再写详细设计/实施计划（本轮不改代码）：

1. **交付形态**：桌面端主要连**公司服务器上的后端**（路线 A），还是要在**每位用户本机跑后端**（路线 B）？
   - 如果是内网统一部署，A 最省事；如果要“数据不出本机/离线”，选 B。
2. **本地依赖**：用户能否接受安装 **Docker Desktop**（用来跑 MySQL/Redis/Milvus）？
   - 能接受 → B 的一键化容易很多；不能接受 → 要么连远程服务，要么把“全本地”作为二期。
3. **UI 范围**：保留现有深色工作台，只加**桌面壳层**（标题栏/托盘/快捷键/原生文件），还是要做一次**视觉重设计**？
   - 建议先保留；重设计只做壳层，不动对话组件与设计令牌。

**我的建议组合**：**B1（Electron + 本机 FastAPI sidecar + 同源静态托管）+ 保留现有 UI + Windows 优先 + 远程/本地双模式**。这样第一版 3–5 周可交付，后续再决定是否上 B2 自定义协议网关与全本地服务打包。

---

## 12. 参考

- 本仓库：`docs/guide/architecture.md`、`docs/guide/runtime.md`、`docs/HANDOVER.md`、`docs/develop/frontend-dev.md`、`docs/archive/reference/deepseek-harness-integration-analysis.md`
- SCNet 客户端：本机 `D:\program\scnet\scnet-client` 的 `resources/app.asar`、`compat-manifest.json`、`dist-electron/preload/index.js`、`app-update.yml`（只读观察）
- DeepSeek Harness Desktop：
  - 腾讯新闻（2026-09-25）：https://news.qq.com/rain/a/20260925A05UD500
  - 36氪（2026-09-25）：https://www.36kr.com/p/3998199345500040
  - CSDN 社区版：https://blog.csdn.net/qq853632587/article/details/163957734
  - CSDN 安全架构分析：https://blog.csdn.net/m0_63007797/article/details/163815850
