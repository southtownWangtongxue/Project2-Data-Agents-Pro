# AGENTS.md

> 通用智能体协作指南（适用于 Claude Code / Codex / Cursor / Copilot 等工具）。
> Claude 专属说明见 `CLAUDE.md`；交接与已知缺口见 `docs/HANDOVER.md`；
> 当前架构与运行时见 `docs/guide/architecture.md`、`docs/guide/runtime.md`。

## 1. 项目一句话

**DataAgent Pro**：自然语言 → SQL → 执行 → 表格/图表 → 分析结论的业务数据分析平台。
后端 FastAPI + LangGraph/deepagents 0.7.32（主路径 `HARNESS_MODE=on`，todos 需显式开启），
前端 React 18.3 + Ant Design X，状态落 Redis（checkpointer，TTL 1h）+ MySQL + Milvus。

## 2. 命令速查

```bash
# 后端（默认 8001：8000 常被系统占用；前端代理默认 8001）
cd backend
uv sync --group dev
uv run uvicorn app.main:app --reload --port 8001
.venv/Scripts/python.exe -m pytest tests/ -q        # Windows；72 passed
uv run pytest tests/ -q                             # 或 uv

# 前端
cd frontend-react
npm install
npm run dev                        # 5173；BACKEND_PORT=8000 可改代理目标
npx tsc -b --pretty false          # 类型检查
npm run build                      # 生产构建
npx vitest run                     # 27 passed

# 文档
cd docs && npm run docs:dev
```

**Windows 构建坑**：`vite build` / `vitest` 可能因沙箱限制无法写系统 `%TEMP%` →
先把 `$env:TEMP`/`$env:TMP` 指向仓库内目录（如 `frontend-react/.esbuild-tmp`）。

**vite 缓存坑**：`node_modules/.vite` 删不掉时用 `Rename-Item` 移走再启动，不要强行删除。

## 3. 架构地图

```
POST /api/v1/chat/completions (SSE)
└─ HARNESS_MODE=on → backend/app/harness/
   ├─ stream_harness.py   # SSE 生成器：心跳(shield) / 瞬时重试 / HITL / usage 收尾
   ├─ agent_factory.py    # Agent 单例 + spec 指纹重建
   ├─ sse_bridge.py       # deepagents 事件 → SSE（reasoning/tool/sql/result/chart）
   ├─ sql_gate.py(+middleware)  # 读写分类 → allow/ask/deny；ask → interrupt 等审批
   └─ tools/data_tools.py # get_table_schema / run_sql / search_knowledge / retrieve_knowledge / make_chart

legacy 13 节点编排：backend/app/graph/（已归档 tag legacy-graph-13node，勿新增功能）
```

关键文件：

| 关注点 | 文件 |
|---|---|
| 事件溯源 / 投影 | `backend/app/core/event_sourcing.py`（`derive_messages` 补 `turn_index`） |
| Token 用量 / 上下文 | `backend/app/core/usage_metrics.py`、`api/v1/chat.py::_usage_window` |
| LLM provider / 思考 / **reasoning 补丁** | `backend/app/core/llm.py` |
| provider 配置与运行时参数 | `backend/app/api/v1/config_api.py`、`backend/configs/llm_providers.json` |
| 前端 SSE 协议 / reducer / 历史映射 | `frontend-react/src/sdk/{protocol,reducer,history}.ts` |
| 会话 / 流 / 用量 / 轮次状态 | `frontend-react/src/stores/chat.ts`（`isGenerating` 才是"生成中"） |
| 深度思考 / 三弹窗 / 轮次切换 | `components/chat/{DeepThink,StatPopovers,TurnNavigator}.tsx` |
| 图标 / Markdown / React Bits | `components/bits/{Icon,Markdown}.tsx`、`components/bits/reactbits/` |

## 4. 知识库约定

- 空间类型 `personal/team/org`；角色 `viewer/editor/publisher/owner`；
- 检索必须走 `KnowledgePrincipal`，不得查全局 `knowledge_base`；
- Wiki 由 GitOps 生成到 `knowledge/<space_slug>/openwiki`，发布/回滚见
  `docs/knowledge/openwiki.md`；
