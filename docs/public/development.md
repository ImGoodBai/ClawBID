# 开发与桌面构建

> 以下步骤从[公开源码快照](https://github.com/ImGoodBai/ClawBID-preview-backup-20261202/tree/4b71f29b99be1251c1a54eca5aa8cd1ef637adeb)目录执行。

Python 3.12 为验证目标。`requirements.txt` 包含固定的直接运行依赖并通过约束固定公共传递依赖；`requirements-desktop.txt` 安装 PyWebView、PyInstaller、Windows COM 等可选桌面依赖。平台专属依赖遵循包自身平台标记，Windows 仍需真机验证。

```bash
python -m pip install -r requirements-desktop.txt
npm ci
npm run dev:linux
```

Electron 开发使用本机后端，先运行 `python app.py`。PyWebView 入口 `python appui.py` 复用相同后端应用。Windows 完整构建入口为 `tools/build-windows.ps1`，包装脚本为 `build-step1-backend.bat` 和 `build-step2-electron.bat`。构建前会复制脱敏配置；最终包还应执行候选扫描。不要打包作者配置、数据库或上传目录。

```bash
bash scripts/verify.sh workflow-docs
bash scripts/verify.sh api-smoke
bash scripts/verify.sh agent-api
bash scripts/verify.sh local-collect
```

`local-collect` 自动启动临时数据库/上传目录的隔离实例，归档 API、Agent 和浏览器结果。浏览器使用 Puppeteer 管理的 Chrome，`npm ci` 首次需下载；`ui-smoke` 单独运行需本地测试服务。新增回归位于 `tests/api/test_local_security.py`。

干净源码导出：`python scripts/export_opensource.py --output <不存在的目录>`。脚本基于白名单，仅允许公开文档、必要源码/资源、测试/构建材料，清理配置并扫描目录及ZIP，生成逐文件SHA256清单。不会携带 `.git`、私有mission、运行数据或旧受限分发文件。最终公发布前仍需用户验收和明确授权。

可选Mermaid图片导出需要当前版本Chromium，用户通过环境变量 `AIBID_MERMAID_CHROMIUM_PATH` 或本地配置 `mermaid.chromium.binary_path` 指定可信可执行文件。构建脚本不自动下载旧浏览器，也不把个人绝对路径写入分发配置。没有配置时，图表不嵌入，正文/表格仍可导出；请检查Word产物。
