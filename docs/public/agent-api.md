# Agent 接口

应用运行后，设置中心“Agent 接入”提供本机 Base URL、Token 与 Skill 地址。先请求 `/api/v1/capabilities`，判断当前模型与文件解析能力；所有 `/api/v1` 请求携带 `Authorization: Bearer <本机Token>` 或 `X-Agent-Token`。

完整流程见仓库 `skills/aibid-project-orchestrator/SKILL.md`，运行中可访问 http://127.0.0.1:8000/agent/skill.md 和 http://127.0.0.1:8000/agent/openapi.json 。

Workspace mode 可由 Agent 自己写入要求、大纲和章节，应用负责保存、revision 冲突控制、校验、编译、导出，无需应用内模型配置。Engine mode 使用用户配置模型，资料将发送到该服务商。章节和大纲是权威源，先通过完整性校验再编译。

上传 DOCX 后，`POST /api/v1/projects/{project_id}/source-document:parse` 按文档顺序返回段落和表格文本。`GET /api/v1/projects/{project_id}/scoring-responses` 返回识别到的评分项、分值、原表行、关联章节及 revision。调用 `PUT /api/v1/projects/{project_id}/scoring-responses/{item_id}` 时提交 `document_id`、当前 `revision`、`section_id`、`status` 和可选的 `evidence`。状态值支持 `pending`、`covered`、`missing_evidence`。遇到 409 后重新读取源文件与评分项。

本地 UI 格式化导出：`POST /api/export/{project_id}/word` 返回 `data.task_id`，轮询 `GET /api/tasks/{id}`，完成后 `GET /api/tasks/{id}/download`。旧 GET `/api/projects/{id}/document/word` 仍提供同步兼容导出。设置 `GET /api/settings` 的 `ai.api_key` 始终为空，`has_api_key` 表示是否已配置；`PUT /api/settings/ai`省略/留空Key保留原值，`clear_api_key:true`明确清除。设置只允许模型、提示词和大纲模板修改，运行路径不接受网页写入。