- 旧 `kb_<user>` 通过 `backend/scripts/migrate_kb_v2.py` 迁移。
- CI：`knowledge-openwiki-generate.yml`（生成+PR）、`knowledge-wiki-publish.yml`（校验+发布）；
- 发布只用 `X-Publish-Token`（`KNOWLEDGE_PUBLISH_TOKEN`），禁止管理员 JWT；
- CI 走 `POST /knowledge/spaces/by-slug/{slug}/publish-wiki/archive`（multipart zip）。

## 5. 协议与契约（改前必读）

**SSE 事件 20 类，只增不改**：`thread_id` `status` `token` `reasoning` `thinking` `tool_call`
`tool_result` `sql` `result` `chart` `plan` `clarification` `error` `title` `done`
`approval_required` `quality_feedback` `node_started` `usage` `context_compressed`

> `context_compressed`：70% 裁剪旧工具结果；85% 由同名替换的
> `EventedSummarizationMiddleware` 摘要并上报 `status=started|completed|failed`。
> `/compact` 手动压缩保留最近 6 条，压缩后 `jump_to=end`，不调用主模型。

**`usage`（扁平）**：`input_tokens/output_tokens/cached_tokens/uncached_input_tokens/total_tokens/
cache_hit_ratio/estimated/turns/steps` + `context{system_prompt,tool_defs,messages,window,used_pct}`。
窗口优先级：`provider.context_window` > `settings.CONTEXT_WINDOW` > 192000。

**字段口径（踩过坑，别改回去）**：

- `run_sql` 资源护栏：查询 ≤ 200,000 字符、60s 超时、最多 200 行、输出 ≤ 1MB；
  超限返回 `success=false`（超时/长度）或 `truncated=true`（行/字节）。
- `sql` 事件可能是 `ev.sql` 或 `ev.content` → 前端取 `ev.sql || ev.content`。
- 落库 `_es_flush` 取 `payload.content or payload.sql`；`_project` 对旧数据从 `payload.sql` 兜底。
- `reasoning` 是流式增量：**落库前必须合并连续片段**（否则历史碎成每 2 字一张卡），前端
  `mapProjectedMessages` 也会合并相邻片段。
- 投影消息的 `turn_index` 来自 `session_events.node_index`；前端据此做「第 N/M 轮」切换，
  旧数据无该字段时自动平铺。

## 6. 硬约束（违反会出事）

1. **读数据随意，改数据必批**：写类 SQL 必须经 `sql_gate` 人工审批；正则 + LLM 双重分类；敏感字段脱敏。
2. **HITL 要求同进程**：`core/hitl.py` 的 waiter 是进程内字典；多 worker/多副本前必须改 Redis
   pub/sub 或粘性会话。
3. **不要重启用户的服务**：后端/前端进程由用户掌控；代码改动靠 `--reload`，配置改
   `backend/configs/*.json`（watchdog 热更新）。
4. **`core/llm.py` 的 reasoning 补丁是模块加载期执行的**——改动后必须整进程重启才生效。
5. **`enable_thinking` / `reasoning_effort` 必须走 `extra_body`**：放 `model_kwargs` 会让
   openai SDK 抛 `unexpected keyword argument`（thinking=false 时必现）。
6. **前端生成中判断用 `store.isGenerating`**，不要用 `isLoading`（它同时用于历史加载，
   会把历史会话误显示成"深度思考中"）。
7. 新方言走 `app/db/dialects/`，不改核心 Agent 逻辑。

## 7. 前端视觉约定（2026-10 定版）

- **单深色主题**，无亮色切换。层级靠背景明度：`#0a0a0b / #101012 / #141416 / #1c1c1f`；
  边框用 `rgba(255,255,255,0.07)`；**不要新增分隔线**（侧栏底、读数条、弹窗标题行都已去掉）。
- 图标只走 `<Icon name="..." size={14|16} />`（语义名 → `@ant-design/icons`）；
  不要再引入图标库或自建字体图标（本项目曾因漏搬 webfont 的 3229 条字形映射导致全站空白）。
