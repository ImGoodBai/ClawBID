---
name: aibid-project-orchestrator
description: Use aibid2 Agent API V1 to complete bid-writing workflows in either workspace mode or engine mode. Use this skill when an agent needs to create a project, read source documents, write specifications/outline/sections, compile, validate, export, and respect revision-based concurrency.
---

# aibid-project-orchestrator

通过 `aibid2` 的 `/api/v1` 完成 Agent V1 工作流。

## 接入前提

1. 使用用户提供的 `Base URL`、`Agent Token`、`SKILL.md URL`。
2. 如需字段级契约、请求体和响应体结构，优先读取用户提供的 `OpenAPI JSON URL`。
3. 所有 `/api/v1` 请求都带：
   `Authorization: Bearer <Agent Token>`
   也可使用 `X-Agent-Token: <Agent Token>`。
4. 开始前先请求 `GET /api/v1/capabilities`，判断是否可用内置 AI、是否支持源文档解析、支持哪些格式。

## 核心规则

1. `outline + sections` 是权威源，不要绕过章节体系直接写整本最终文档。
2. `section_id` 是稳定标识；`section_code` 只用于显示和编译顺序。
3. 更新大纲前先 `GET /outline` 读取当前 `revision`；若语义延续，保留原 `section_id`。
4. 更新章节前先读当前 `revision`；`revision` 冲突时先重读再重试。
5. `sections:bulk-upsert` 是单事务全成或全回滚。
6. `document:generate` 表示 Engine mode 下“按章节生成并自动 compile”。
7. 如果 `capabilities.ai_enabled == false` 或 `capabilities.engine.enabled == false`，不要调用 `extract-specs`、`outline:generate`、`sections/{section_id}:generate`、`document:generate`。

## 推荐流程

### Workspace mode

适用于 Agent 使用自己的 AI，`aibid2` 只负责解析、存储、校验、导出。

1. `POST /api/v1/projects`
2. 可选：`POST /api/v1/projects/{project_id}/source-document`
3. 如需理解原始文档：
   `GET /api/v1/projects/{project_id}/source-document`
   `GET /api/v1/projects/{project_id}/source-document/download`
   `GET /api/v1/projects/{project_id}/source-document/text`
   或 `POST /api/v1/projects/{project_id}/source-document:parse`
4. `PUT /api/v1/projects/{project_id}/specifications`
5. 首次写大纲可直接 `PUT /api/v1/projects/{project_id}/outline`；增量修改前先 `GET /outline` 并回写当前 `revision`
6. `GET /api/v1/projects/{project_id}/sections`
7. 写章节：
   `PUT /api/v1/projects/{project_id}/sections/{section_id}`
   或 `POST /api/v1/projects/{project_id}/sections:bulk-upsert`
8. `POST /api/v1/projects/{project_id}/validate`
9. 仅当 `validate.valid == true` 时执行 `POST /api/v1/projects/{project_id}/document:compile`
10. `POST /api/v1/projects/{project_id}/exports`
    `format` 目前只接受 `markdown` 或 `word`
11. `GET /api/v1/exports/{export_id}`，需要文件时再调 `GET /api/v1/exports/{export_id}/download`
12. 需要审计或恢复上下文时，读取：
    `GET /api/v1/projects/{project_id}/status-summary`
    `GET /api/v1/projects/{project_id}/events`

### Engine mode

适用于 Agent 复用本系统内置 AI。

1. `POST /api/v1/projects`
2. 可选：`POST /api/v1/projects/{project_id}/source-document`
3. `POST /api/v1/projects/{project_id}/extract-specs`
4. `POST /api/v1/projects/{project_id}/outline:generate`
5. 按需调用：
   `POST /api/v1/projects/{project_id}/sections/{section_id}:generate`
   或 `POST /api/v1/projects/{project_id}/document:generate`
6. `document:generate` 返回 `task_id` 后，轮询 `GET /api/v1/tasks/{task_id}` 直到任务完成
7. 完成后执行 `POST /api/v1/projects/{project_id}/validate`
8. `POST /api/v1/projects/{project_id}/exports`

## 错误处理

1. `401` 或 `403`：`Agent Token` 缺失或无效，停止并要求新的接入包。
2. `409 Conflict`：`revision` 冲突，重新读取大纲或章节后再决定是否重试。
3. `422` 且 `detail.code == parse_not_supported`：当前环境不支持该文件类型解析，改为下载原文自行处理。
4. `503` 且 `error_code == engine_not_configured`：当前环境仅支持 Workspace mode，切换到手工写回规格、大纲和章节。

## 停止条件

1. `validate.valid == false`
2. `status-summary.can_compile == false`
3. `status-summary.can_export == false`
4. 导出状态不是 `completed`
5. 连续遇到同一资源的 `409 Conflict` 且重读后仍无法消解
