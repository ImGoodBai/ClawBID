# 常见问题

## 它是什么？

开源 AI 标书生成工作台，用于招标文件解析、技术要求/评分整理、多级大纲、分章或全文草稿与可编辑 Word 交付。人和外部 AI Agent 操作同一项目。

## 开源免费意味着没有费用吗？可商用吗？

已公开的 ClawBID 预览源码按 Apache-2.0 授权，可按许可商用和修改，保留相关声明；第三方遵守 [NOTICE](https://github.com/ImGoodBai/ClawBID-preview-backup-20261202/blob/4b71f29b99be1251c1a54eca5aa8cd1ef637adeb/NOTICE)。不包含作者托管模型额度。模型API、外部Agent、硬件与部署可能产生费用，由用户承担。许可不是投标法律或合规保证。

## 必须填模型 Key 吗？

GUI的模型生成与 Engine mode 需要配置OpenAI兼容服务；“模拟项目”免费演示界面，不调用云模型。Workspace mode 使用外部Agent自己的AI写回，无需应用内Key。

## 支持哪些模型和 Agent？

支持配置兼容API的地址、Key、模型名。并不表示所有服务商或模型已验。具体Claude/Codex/OpenClaw等客户端也未逐一验证；可依照运行时OpenAPI和Skill集成。[兼容状态](compatibility.md)区分代码入口与实测。

## Agent 与 GUI 会产生两份文稿吗？

共用同一应用的项目、要求、大纲与章节，人工可在GUI中查看编辑。Agent以稳定section_id定位、revision检测冲突。GUI实际编辑推进已有revision，Agent接手仍须重读内容并协调写入时间；不是多人实时协同编辑。GUI内容保存会刷新已有最终稿，未编译项目仍应先校验与编译。

## 能连接企业知识库和联网吗？

应用不内置知识库或联网搜索。外部Agent可使用自己的检索、企业工具与模型，把整理成果写回Workspace；外部工具的安全和兼容由集成者验证。

## 扫描 PDF、旧 DOC、Excel 能用吗？

文本型PDF和DOCX有文本解析；扫描件无内置OCR。旧DOC依赖Windows Word COM，建议先转DOCX。未将Excel列为本版支持输入。复杂表格/版面需核对解析结果。

## Word 能编辑吗？有图表吗？

标题、表格、中文正文可编辑；有封面、目录域、页码和页面配置，目录域可能需在Word更新。图表入Word需桌面Mermaid服务与可信当前Chromium；纯Web没有这些条件时不能嵌入。复杂排版/字体跨Word版本可能有差异。[下载合成实物](../assets/readme/synthetic-bid-sample.docx?raw=true)。

## 能保证写完就能投标、中标吗？

不能。生成的是辅助草稿。资质、人员、价格、时效、数据、承诺和合规性需专业人工审核；结构validate不等于事实核验、查重或废标审查。没有未经实测的效率/长文数字承诺。

## 数据一定不出本机吗？

项目文件和数据库默认在本机。使用云模型时，相关内容发送到所配置服务商；外部Agent也有自己的数据路径。默认仅个人本机使用，不直接公网部署。见[隐私安全](privacy.md)。

## 哪些平台已经验证？有安装包吗？

macOS本机合成GUI/API/Word流程已验；真实云模型端到端效果、Windows真机待验。提供本地Web和桌面源码，没有经验证安装包。Linux/其他客户端需自行适配验证。

## 为什么有 GoodAI、AIBid、ClawBID 多个名字？

源自2025年的GoodAI公开项目，后续经历AIBid工作流演进，ClawBID强调人与Agent共用项目。主仓保留旧公开历史；旧版本数字、截图和能力不自动成为本版实测。当前新PR稿仍在本地审阅。