- 字体：`--font-sans`（MiSans VF）、`--font-mono`（JetBrains Mono，**必须带 MiSans 中文兜底**）；
  最小字号 12px，弹窗键值行 14px。
- 交互语言：hover 用背景 `rgba(255,255,255,0.05~0.08)`，不用描边；模型菜单参数面板为**悬浮展开**。

## 8. 验证（门禁）

1. `npx tsc -b --pretty false` + `npm run build`
2. `npx vitest run`（27）+ `pytest tests/ -q`（72）
3. **MCP 端到端**（chrome-devtools 真实页面 + 真实 HTTP/SSE/DB）——**单测全绿不代表可用**，
   本仓库反复出现「单测通过但真实链路炸」（温度硬编码、事件字段名不匹配、checkpointer 缺失、
   reasoning 被适配层丢弃、`enable_thinking` 参数位置错误）。
4. 改动涉及真实流式时，至少验证：`thread_id → reasoning? → tool_call → sql → result →
   token → usage → done` 事件序列完整。

## 8.5 配置中心与权限（2026-10-22）

- **角色**：`user_type == "00"` = 管理员。安装/导入/删除/全局启停/社区源管理 → `require_admin`；
  普通用户只能改**自己的**启用集（`user_capability_prefs` 表，`GET/PUT /config/preferences`）。
- **生效链路**：全局启用 ∩ 个人启用 ∩ 本轮显式选择（`skills` / `agents`）。
- **技能三源**：`configs/skills.json` + `app/skills/skills/*/SKILL.md` + `app/skills/catalog/*`（+ 插件内 skills）。
  列表接口会合并去重，磁盘目录里新增的 SKILL.md 无需登记即可出现。
- **插件**：`app/plugins/<id>/`（`plugin.json` + `skills/agents/commands/hooks`）；hooks 默认关闭，
  开启后 5s 超时执行，失败不阻断对话。
- **默认上下文 1M**：只改默认与兜底，显式配置的小窗口（如 128K）保持不变。

## 9. 当前环境注意

- **TLS 信任源**：`app/main.py` 最早期执行 `truststore.inject_into_ssl()`（系统证书库）。
  上游 dashscope 的证书链（GlobalSign GCC R46 OV TLS CA 2025）**certifi 验证不了**，
  症状是 `Connection error.` + 前端连续重试。若新增网络客户端仍报此错，先确认注入是否生效
  （改动需重启后端）。
- **DashScope 免费额度**（2026-10-18 曾 `403 Free quota exhausted`；10-19 已可正常调用，
  额度随时可能再次耗尽）：需充值或在配置中心启用其他 provider（`nemotron` 需 OpenRouter key）。
- `reasoning_effort` 是否被 DashScope 兼容模式接受，待额度恢复后验证；不支持时保持空值。
- 人工门禁样本 `backend/configs/harness_review.md` 指标 3/4 仍待判；nemotron 附录待上游恢复。

<!-- aoci:begin -->
## AOCI Repository Cognition

AOCI maintains a stable, versioned, incrementally updatable repository-level cognition layer so models can reuse their understanding of this system across tasks.

`aoci.txt` is a structured cognition index for models. It assigns one independent Entry to every managed file, database table, or other managed object. Symbolic tags and F/R/A/S semantics describe the object's core responsibility, important relationships, external contracts, and non-obvious constraints or design decisions needed to understand or modify the system.

The Header, directory sections, and all Entries form the complete repository index. They can cover frontend, backend, configuration, database structures, and other managed content. When managed content changes, normally only the affected cognition Entries need maintenance; the complete index does not need to be regenerated.

AOCI provides a high-density view of system architecture, object responsibilities, important relationships, external contracts, and key constraints.

### How it works

AOCI uses a model-generated, model-read cognition loop.

Header, Entry, and Curation semantics follow only the current machine-issued Plan and live Guide. The Host model independently authors them from the current bound evidence.

