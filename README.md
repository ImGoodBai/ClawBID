<p align="center"><img src="site/landing/assets/cover.svg" alt="ClawBID 古德标书：从招标文件，到可编辑 Word" width="100%"></p>

<p align="center"><a href="https://imgoodbai.github.io/ClawBID/">产品介绍</a> · <a href="docs/public/quickstart.md">快速开始</a> · <a href="site/landing/assets/synthetic-bid-sample.docx?raw=true">下载 Word 示例</a> · <a href="docs/public/agent-api.md">Agent API</a></p>

**ClawBID 古德标书** 是本地运行、自带模型的开源 AI 标书工作流。面向需要整理投标技术方案的团队与个人：上传招标文件，核对技术要求和评分标准，编辑大纲，按章生成草稿，再导出可编辑 Word。

*An open-source, local-first AI bidding document workflow: bring your own OpenAI-compatible model, review requirements, edit outlines, and export editable Word documents.*

![实际应用界面：左侧章节表格预览，右侧封面与页面格式设置](site/landing/assets/workspace.png)

*合成设备维护项目的实际界面（已裁去导航与通知浮层）。演示使用模拟内容，不代表真实云模型生成效果。*

## 从要求到交付

| 步骤 | 你能做什么 |
| --- | --- |
| ① 上传附件 | 提取招标文件文本，建立项目资料 |
| ② 确认资料 | 核对技术指标与评分标准，补充或纠正信息 |
| ③ 编辑大纲 | 调整章节层级、标题与说明 |
| ④ 按章生成 | 逐章生成、检查并完善内容 |
| ⑤ 检验导出 | 预览全文，设置格式，导出 Word 或 Markdown |

- **结构先行**：要求和大纲经过确认，再进入章节写作。
- **交付可编辑**：Word 保留章节和表格，便于继续审校与排版。[查看 8 页合成示例](site/landing/assets/synthetic-bid-sample.docx?raw=true)。
- **模型自己选**：配置自己的 OpenAI 兼容 API 地址、Key 和模型名，无作者内置 Key。
- **界面与 Agent 共用流程**：本地 Web 操作，也可通过版本化 API 接入自动化。

## 快速运行

推荐 Python 3.12，macOS / Linux：

```bash
git clone --branch workspace/scoring-preview https://github.com/ImGoodBai/ClawBID.git
cd ClawBID
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

打开 http://127.0.0.1:8000 ，先点“模拟项目”体验界面，再在设置中配置模型。运行 `python examples/generate_sample.py` 可生成合成招标 DOCX 用于练习。[完整指南](docs/public/quickstart.md) 包含 Windows 激活方式；[开发构建](docs/public/development.md) 介绍桌面源码运行。

## 体验 DOCX 评分响应

在普通项目上传[园区维护招标样例](examples/park-maintenance-tender.docx?raw=true)，打开「评分响应表」查看 20／15／15 分和对应的原表行。打开该表可直接读取上传的 DOCX，无需调用模型。项目中已有大纲时，可为评分项选择响应章节，标记「待确认」「已覆盖」或「缺证据」。用图形界面改稿后可导出格式化 Word。 [重现步骤与导出记录](docs/public/scoring-preview.md)

## 发布范围与使用边界

当前 **1.1.0-rc.1** 是首次源码发布候选，提供本地 Web、桌面源码和 Agent API。真实云模型端到端效果、Windows 环境尚待验证，暂无经验证安装包。示例均为合成 / 模拟内容；生成内容需要人工审核，不保证中标。

项目保存在本机。使用云模型时，相关文档内容会发送给你配置的服务商；本地保存不等于数据不出电脑。默认个人本机使用，请勿直接开放公网。详见[功能限制](docs/public/limitations.md)和[隐私安全](docs/public/privacy.md)。

## 文档与贡献

由 [古德白](https://github.com/ImGoodBai) 发起。如果这个工作流对你有帮助，欢迎 [Star](https://github.com/ImGoodBai/ClawBID) 或通过 [Issue](https://github.com/ImGoodBai/ClawBID/issues) 提出建议。

[文档入口](docs/public/README.md) · [Agent 接口](docs/public/agent-api.md) · [贡献说明](CONTRIBUTING.md) · [安全报告](SECURITY.md) · [Apache-2.0](LICENSE) · [第三方归属](NOTICE)

验证入口：`bash scripts/verify.sh workflow-docs|api-smoke|agent-api|ui-smoke|local-collect`（每次选一个 profile）。测试使用临时数据，模拟、真实模型与 Windows 验证分别记录。
