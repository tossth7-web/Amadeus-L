# Changelog

All notable changes in the **Amadeus-L Plus (`plus-enhanced`)** fork are documented here.
Base upstream: [`cmh95209/Amadeus-L`](https://github.com/cmh95209/Amadeus-L) (**GNU AGPL-3.0**).

## v3.6.0-plus.1 (2026-12-25)

### Added
- **GPT-SoVITS (`9880`) 空闲自动休眠与按需唤醒**：默认空闲 15 分钟（`AMADEUS_VOICE_IDLE_SECONDS=900`）自动释放内存与显存；下次发语音/来电自动唤醒，且不覆盖手动 Eco 模式。
- **CharacterMemory (`9870`) 轻量化与空闲自动卸载**：默认启用 `CM_EMBED_BITS=16`（立省约 1.2 GB 内存）与 20 分钟空闲自动卸载（`CM_IDLE_UNLOAD_SECONDS=1200`），保留轻量化 HTTP 端口监听并在下次召回/向量请求时按需唤醒。
- **一键环境自检脚本 (`plus_scripts/Check-Amadeus-Env.ps1`)**：自动检查 Python、Node、`frontend/dist`、GPT-SoVITS、记忆引擎、FFmpeg、API 配置及端口状态（不输出任何密钥）。
- **开源社区支持**：新增 `CHANGELOG.md`、`.github/ISSUE_TEMPLATE/`（Bug 反馈与功能建议模板）及 `docs/media/` 演示素材。
- **便携启动脚本 (`plus_scripts/`) 与中文指南 (`plus_scripts/QUICKSTART_ZH.md`)**：零硬编码路径，双击 `Launch-Amadeus-Plus.vbs` 无黑框一键启动。
- **主动性闭环（参考 Today / Muse）**：`open_loops.py`、`proactive_engine.py`、`observations.py`、`weekly_report.py`、`special_days.py`（支持平安夜/圣诞/跨年/元旦/情人节/红莉栖生日及自定义日期）。
- **主动短句语音播报**：新增 `POST /amadeus_tts_speak`，前端窗口可见时自动播报主动消息。

### Fixed
- 修复特殊日子（如圣诞节 `12-25`）来电提醒未按预期弹窗响铃的问题（改为 `tier="call"`、绕过冷却与每日上限、启动 15 秒轮询 `GET /amadeus_special_days/due?mark=1`）。
- 调整左上角辉光管位置到顶部栏，避免遮挡 Live2D 角色头部。
- 放大对话气泡底部 `重播 / 编辑 / 删除 / 重新生成` 按钮至 `13px`，改善可读性。
- 将底部 Dock 的 `backdrop-filter` 移至伪元素，修复 `position: fixed` 抽屉定位问题。
- 改写公开发布分支提交邮箱为 GitHub `noreply` 隐私邮箱。

### Changed
- 后端 `api.py` 直接托管 `frontend/dist`，移除常驻的 `npm` / `vite preview` 进程。
- `local_asr.py`（CPU `faster-whisper`）默认空闲 5 分钟自动卸载。
- 全面清理硬编码本地路径与个人标识，工作区默认回退为 `./workspace`（可用 `AMADEUS_WORKSPACE` 覆盖）。
