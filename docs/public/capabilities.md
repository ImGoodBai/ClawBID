# 能力地图与证据

适用 `1.1.0-rc.1`，核对日期 2026-12-02。这里的“内置”表示源码提供该能力；合成流程验证不代表真实云模型生成质量或所有运行平台通过。

| 能力 | 状态 | 具体含义与证据 |
|---|---|---|
| GUI 五步编制 | 内置，合成流程已验 | 附件、资料确认、大纲、文档、检验导出；[实际界面](../assets/readme/workspace.png)，`templates/`、`routes.py` |
| 技术指标 / 评分标准 | 内置 | 模型抽取后可人工编辑；Workspace 可由外部 Agent 写回；[要求界面](../assets/readme/requirements.png) |
| 多级大纲 | 内置 | 节点标题/说明/层级可调整，增删改；[大纲实图](../assets/readme/outline.png) |
| 分章 / 全文生成与章节编辑 | 内置 | Engine 按要求、评分与章节写作说明生成；支持逐章修改；[章节实图](../assets/readme/section-edit.png)，`ai_service.py` |
| 提示词 / 大纲模板 | 内置 | 配置提取技术指标、大纲、章节提示词与大纲模板；`templates/settings.html` |
| 项目保存与重开 | 内置 | 本机 SQLite 与文件目录持久化；`database.py` |
| GUI 与 Agent 共用项目 | 内置，合成 API 已验 | API 创建/读取同一项目、大纲和章节；`agent_api.py`、`database.py` |
| Workspace mode | 内置，合成 API 已验 | 外部 Agent 提供写作，工作台解析/存储/结构校验/编译/导出；不要求应用模型 Key |
| Engine mode | 内置，接口/模拟已验 | 使用应用配置的模型执行抽取和生成；真实云模型端到端效果待验 |
| 稳定章节 ID 与 revision | Agent API 内置 | 保留 `section_id`；冲突409后重读；批量写回全成或回滚；GUI实际编辑推进已有revision，接手仍需重读内容 |
| 能力发现、状态与事件 | 内置 | capabilities、status-summary、events、异步任务进度；用于协调与恢复上下文，不是自动备份 |
| 结构完整性校验 | 内置 | 检查大纲、章节、空叶章和编号等；**不检查事实、法规合规或废标风险** |
| Word / Markdown | 内置，合成实物已验 | Word标题/表格/封面/目录域/页码/页面配置；[8页实际导出](../assets/readme/synthetic-bid-sample.docx?raw=true) |
| Mermaid 图表入 Word | 有条件 | 需桌面 Mermaid 服务与可信当前 Chromium；纯Web或环境不足无法嵌入，不等于任意图片导入 |
| PDF / DOCX 解析 | 内置文本抽取 | 文本型文件；扫描件无内置OCR；旧DOC仅Windows Word COM条件支持 |
| OpenAI 兼容模型 | 协议支持，逐服务待验 | 地址/Key/模型自配；不等于所有模型或服务商通过 |
| 知识库 / 联网 / 内部系统 | 外部 Agent 可扩展 | 外部系统检索、推理后写回内容；本应用不内置RAG/搜索/知识管理 |
| OCR / 查重 / 废标检查 | 不支持 | 需要其他工具与人工审核 |
| 公网多租户 / 多人实时协作 | 不支持 | 默认个人本机使用 |

## 如何核对

1. 阅读 [Agent Skill](../../skills/aibid-project-orchestrator/SKILL.md)、[Agent 指南](agent-guide.md)与运行时 `/agent/openapi.json`。
2. 本地执行 [验证入口](development.md)；源码中的 `tests/api` 与 `tests/agent_api` 使用临时数据和模拟，不产生真实质量结论。
3. 查看官网的合成项目截图及实际 Word。截图是界面证据，Word 是格式证据；两者都不是投标内容质量基准。

下一步：[兼容表](compatibility.md) · [限制](limitations.md) · [FAQ](faq.md)。

## 实际接力证据

隔离临时项目、无应用模型Key/无云调用：HTTP Workspace写入合成章节→浏览器GUI打开并保存人工复核句→API读回内容且revision从1到2→GUI直接下载Word，抽文包含人工补充。

[实际GUI](../assets/readme/workspace-gui-human-review.png) · [脱敏结果JSON](../assets/readme/workspace-handoff-evidence.json) · [实际Word](../assets/readme/workspace-human-reviewed.docx?raw=true)。这是测试驱动HTTP协议演示，不是具体Agent客户端或真实模型效果验证。
