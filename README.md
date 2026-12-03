# ClawBID 古德标书

**开源 AI 标书工作台。用你已有的 Agent 起草投标技术方案，在同一个项目里复核和改稿，再导出可编辑 Word。**

演示里，Agent 先写好巡检章节，投标人员在工作台补充项目经理复核要求，导出的 Word 保留了这句话和职责表。也可以直接用图形界面解析招标文件、确认评分标准、编制大纲和正文。

*Open-source AI bid / tender proposal workspace with shared GUI and Agent workflows and editable Word export.*

[看 13 秒实录](docs/assets/readme/scoring-to-word.mp4?raw=true) · [下载同次 Word](docs/assets/readme/park-maintenance-reviewed.docx?raw=true) · [运行本机示例](#04-快速开始)

[![左侧是 ClawBID 保存后的巡检章节，右侧是同次 Word 的可编辑表格和同一句复核要求](docs/assets/readme/workspace-word-hero.png)](docs/assets/readme/workspace-word-hero.png)

[English](README.en.md) · [Agent 接入](#06-agent-接力与两种模式) · [官网](https://clawbid.cn/)

- **了解产品**　[01 适用场景](#01-适用场景) · [02 看演示和 Word 成品](#02-看演示和-word-成品) · [03 完整功能](#03-完整功能)
- **开始使用**　[04 快速开始](#04-快速开始) · [05 在界面中完成一份标书](#05-在界面中完成一份标书) · [06 Agent 接力与两种模式](#06-agent-接力与两种模式)
- **深入评估**　[07 API 与项目架构](#07-api-与项目架构) · [08 兼容性与常见问题](#08-兼容性与常见问题) · [09 开源沿革与参与](#09-开源沿革与参与)

> 本页演示使用同仓库的 Workspace 评分预览版。主分支保留 GoodAI 早期源码和项目首页。 [演示对应源码](https://github.com/ImGoodBai/ClawBID/tree/3be41e54d5c4689fb7b6b9724192c274d9589e50)

## 01 适用场景

ClawBID 为投标专员、技术方案编写者和集成开发者提供同一个项目工作台。

- **按评分要求编制技术标。** 导入招标文件，确认技术指标和评分标准，编辑多级大纲，再分章或全文起草。你可以回到指定章节补写、重写或修改内容。
- **让已有 Agent 接手起草。** 外部 Agent 可以通过 API 将要求、大纲和章节写入项目。人打开同一项目就能接着审阅和编辑。
- **把成果交给同事继续审校。** 从同一项目导出可编辑 DOCX，保留层级标题、正文、表格和页面设置，也可导出 Markdown。

[看一次实际的人机交接](#06-agent-接力与两种模式)

## 02 看演示和 Word 成品

### 园区设备维护 · 从评分表到 Word

导入招标 DOCX 后，评分响应表保留三条原表记录和 **20／15／15 分**。投标人员核对故障响应与常规巡检的对应章节，再把验收交付标为「缺证据」。实录中从评分表打开巡检章节，补一句复核要求，并在界面下载 Word。草稿由脚本通过 Workspace API 写入，应用内模型引擎关闭。

[看 13 秒实录](docs/assets/readme/scoring-to-word.mp4?raw=true) · [下载源招标 DOCX](https://raw.githubusercontent.com/ImGoodBai/ClawBID/3be41e54d5c4689fb7b6b9724192c274d9589e50/examples/park-maintenance-tender.docx) · [下载同次导出的 Word](docs/assets/readme/park-maintenance-reviewed.docx?raw=true) · [核对运行记录](docs/assets/readme/scoring-demo-result.json)

成品保留四个主章节、两个二级标题、职责表和人工补写的复核要求。目录页中的条目和页码由文档编辑器更新目录域后生成。

<p><a href="docs/assets/readme/scoring-word-page-1.png"><img src="docs/assets/readme/scoring-word-page-1.png" width="22%" alt="同次 Word 的封面"></a> <a href="docs/assets/readme/scoring-word-page-2.png"><img src="docs/assets/readme/scoring-word-page-2.png" width="22%" alt="同次 Word 的目录页，打开后更新目录域"></a> <a href="docs/assets/readme/scoring-word-page-3.png"><img src="docs/assets/readme/scoring-word-page-3.png" width="48%" alt="同次 Word 的正文、两级编号、职责表、人工修改和页码"></a></p>

<details>
<summary>展开 42 秒 Workspace 接力演示</summary>

[![ClawBID 现版演示封面，点击播放 Agent 写入、人工复核与 Word 交付](docs/assets/readme/workspace-handoff-cover.jpg)](docs/assets/readme/workspace-handoff.mp4?raw=true)

用一份园区设备维护方案演示。Codex 通过 Workspace API 写入两节正文，在 ClawBID 界面补充巡检后的复核要求，再导出并核对 Word。录屏约 42 秒，使用合成项目。

[播放 MP4](docs/assets/readme/workspace-handoff.mp4?raw=true) · [下载同次导出的 Word](docs/assets/readme/clawbid-workspace-reviewed.docx?raw=true)

旧演示的 Word 保留当时的导出结果，部分标题存在重复编号。上面的评分预览样稿已修正这一问题。

</details>

<details>
<summary>原版 GoodAI 快速上手录屏</summary>

[![GoodAI 历史操作录屏，展示章节正文与导出](docs/assets/readme/goodai-demo-cover.jpg)](docs/assets/readme/goodai-demo.mp4?raw=true)

22 秒节选自原版快速上手录屏。依次展示已有正文的章节工作台、格式化预览，以及在 WPS 中翻阅导出的 Word 文档。完整教程约 2 分 49 秒，飞书要求登录。[查看完整教程](https://100agents.feishu.cn/wiki/AgXAwYMTSi4kJ6kASV7cv4CFnfd?fromScene=spaceOverview)

</details>

### 8 页 Word 排版示例

这份 DOCX 来自预置模拟项目的实际导出，含封面、章节、表格与页码。 [下载 8 页合成 Word](docs/assets/readme/synthetic-bid-sample.docx?raw=true)

<p><a href="docs/assets/readme/word-preview.png"><img src="docs/assets/readme/word-preview.png" width="57%" alt="当前版实际导出Word正文：需求响应、实施方案和职责表格"></a> <a href="docs/assets/readme/word-cover.png"><img src="docs/assets/readme/word-cover.png" width="35%" alt="当前版合成Word封面"></a></p>

**打开文件可核对：** 标题与正文可以编辑；职责、工作项、交付记录以 Word 表格保留；封面与页码已导出。目录使用 Word 目录域，右键更新目录，或全选并更新域可刷新页码。封面、纸张、方向、边距等可在导出界面配置。

<details>
<summary>展开历史 Word 图文排版及原文件</summary>

再看一份原项目存档的历史实际导出：以下为 **2026 年 8 月历史演示 Word** 的正文页，展示多级标题、成段技术方案和流程图的页面效果。

<p align="center"><a href="docs/assets/readme/historical-word-page-37.png"><img src="docs/assets/readme/historical-word-page-37.png" width="75%" alt="历史Word正文：安全施工多级标题、完整段落与流程图"></a></p>

[下载历史项目 Word 原文件](docs/assets/readme/historical-project-sample.docx?raw=true)。历史模板仍需人工审校、复核章节编号，不以历史页数作为本版输出基准。

</details>

## 03 完整功能

**一眼判断：项目管理、写作控制、格式交付和 Agent 集成是否覆盖你的工作。**

| 工作环节 | 已提供的功能 | 解决的具体问题 |
|---|---|---|
| 项目管理 | 新建、查看、删除项目；本机保存与重开；模拟项目入口 | 一份投标任务对应一份工作空间，资料与成果有归属 |
| 招标文件解析 | 上传文本型 PDF / DOCX。DOCX 正文段落和表格按原顺序提取，Agent 可读取文本或下载原件 | 写在 DOCX 表格里的时限、频次和分值能随原文进入编制流程 |
| 要求整理 | 技术指标与评分标准抽取、人工确认与编辑；Agent 也可直接写回 | 先核对服务范围、响应要求与评分关注点，再进入写作 |
| 评分响应表 | 展开原表行，关联响应章节，记录待补证据。GUI 与 Agent 共用数据 | 核对「2 小时响应」来自哪一行、由哪一章回答，以及交付依据是否齐全 |
| 多级大纲 | 生成目录，编辑标题和写作说明，新增、删除节点，调整结构 | 写正文前决定章节如何回应项目要求 |
| 分章与全文 | 单章生成、重新生成；按大纲生成全文，查看异步任务进度 | 既能推进整份草稿，也能集中处理需要改动的章节 |
| 章节编辑 | 查看写作要求、正文和表格，编辑内容并保存 | 人工意见直接进入章节，已有最终稿随保存刷新 |
| 写作定制 | 配置要求提取、大纲、章节提示词，以及大纲模板 | 将常用写法与编制结构融入工作流程 |
| 全文检验 | 普通/格式化预览，字数和章节状态，导出任务进度与近期任务 | 交付前集中检查内容和版式，而非生成完即结束 |
| Word / Markdown | 可编辑标题、中文正文与表格；封面、目录域、页码、纸张、方向、边距等设置 | 保留后续修改与协作空间，也能导出 Markdown 二次处理 |
| 可选图表 | Mermaid 流程图等渲染与 Word 嵌入，依赖桌面服务和可信 Chromium | 在满足渲染条件时把结构图带入文档 |
| Agent 接入 | 版本化 API、Skill、OpenAPI、能力发现；Workspace / Engine 双模式 | 让已有 Agent 操作实际项目，而不只输出纯文本 |
| 写入协调 | 稳定 `section_id`、`revision` 冲突检测、批量写入事务 | 在结构调整和人机接力时保留章节身份、发现旧版本写入 |
| 进度与交付门槛 | 状态摘要、操作事件、结构完整性校验、编译与导出状态 | 看清缺章、空章与当前进度，完成检查后再交付 |

适用于技术标、服务方案与其他投标技术方案草稿。[完整能力与证据](docs/public/capabilities.md)

## 04 快速开始

**先用模拟项目走通操作，再接自己的模型与资料。**

以下命令启动第 02 节实际演示的评分预览版，需要 Python 3.12。

```bash
git clone --branch workspace/scoring-preview https://github.com/ImGoodBai/ClawBID.git
cd ClawBID
git checkout 3be41e54d5c4689fb7b6b9724192c274d9589e50
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Windows PowerShell 激活使用 `.venv\Scripts\Activate.ps1`。启动后打开 http://127.0.0.1:8000 ，进入项目列表先选“模拟项目”体验；模拟项目使用预置内容。看到可展开的多级大纲后，打开任意已有正文的章节，再到“检验导出”下载 Word。需要生成自己的标书时，在设置中配置模型。

想看同题评分表，创建普通项目，上传仓库里的 `examples/park-maintenance-tender.docx`，点「评分响应表」。打开原表行和分值无需配置模型。 [园区样例操作步骤](https://github.com/ImGoodBai/ClawBID/blob/3be41e54d5c4689fb7b6b9724192c274d9589e50/docs/public/scoring-preview.md)

默认数据库为 `aibid.db`，上传与导出在 `uploads/`，配置在 `config/config.json`。备份这些资产可保留项目，也可用 `AIBID_USER_DATA_DIR` 指定独立数据目录。停止服务按 Ctrl+C。 [详细启动与备份说明](docs/public/quickstart.md)

## 05 在界面中完成一份标书

以下用合成文字示例、当前版实际界面和明确标注的历史界面说明编制流程。演示输入与测试字数不作为真实模型质量或长文性能承诺。

### 第一步：上传招标资料，建立项目

新建项目后上传招标文件，应用提取可读文本，作为后续要求整理和写作的基础。常规输入是文本型 PDF 与 DOCX；单文件上传上限为 20MB，DOCX 解压内容累计上限为 80MB。Agent 可以读取解析文本，也能下载原件交给自己的工具处理。首次体验可直接创建“模拟项目”，不消耗云模型调用。

例如编制设备维护方案，先准备服务范围、设备数量、响应时限、巡检频次和交付要求，而不是从一句“帮我写标书”开始。运行 `python examples/generate_sample.py` 可生成合成招标 DOCX，用来练习上传和资料确认。

### 第二步：确认技术指标与评分标准

遇到有「评分项」和「分值」等表头的 DOCX 表格，可以展开对应的原表行。建好大纲后回到评分响应表，选择响应章节，标为「待确认」「已覆盖」或「缺证据」。投标人员可点「打开章节」跳到正文继续复核，Agent 可经 API 读取同一条记录。 [实机评分响应表](docs/assets/readme/scoring-responses.png)

提取结果分为技术指标与评分标准两部分，你可以直接补充和修正。把服务期限、响应约束、责任边界和评分关注点先核对清楚，后续大纲与章节才有可用依据。示例中要求、评分都明确列出，便于检查章节是否围绕同一组信息展开。

本例可先核对这组编制输入（**合成文字示例**）：

| 技术要求 | 对应评分关注 |
|---|---|
| 服务期限12个月，维护20台设备 | 实施方案是否覆盖服务范围 |
| 每月巡检，紧急故障2小时内响应 | 是否写清措施、责任人与时效 |
| 每月提交维护记录和故障闭环报告 | 是否提供交付成果与验收依据 |

这些信息确认后，分别进入大纲与章节说明；具体数值只是演示输入，不是产品性能指标。

### 第三步：搭大纲，明确每一章要写什么

根据确认后的要求生成多级大纲，选择大纲层级与参考模板，查看标题及章节写作说明。你可以新增、编辑、删除节点，调整章节结构，在动笔前先判断“项目理解、实施方案、质量保障”等部分如何组织。章节写作说明可以具体到措施、责任人、交付记录或验收方式。

![历史原项目大纲：多级技术方案目录与逐章写作说明](docs/assets/readme/historical-outline.png)

*原项目历史合成演示界面局部，展示技术方案细分目录与逐章写作说明。这里用于说明结构编辑方式；当前版真实接力证据见第05章。*

### 第四步：分章起草，逐章检查与修改

按大纲生成全文，也能只生成或重写某一章。界面显示章节状态、字数参数与任务进度，点击章节可查看写作要求、正文和表格。哪里需要补充，就定位到哪里修改，不必为了改一句承诺重跑整份文档。

要求提取、大纲生成、章节生成的提示词均可配置，大纲模板可按常用技术方案结构调整。结果保存到本机，重新打开项目可以继续处理；任务运行时需保持应用进程，异常时检查状态与设置后再重试。

![当前版章节工作台：已选章节、完整正文和职责表格](docs/assets/readme/section-edit.png)

### 第五步：预览全文，导出 Word

在检验页检查正文和表格，选择封面与页面格式，填写投标单位、编制人、日期和修订号等信息。导出的文件示例见[第 02 节](#02-看演示和-word-成品)。格式化 Word 在后台导出，查看任务进度，完成后下载；Markdown 可用于接入其他排版或内容处理工具。GUI 保存章节内容会刷新已有最终稿，人工补充能够进入导出文件。

![全文检验与Word格式设置](docs/assets/readme/workspace.png)

可配置版式仍需检查成品：不同 Word 版本的复杂分页、字体和部分 Markdown 语法可能有差异。可选 Mermaid 图表嵌入需要桌面渲染服务及可信的当前 Chromium；纯 Web 条件不足时不嵌入图表。

## 06 Agent 接力与两种模式

### 一次已验证的接力

在园区设备维护样例中，脚本通过 Workspace API 写入大纲和章节。投标人员从评分响应表进入「常规巡检」，在界面保存下面这句复核要求。

> 每次巡检结束后，由项目经理核对设备清单并确认遗留问题责任人。

保存后，API 回读同一节，版本从 1 更新到 2。随后在界面导出的 Word 保留了新增句子和原有表格。这次运行使用 Workspace，ClawBID 端的模型引擎处于关闭状态。

[查看界面保存结果](docs/assets/readme/scoring-workspace-reviewed.png) · [下载实际导出的 Word](docs/assets/readme/park-maintenance-reviewed.docx?raw=true) · [查看验证结果](docs/assets/readme/scoring-demo-result.json)

### 选择 Agent 的运行方式

| | Workspace：Agent 自带 AI | Engine：复用工作台生成 |
|---|---|---|
| 谁推理与写作 | 外部 Agent 的模型和工具 | ClawBID 配置的 OpenAI 兼容模型 |
| 应用内模型 Key | 不需要 | 需要 |
| 应用职责 | 解析、下载、存储、校验、编译、导出 | 前述能力，加要求抽取、大纲、单章和全文生成 |
| 常见用法 | 已有 Agent 或企业工具链，希望成果进入可视化项目 | 已配置模型，希望 Agent 调用现成编制流程 |

#### Workspace 用例

可以给具备 HTTP 工具能力的 Agent 这样的任务说明：

> 读取本机 ClawBID 的 Skill 与能力发现，使用 Workspace。创建设备维护方案项目，读取招标文本，整理技术要求和评分标准，写入多级大纲与章节。保留稳定章节 ID，先校验再编译，暂停等我在 GUI 复核；接手时重新读取内容和版本，最后导出 Word。

Agent 先创建项目，读取或解析原文，再写入 `specifications`、`outline`、`sections`。外部检索、知识库或内部系统由 Agent 自己接入；ClawBID 提供项目承接，不内置这些检索能力。这样你已有的资料处理流程可以继续使用，同时获得可检查的目录、章节和交付文件。

#### Engine 用例

在应用设置中配置模型后，Agent 可触发要求抽取、生成大纲，按需生成单章或全文，再读取任务进度、检查结果并导出。例如先生成整个实施方案，再要求 Agent 只重写某节巡检安排，最后由人检查响应时限与人员承诺。Engine 结合技术指标、评分标准和章节写作说明组织生成请求。

## 07 API 与项目架构

### 连接本机 API

设置中心的“Agent 接入”提供 Base URL 和 Token。将接入包中的 `base_url` 填入 `CLAWBID_API_BASE_URL`，它已经包含 `/api/v1`。将本机 Token 填入 `CLAWBID_AGENT_TOKEN`。首次连接先请求能力发现。

```bash
curl --fail-with-body "$CLAWBID_API_BASE_URL/capabilities" \
  -H "Authorization: Bearer $CLAWBID_AGENT_TOKEN"
```

成功时返回能力信息。`ai_enabled` 表示本机引擎是否已启用，Agent 可据此选择 Workspace 或 Engine。401 或 403 时核对接入包。接口字段以本机 `/agent/openapi.json` 为准。[Agent 接入指南](docs/public/agent-guide.md) · [完整 Skill](skills/aibid-project-orchestrator/SKILL.md)

### 项目数据怎样流转

```mermaid
flowchart LR
    G[人工在 GUI 编辑] --> P[(同一项目)]
    A[外部 Agent 通过 API 写入] --> P
    E[可选 Engine 生成] --> P
    P --> V[结构校验与编译]
    V --> W[Word 或 Markdown]
```

大纲和章节是编译的内容来源。`section_id` 用于稳定定位，`section_code` 用于显示和编译排序。写前读 `revision`，遇到 409 后重读再处理。批量写回全成或全回滚。用 `status-summary` 查看缺章、空章与可编译状态，用 `events` 查看操作记录。

核心实现是 **Python / FastAPI + HTML / JavaScript + SQLite**，没有必须购买的托管后端。`app.py` 负责应用入口，`routes.py` 提供 GUI 工作流，`agent_api.py` 提供版本化接口，`database.py` 管理项目存储，`ai_service.py` 组织模型请求；Electron 和 PyWebView 提供桌面入口。

API 覆盖源文件、要求、大纲、章节、任务与导出。外部 Agent 可以沿用这些接口编排整条工作流。

验证使用 `bash scripts/verify.sh <profile>`，可选 `api-smoke`、`agent-api`、`ui-smoke`、`local-collect` 等；测试使用临时数据。[研究 Agent 的资料入口](llms.txt) · [架构概览](docs/public/overview.md) · [文档索引](docs/public/README.md)

## 08 兼容性与常见问题

**先判断环境与成本，再选择适合自己的运行方式。**

**模型自选，项目本机保存。** 在设置中填写 OpenAI 兼容基础地址、API Key 与准确模型名，测试连接后保存。BYOK 让你选择自己的服务商与额度，没有作者内置共享 Key；连接测试可能产生一次请求费用。DeepSeek 等云服务或 Ollama、LM Studio 等本地服务是否可用，取决于其兼容接口、参数和输出，需要按具体环境验证。

| 运行方式 | 要求与当前验证范围 |
|---|---|
| 本地 Web 源码 | 推荐 Python 3.12；macOS 本机合成 GUI / API / Word 流程已验 |
| Ubuntu CI | 依赖安装、API、Agent 和源码导出检查已验；Linux GUI / 桌面未专项验收 |
| Windows 源码 | 提供运行及构建入口，Windows 真机使用待验 |
| Electron / PyWebView | 提供桌面源码；开发构建所需 Node.js 为 22.12 或更新版本 |

已公开的 ClawBID 预览源码采用 **Apache-2.0**，可按许可使用、修改和商用，第三方遵守 [NOTICE](https://github.com/ImGoodBai/ClawBID-preview-backup-20261202/blob/4b71f29b99be1251c1a54eca5aa8cd1ef637adeb/NOTICE)。开源不包含模型额度：模型 API、外部 Agent 服务、硬件与部署成本由用户承担。录屏使用 `1.1.0-rc.1` 的后续构建。飞书提供此前版本的 Windows 下载资料。

### 文件和使用边界

**能直接用于正式投标吗？** 输出是辅助草稿。资质、人员、价格、工期、数据和合同承诺必须由人核实，不保证合规或中标。结构校验检查大纲、缺章、空叶章、编号等，不等于事实核验、查重或废标检查。

**扫描 PDF、旧 DOC、Excel 呢？** 文本 PDF 与 DOCX 支持抽取；没有内置 OCR，扫描件请先转换。旧 DOC 依赖 Windows Word COM，推荐另存 DOCX；Excel 未列为本版支持输入。复杂版面、模型上下文与超时也会影响结果，可分章处理并核对。

**本地运行等于数据不出电脑吗？** 项目资产默认本机保存，但调用云模型会把相关内容发送给配置的服务商，外部 Agent 也有自己的数据路径。Key 存本地配置，建议使用专用低额度 Key。默认个人本机使用，不直接开放公网，不提供多租户或多人实时协作。

**知识库、联网、自动恢复支持到哪一步？** 知识库、检索与内部系统可由外部 Agent 提供，应用不内置 RAG 或搜索。状态和事件帮助恢复上下文，不等于自动灾备或完整版本回滚；后台任务需要应用进程持续运行。

**哪些还待验证？** 真实云模型端到端效果、成本与长文基准，Windows 真机以及具体模型/Agent 客户端专项测试尚待补齐。当前不使用未经本版实测的效率、价格或长文数字作承诺。更多见[兼容表](docs/public/compatibility.md)、[FAQ](docs/public/faq.md)与[隐私说明](docs/public/privacy.md)。

## 09 开源沿革与参与

**了解项目从哪里来，按真实需要选择工具，也欢迎一起改进。**

### 从 GoodAI、AIBid 到 ClawBID

项目源自 2025 年的 **GoodAI 标书生成器**公开项目，经历 **AIBid** 工作流演进，现在以 **ClawBID 古德标书**推进人和 Agent 共用工作台的方向。[GoodAI v0.5 旧版说明](docs/legacy/GoodAI-v0.5.md)保留了早期用法和更新记录。

### 相关开源项目与选择

我们参考了几款开源标书工具在上手、证据关联和写作流程上的设计。

- 易标提供桌面发行包、实机操作教程，并展示排版和 Word 导出。 [OpenBidKit / 易标](https://github.com/FB208/OpenBidKit_Yibiao)
- 灵燕展示如何围绕评分项整理招标原文依据，以及如何通过修订和批注审阅 Word。 [LingYan Bid Agent / 灵燕](https://github.com/joychin/LingYan-Bid-Agent)
- 标书匠围绕工程技术标组织文件、目录、正文编辑器与对话编制。 [BidCraft / 标书匠](https://github.com/zeronezer/bidcraft)

- 中标狗把评分点拆解、偏离表和可编辑 Word 作为主要交付，并展示实际导出页。[bid-dog](https://github.com/shandianT/bid-dog)
- AI 智能投标系统覆盖从标讯筛选到投标管理，适合研究招投标全流程工具的读者。[AItoubiao](https://github.com/cyberdaddyleo/AItoubiao)

### 一起改进

由 [古德白 / ImGoodBai](https://github.com/ImGoodBai) 发起。欢迎用合成项目反馈解析、目录、章节和 Word 交付问题，贡献模型兼容记录、平台测试与 Agent 集成样例。报告问题时附版本、运行方式和复现步骤，去除 Key 与真实投标材料。下一步优先补真实模型质量/成本基准、Windows 真机和具体客户端集成验证。

如果这个 AI 标书工作流对你有帮助，欢迎 **Star** 或提交 [Issue](https://github.com/ImGoodBai/ClawBID/issues)，也欢迎按[贡献指南](CONTRIBUTING.md)参与改进。

[Apache-2.0](https://github.com/ImGoodBai/ClawBID-preview-backup-20261202/blob/4b71f29b99be1251c1a54eca5aa8cd1ef637adeb/LICENSE) · [第三方归属](https://github.com/ImGoodBai/ClawBID-preview-backup-20261202/blob/4b71f29b99be1251c1a54eca5aa8cd1ef637adeb/NOTICE) · [安全报告](SECURITY.md) · [开发与测试](docs/public/development.md) · [English](README.en.md)