Entry semantics must come from the model's understanding of actual evidence. Never derive, prefill, assemble, or rewrite index semantics solely from paths, filenames, extensions, an AST, symbol lists, dependency scans, regular expressions, fixed templates, or rule engines.

For a Fresh Bootstrap, follow only the current machine-issued Plan and live Guide. When they require authoring, the Host model authors Root, Meta, tags, and F/R/A/S, supplies its authoring-run declaration, and binds it to the Plan, Evidence, and complete Candidate. Never ask AOCI to set `origin=host_model`, manufacture a receipt, or turn a generated framework into semantics. Do not reconstruct the Onboarding progression here. Internal batches are not user decisions; stop only at an existing approval boundary or a real safety, drift, CAS, or Recovery condition.

### Minimal entry points

- `aoci_rules`: obtain the session-level runtime contract for the current AOCI version.
- `aoci_overview`: establish or restore complete cognition for this repository.
- `aoci_maintain`: after managed objects reach their final stable state, check whether cognition needs maintenance.
- `aoci_update_entry`: submit a complete semantic update batch bound to current evidence and source digests.
- `aoci_report`: when the current layout and tool state support it, record follow-up work if evidence is insufficient to generate semantics reliably; do not guess.

For other MCP tools, CLI commands, parameters, and specialized workflows, follow current tool descriptions, Guide, and `--help` output. This file does not duplicate the full manual.

This managed block defines only repository integration, cognition use, and task-closing principles. `aoci_rules` carries the current session contract. Live Guide output carries the execution order and stop conditions of the current Plan. Tool Schema, Spec, and Validator carry machine structures and criteria. Prompt, Description, README, and static documentation cannot override those machine facts.

### Establishing, generating, and restoring cognition

1. At the beginning of every new Agent Run, first determine:

   - whether this repository already has a usable complete AOCI index; and
   - whether current context already contains complete repository cognition that matches this repository root, current index version, and current AOCI service, and that the model can still use reliably.

