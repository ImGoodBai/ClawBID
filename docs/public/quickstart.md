# 快速开始

> 以下步骤从[公开源码快照](https://github.com/ImGoodBai/ClawBID-preview-backup-20261202/tree/4b71f29b99be1251c1a54eca5aa8cd1ef637adeb)目录执行。

推荐 Python 3.12。首次源码启动不需要 Node.js；桌面开发和浏览器测试需要 Node.js 22.12 或更新版本。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Windows PowerShell 激活命令为 `.venv\Scripts\Activate.ps1`。浏览器打开 http://127.0.0.1:8000 。服务只绑定本机；请勿改成公网监听或直接放到反向代理后。

先进入设置，填入自己的 OpenAI 兼容 API 基础地址（一般以 `/v1` 结尾）、API Key、准确模型名，测试成功后保存。请求会发送到你配置的服务商。示例默认没有作者 Key 或共享付费服务。留空密钥保存会保留原密钥；勾选清除可删除。

无需付费试用界面时，在项目列表选择“模拟项目”。该流程使用明确标记的合成维护项目数据，不调用云模型，不代表真实模型质量。

运行 `python examples/generate_sample.py` 生成合成招标文件 `examples/synthetic-tender.docx`，可上传进行真实模型测试。示例不是客户标书。

停止服务按 Ctrl+C。默认项目数据库为当前目录 `aibid.db`，上传和导出在 `uploads/`，设置在 `config/config.json`。备份三者即可保留工作；不要把个人配置提交到公开仓库。可通过 `AIBID_USER_DATA_DIR` 指定独立数据目录。
