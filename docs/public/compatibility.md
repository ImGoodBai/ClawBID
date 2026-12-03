# 兼容与验证状态

源码 `1.1.0-rc.1`；2026-12-02。区分代码入口、协议适配和实际环境验证，避免把“可配置”当作“已验证”。

## 平台与运行方式

| 方式 | 要求 | 当前状态 |
|---|---|---|
| 本地 Web 源码 | 推荐 Python 3.12；现代浏览器 | macOS 本机合成 GUI/API/导出流程已验；不是云模型质量验证 |
| Windows Web 源码 | Python、依赖；PowerShell激活虚拟环境 | 有入口与文档，Windows真机待验 |
| Linux Web 源码 | Python与系统依赖 | Ubuntu CI依赖安装、API / Agent / 导出已验；Linux GUI / 桌面未专项验收 |
| Electron | Node.js 22.12+，Python后端/打包依赖 | 提供源码/构建材料；不提供经验证安装包 |
| PyWebView | `requirements-desktop.txt`与系统WebView | 源码入口存在，平台运行需自验 |
| 公网 SaaS | 多租户、反向代理等 | 当前不支持；默认仅本机 |

## 输入与交付格式

| 格式 / 能力 | 状态与条件 |
|---|---|
| DOCX输入 | 支持文本解析，复杂排版不保证原样保留 |
| 文本型PDF输入 | 支持文本抽取，复杂表格/版面需核对 |
| 扫描PDF / 图片OCR | 无内置OCR；请先用其他工具转文本或DOCX |
| 旧DOC输入 | 依赖Windows Word COM；其他环境不保证，推荐另存DOCX |
| Word/DOCX输出 | 标题、表格、中文可编辑；封面/目录域/页码/纸张/边距；目录可能需Word更新域 |
| Markdown输出 | 支持；用于二次处理 |
| 图表入Word | Mermaid桌面渲染服务+可信当前Chromium条件支持；纯Web不保证 |
| 任意图片自动读取 | 不支持任意本地/远程Markdown图片自动加载 |

## 模型与客户端

| 接入项 | 支持层级 |
|---|---|
| OpenAI兼容API | 应用支持配置基础地址、Key、模型名；具体参数/输出格式以服务商实测为准 |
| DeepSeek等云服务 | 可作为兼容协议适配对象；本版未完成逐服务真实端到端验收 |
| Ollama / LM Studio等本地服务 | 若提供适配的OpenAI兼容接口，可自行配置尝试；未专项验证，不承诺开箱即用 |
| Workspace外部Agent | 无需应用内模型Key，Agent自行写回资料/大纲/章节；API合成流程已验 |
| Claude / Codex / OpenClaw等具体客户端 | 可依据OpenAPI与Skill集成，未逐个客户端专项验证；无内置专用连接器承诺 |
| 内置引擎真实模型质量 | 待验证；模拟项目不调用真实模型 |

模型费用由用户向服务商支付，外部 Agent 也可能另计费。使用云服务会发送相关内容；全离线需要自行提供满足条件的推理与解析环境，不是当前全流程已验承诺。

开始前先请求 `GET /api/v1/capabilities`，读取运行中实际解析格式和引擎配置能力。参见[接入指南](agent-guide.md)、[隐私](privacy.md)。