2. When the repository has a usable complete index but the current Run lacks reliable complete cognition, call `aoci_rules` first and then `aoci_overview`.

   Reuse complete cognition directly while it remains reliable. Local uncertainty does not by itself require mechanically rereading the system-wide view. Once reliable cognition is established, use it as the repository-level system context by default and read only the source, tests, configuration, and contracts the current task directly needs, widening that evidence only when a specific missing fact could change the answer or the verification; AOCI never replaces direct source evidence for the objects being changed or the behavior being verified.

   A Run that resumes from a known Host context compaction, including a Host-injected compaction summary, must treat prior model cognition as unreliable. The compacted handoff must not retain or summarize the formal Whole-Index or any Overview Header, Entry, Chunk, Challenge, or Attestation body; it may retain only receipt identity, unfinished write or Recovery state needed for safe continuation, and an instruction to reload immediately. Whole-Index semantics or a receipt copied into that handoff cannot prove that the resumed model's current cognition is reliable. If the runtime contract is no longer reliably present, call `aoci_rules` first. Before continuing the business task, make an ordinary complete Whole-Index `aoci_overview` request (`check_only` absent or false) with `refresh_reasons=["context_compaction"]` and a fresh `refresh_event_id`; do not use `check_only` or a cognition probe. Follow every exact `next_cursor` through `completed=true`, confirm delivery, and submit one Attestation based only on the newly delivered body. After that fresh complete transport, a partial or failed Attestation consumes the generation and permits the existing source-bound continuation without another automatic Overview. If that request answers `delivery_mode=capacity_stop`, the Whole-Index does not fit this Host's context: do not retry or lower `chunk_tokens`; the stop consumes the generation, and the task continues source-bound without an unqualified complete-system claim.

   AOCI can report checkpoint and cognition-status facts for `context_compaction`, the machine `semantic_threshold` under the project `cognition_refresh_threshold`, or a major `phase_transition`. Use `check_only=true` when only those compact facts are needed. They advise the Agent but do not decide whether the model needs the system-wide view.

   When the Agent explicitly calls ordinary `aoci_overview` (`check_only` absent or false), AOCI must deliver the complete requested scope whenever a coherent CognitionSet can be formed. It must not suppress that body because a receipt already exists, a threshold was not reached, or no refresh reason is pending; the one exception is that capacity stop of a pending compaction refresh. Dirty or stale formal cognition is still delivered but is marked unreliable. Pending recovery or an incoherent snapshot fails closed without a mixed body.

   When an ordinary Overview reports `continuation_required=true`, submit its exact `next_cursor` automatically until `completed=true`. Do not ask the user to continue, begin the business task, or state a partial system conclusion. Request each Chunk in its own tool call; never fetch several in one script or merge their output. Stop the cognition chain on a missing, duplicate, or reordered Chunk, cursor failure, Index change, or `chunk_tokens` change. Until Attestation completes, never use Memory, source, Spec, `aoci.txt`, historical sessions, scope, search, or Entry reads to repair or supplement Whole-Index cognition. A challenge ordinal is the 1-based position in the formal Entry sequence; Header content, comments, blank lines, Section/Overview/Chunk markers, receipts, and Metadata are excluded, and Chunk Receipt ordinals use that same sequence. The Attestation must echo the Challenge's exact current `index_sha256`, `entry_sequence_sha256`, and `entry_count`; a prior Index, Entry sequence, count, or Attestation is invalid. After the complete chain, submit the existing model cognition Attestation once. One same-response JSON Schema or field-format error may be corrected once without changing semantic answers; an object, Tag, or F mismatch means failure and uncertain assimilation, with no semantic retry or information bypass. During initial cognition it also blocks Root/Meta, Migration, layout-wide, or other unbound system decisions. During a context-compaction refresh with complete transport, unchanged cognition identity, aligned governance, and no Recovery or third-party conflict, the attempt consumes that refresh generation even when Attestation is partial or failed; continue the existing task without another automatic Overview. `system_mastery_percent` self-assesses only the system framework—architecture, responsibilities, strong relationships, stable external contracts, and high-entropy safety and maintenance constraints—not complete implementation or runtime knowledge. Keep machine Index coverage separate, and normally give the user only the prescribed single success or failure sentence derived from actual coverage, Challenge, Chunk, token, and mastery results. If the Host truncates a Chunk, request the same cursor once more and check its `chunk_sha256`; the server returns the identical bytes. Only if it is truncated again, stop and ask the user to set `overview_delivery.chunk_tokens` to a smaller valid value and restart; do not change it automatically.

   Interpret the additive cognition level independently from strict proof fields. `delivery_verified` means the Index was loaded and Host delivery was confirmed while complete cognition verification is still unfinished; describe that state as loaded and delivery-verified, never as no cognition or failure to understand the system. `cognition_verified` requires a passing Attestation (at least 80 percent of Challenge ordinals fully correct with at most one object identity miss), and `cognition_governed` additionally requires governance alignment. A generic complete-read failure sentence is reserved for an actual delivery fault.

   When an Overview response contains the optional `cognition-state/v2` projection, use its dimensions independently. Its Level ends at `model_cognition_usable`; `strict_attestation_verified`, `governance_aligned`, and `current_system_cognition_reliable` are independent states and never participate in that Level. An ordinal, object identity, Tag, or core F mismatch can make strict Attestation fail while model cognition remains usable; do not report that mismatch alone as proof that the model did not understand the system. Only `current_system_cognition_reliable=true` permits an unqualified current complete-system cognition claim. When the projection is absent, keep using the legacy interpretation above.

   An ordinary read-only audit, analysis, or check, a request not to modify code, or a request not to commit or push does not automatically mean strictly zero writes and does not alter the cognition-validity decision above. Codex Memory and historical Skills may only help recover experience, user preferences, and investigation directions. They cannot replace a current cognition receipt matching the repository root, index digest, AOCI service identity, and cognition scope. Project AGENTS and current AOCI identity take precedence over historical Memory for AOCI state.

   Treat a task as strictly zero-write only when the user explicitly prohibits Ledger, metadata, `.aoci` runtime assets, and every filesystem write. If necessary cognition establishment conflicts with that boundary, report the conflict and ask the user to decide or recommend an isolated copy. Never silently substitute Memory for current repository cognition.

