# Agent 工作方式与接入指南

ClawBID 提供完整 GUI 和版本化 `/api/v1`。外部 Agent 操作的项目、大纲与章节可在 GUI 中查看和编辑。它不是独立聊天记录库；`outline + sections` 是权威内容源。

## 先选择 AI 在哪里运行

| | Workspace | Engine |
|---|---|---|
| 谁负责推理与写作 | 外部Agent自己的模型/工具 | ClawBID配置的模型 |
| 应用内模型Key | 不要求 | 需要配置 |
| 应用负责 | 原文解析/下载、结构存储、校验、编译、导出 | 同左，并提供要求/大纲/章节/全文生成 |
| 适合 | 已有Agent、自建检索或内部工具链 | 希望复用ClawBID写作流程 |

知识库、联网与内部系统若使用，由外部 Agent 自行接入；ClawBID 不内置这些能力。没有特定 Claude/Codex/OpenClaw 客户端已验承诺。

## 第一次连接

1. 本机启动应用，在“设置→Agent接入”获取 Base URL、Token、Skill URL 和 OpenAPI URL。不要把 Token 放入公开截图、Issue或仓库。
2. 阅读运行时 `http://127.0.0.1:8000/agent/skill.md` 与 `/agent/openapi.json`；仓库亦提供[完整Skill](../../skills/aibid-project-orchestrator/SKILL.md)。
3. 先请求能力发现：

```bash
curl "$CLAWBID_API_BASE_URL/capabilities" \
  -H "Authorization: Bearer $CLAWBID_AGENT_TOKEN"
```

`CLAWBID_API_BASE_URL` 使用接入包的 `base_url`（例如 `http://127.0.0.1:8000/api/v1`，已包含 `/api/v1`）；Token使用接入包的本机值。也支持 `X-Agent-Token`。不要把示例变量当作内置凭据。后续字段以运行时 OpenAPI 为准。

## Workspace 流程

```text
POST /projects
  → 上传 source-document / 读取或解析原文
  → PUT specifications
  → PUT outline（新增首次可不带revision；更新先GET）
  → GET sections
  → PUT sections/{section_id} 或 POST sections:bulk-upsert
  → POST validate
  → valid=true 才 POST document:compile
  → POST exports（format: word 或 markdown）
  → GET exports/{id} → completed后下载
```

上述项目路径均以 `/api/v1` 开始。源文档可下载原件、读取文本或请求解析；解析失败可由Agent下载后自行处理。Workspace 不调用 `extract-specs` 或 `*:generate`，不要求启用应用内引擎。

## Engine 流程

创建项目并上传原文→`extract-specs`→人工/Agent核对specifications→`outline:generate`→核对outline→单章 `sections/{section_id}:generate` 或全文 `document:generate`→轮询task→validate→exports。全文生成返回任务 ID，完成后自动编译；最终导出仍需检查。要求抽取、大纲和单章亦提供异步变体，准确路径见 OpenAPI。

## 人与 Agent 如何交接

- **稳定定位**：保留 `section_id`；`section_code` 只用于显示与编译顺序。不要因标题调整就丢弃章节身份。
- **先读再写**：更新大纲/章节前读当前 `revision`。收到409时重读变化后决定如何处理，不盲目覆盖。
- **批量原子性**：`sections:bulk-upsert` 全成或全回滚。不得把失败响应当作部分成功。
- **恢复上下文**：读取 `status-summary` 的缺章、空章、可编译/可导出状态；读取 `events` 了解操作记录。这不是完整版本回滚或自动灾备。
- **结构门槛**：validate检查结构完整性，不能判断数字真伪、资质有效性或废标风险。GUI保存章节内容、标题与写作说明以及同步大纲时，实际变更推进已有revision；Agent接手前仍须重读内容并协调写入，不提供自动合并。GUI内容保存会刷新已有最终稿供预览/导出，但不会在未编译项目中自动创建最终稿。

## 错误与停止条件

| 结果 | 处理 |
|---|---|
| 401/403 | 停止，核对本机接入包 |
| 409 revision冲突 | 重读资源，再协调更新 |
| 422 parse_not_supported | 查看capabilities或下载原件自行处理 |
| 503 engine_not_configured | 配置引擎或切换Workspace |
| validate=false / can_compile=false | 修复缺章、空章等再编译 |
| 导出未completed | 不宣称交付完成，读取错误/状态 |

[接口补充](agent-api.md) · [兼容状态](compatibility.md) · [快速开始](quickstart.md)。
