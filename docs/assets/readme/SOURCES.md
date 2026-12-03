# README v4素材来源与处理


## 历史公开界面

- `historical-goodai-workspace-1.png`、`historical-goodai-workspace-2.png`：对应原图裁剪框 `(20,187,1470,原图高度)`，裁去窗口、旧导航和未经当前版验证的“50万字”口号。未修改UI、正文、数据或品牌，不将历史界面冒充ClawBID新版。
- 图1展示多级章节与充实正文；图2展示导出设置和封面预览，不是Word成品。图中历史章数/字数/图表数量是历史演示界面状态，不作为当前版本性能、图表完整性或真实模型质量结论。

## 当前源码合成流程

以下复制自上一轮已经独立验证的合成演示资产，原文件不改：

- `section-edit.png`、`workspace.png`：合成设备维护项目真实界面裁剪，对应已选章节编辑与导出。未选章节空正文的generation截图不纳入本次素材。
- `synthetic-bid-sample.docx`：当前源码模拟流程实际导出的8页Word；`word-preview.png`、`word-cover.png`为其第4页与封面渲染。证明结构/格式与编辑能力，不证明云模型写作质量。
- `workspace-agent-to-gui.png`、`workspace-gui-human-review.png`、`workspace-gui-word-export.png`：隔离临时项目的实际浏览器接力证据。
- `workspace-human-reviewed.docx`与`workspace-handoff-evidence.json`：HTTP Workspace写入→GUI人工保存→直接Word下载的实物与脱敏PASS摘要。无应用模型Key/无云调用；测试驱动协议演示，非具体Agent客户端实测。

没有使用设置Token页面、失败debug图、真实客户材料或改造的虚构界面。所有PNG保持真实内容，仅做记录的边缘裁剪。

## 历史Word实际导出

- `historical-project-sample.docx`：原项目存档的2026年8月历史演示实际导出。SHA-256 `abbca268b5944473b15644305f8a4f756798dd46b32425834ea9b375265285c9`。不作为当前版模型或导出验收。原文件保留历史内容及部分章节编号瑕疵，仍需审校。
- `historical-word-page-37.png`：对应上述DOCX经字体环境修正后的渲染中第37页，保持原内容，等比缩宽1100px；不改正文、图表或编号。

## 历史原项目大纲

- `historical-outline.png`：原图单一矩形裁剪 `(35,350,1605,1000)`，保留实际多级标题、章节说明及编辑按钮，未拼接、改写UI或内容。


## 原版操作录屏

`goodai-demo.mp4` 取自飞书中 GoodAI 的完整教程，选取原片 1:54–2:01、2:22–2:31、2:42–2:48 三段，裁出操作区域，静音合并为 22 秒。分别展示章节工作区、格式化预览和在 WPS 中翻阅导出的文档。封面 `goodai-demo-cover.jpg` 取自节选第 2 秒。[飞书原教程](https://100agents.feishu.cn/wiki/AgXAwYMTSi4kJ6kASV7cv4CFnfd?fromScene=spaceOverview)


## 现版 Workspace 接力录屏

`workspace-handoff.mp4` 使用园区设备维护合成项目。开头整理本次 Workspace API 的真实请求和状态码。中段录制 ClawBID 界面中的章节复核、保存与 Word 导出操作。结尾展示同次下载的 DOCX 渲染页及其中的新增句子。

`clawbid-workspace-reviewed.docx` 为界面直接导出的文件。`workspace-demo-reviewed-gui.png` 为保存后的界面。`workspace-demo-result.json` 记录请求状态、章节版本与 DOCX 校验值。应用内模型引擎处于关闭状态。

## 园区维护评分预览

`scoring-to-word.mp4` 取自本地浏览器实录。`scoring-responses.png` 和 `scoring-workspace-reviewed.png` 来自同次运行。`park-maintenance-reviewed.docx` 是通过工作台直接下载的文件。三张页面图取自其 LibreOffice 渲染，目录页保留原件中的更新提示。`workspace-word-hero.png` 并排展示巡检章节与 Word 正文局部，绿色框为后加的标注。

`scoring-demo-result.json` 记录三条合成评分、工作台保存结果和版本回读。演示期间关闭应用内模型引擎。 [公开源码与样例](https://github.com/ImGoodBai/ClawBID/tree/3be41e54d5c4689fb7b6b9724192c274d9589e50)