3. If the repository has no usable complete index, or has only a minimal skeleton, an incomplete Header, unfinished Entries, or undecided required Curation, obtain `aoci_rules` and enter the current AOCI Guide when a formal complete AOCI index is required. Let Guide choose the next phase from actual repository state and complete the required safety steps.

   `aoci_maintain` does not replace the index-establishment workflow.

   Do not reconstruct or hard-code the full-index generation state machine in this file.

4. During a long-running task, the model is responsible for preserving the current cognition receipt and using the refresh gate correctly:

   - when the Host reports context compaction or the model knows the system-wide view was lost, follow the mandatory `context_compaction` reload rule above; AOCI cannot infer the Host event;
   - when entering a genuinely major phase, declare `phase_transition`, not a function, test run, or small step;
   - at a plausible stable checkpoint, use `check_only=true` to obtain the machine semantic count when that fact is useful;
   - except for the mandatory known-compaction reload, decide whether the current task needs another explicit scoped or complete Overview; and
   - keep the Dirty or Stale reliability state reported by AOCI until maintenance and alignment complete.

### Task closing and cognition maintenance

5. A purely read-only question, analysis, version check, or task that changes no AOCI-managed object does not require a maintenance-tool call. The AOCI version in use is `cognition_receipt.mcp_service_version` in any `aoci_overview` check_only or `aoci_maintain` response; the binary path is the `command` in the project's `.mcp.json`, and the CLI need not be on PATH.

6. When AOCI-managed objects change, call `aoci_maintain` once after they reach the task's final stable state. Do not maintain files individually after each intermediate edit.

7. If maintenance returns actual semantic candidates, the Host model must independently author the complete tag and F/R/A/S updates from each candidate's bound object and necessary evidence. Submit the complete candidate set for that current machine-issued batch in one `aoci_update_entry` call while preserving each `source_sha256`, `candidate_id`, and domain batch identity. `max_entries` limits one request and atomic transaction, not the logical plan, Whole-Index, or Managed Scope. When `remaining` is nonzero, call Maintain again after the successful Apply and continue from the new preimage; never shrink Index coverage or slice a returned batch to satisfy transport limits.

   When evidence is insufficient and the current layout supports `aoci_report`, use it instead of guessing, applying a template, or generating unsupported cognition merely to eliminate follow-up work.

8. Obey structured tool states and safety boundaries:

   - `repair_required`: repair only the explicitly identified candidates, then resubmit the complete current machine-issued batch;
   - `stopped`: end that write attempt and inspect `failed_step`, error, formal-write evidence, and Recovery. In auto mode, a proven zero-write closure is followed by a fresh Plan; a complete Intent with provable postimage is resumed; a policy-selected Rollback with exact preimage is completed and replanned. Stop the user task only when proof is unavailable, third-party bytes conflict, approval or external action is required, or another real safety boundary applies;
   - never ignore conflicts, approvals, human decisions, permissions, or safety signals; and
   - after alignment, do not repeat maintenance or writes; `refresh_ready_for_overview` is a checkpoint fact, and the Agent decides whether to request an ordinary complete Overview for its next phase.

   If any managed object changes after maintenance completes, the previous result is invalid. Complete closing again from the new final stable state.

9. When the user limits only business-file scope and does not explicitly forbid repository-managed assets, AOCI-managed assets may be updated during closing to preserve cognition consistency. Distinguish them from business files in audits and commits.

   When the user explicitly forbids changes to `aoci.txt`, `.aoci`, metadata, or any additional file, obey that restriction, do not write, and report any remaining inconsistency accurately.

### Specialized workflows

Initialization, complete-index generation, Header generation, Entries generation, database-structure indexing, Curation, human review, and failure recovery must follow only the instructions, commands, and safety stops returned by the current AOCI Guide or tool at the corresponding stage.

Do not preload, guess, or reconstruct these specialized workflows. The relevant Guide, tool descriptions, model Prompt, and CLI help provide platform invocation, request format, batch limits, approval rules, index-format details, and recovery steps as needed.
<!-- aoci:end -->
