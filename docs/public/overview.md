# 产品与架构概览

ClawBID 古德标书是面向人和 AI Agent 的开源标书工作台（AI bid / tender / proposal generator）。用于整理招标要求、编写技术标和技术方案草稿：资料解析→技术指标与评分确认→多级大纲→分章或全文生成→预览与 Word/DOCX 交付。

## 三个选择理由

1. **同一项目，GUI 与 Agent 两个入口。** 项目资料、要求、大纲、章节与导出落在同一应用存储中。人工可在可视化工作台查看、调整；外部 Agent 可通过 API 读取并写回结构化成果。
2. **两种 Agent 工作方式。** Workspace 使用外部 Agent 自己的 AI，工作台负责解析、保存、校验、编译与导出。Engine 使用工作台配置的模型，复用要求抽取、大纲、章节与全文生成流程。
3. **交付是可继续编辑的 Word。** 章节、表格与页面格式进入 DOCX，供人工复核与后续排版；也可导出 Markdown。

## 为谁准备

- 投标专员、技术方案编写者：希望把要求、目录、章节和导出放进连续流程。
- 已有 AI Agent 的用户：希望 Agent 的成果进入可查看、可编辑的项目，而非零散聊天稿。
- 开发者与集成者：需要本地项目存储、版本化接口、Skill 和可修改源码。

如果你需要开箱即用的 OCR、内置企业知识库、标讯采集、查重、废标审核、公网多人 SaaS 或无需复核的正式投标终稿，当前版本不适合直接承担这些任务。

## 数据与工作分工

```mermaid
flowchart LR
    H[人工] --> G[GUI 确认 / 编辑 / 预览]
    A[外部 Agent] --> V[Agent API V1]
    G --> P[(同一项目: 资料 / 要求 / 大纲 / 章节)]
    V --> P
    V --> E[可选 Engine: 用户配置模型]
    E --> P
    P --> C[结构校验 / 编译]
    C --> W[Word / Markdown]
```

外部 Agent 在 Workspace mode 可自行调用模型、检索或企业内部工具，再将结果写回。ClawBID 不提供内置联网搜索或知识库。Engine mode 的模型请求由 ClawBID 发往用户配置的 OpenAI 兼容服务。

## 实现结构

| 层 | 实现与职责 |
|---|---|
| 可视化界面 | HTML/CSS/JavaScript，五步流程、项目列表、设置与预览 |
| 应用后端 | Python / FastAPI；`app.py`、`routes.py` |
| Agent 入口 | `/api/v1`；`agent_api.py`；Skill 与运行时 OpenAPI |
| 项目持久化 | SQLite、本地上传与导出目录；`database.py` |
| 模型调用 | `ai_service.py`，用户配置地址、Key 与模型 |
| 桌面源码 | Electron / PyWebView；启动与可选图表渲染能力 |

`outline + sections` 是 Agent 的权威内容源。`section_id` 稳定定位章节，`section_code` 用于展示/编译顺序。Agent 更新使用 `revision` 控制冲突；GUI实际编辑推进已有revision，Agent交接时仍需重读内容并协调写入；它不是统一协同锁。`status-summary` 和 `events` 便于重读进度与操作记录，不等于自动灾备或完整版本回滚。

## 沿革与当前版本

项目源自 2025 年的 GoodAI 标书生成器公开项目，经历 AIBid 工作流演进，现以 ClawBID 表达人与 Agent 共用工作台的方向。旧公开仓的代码与社区历史保留；旧版本宣传数字不代表本版实测。当前源码为 `1.1.0-rc.1` 预览稿。

继续阅读：[能力地图](capabilities.md) · [兼容状态](compatibility.md) · [Agent 指南](agent-guide.md) · [快速开始](quickstart.md) · [FAQ](faq.md)。
