# Changelog

All notable changes in the **Amadeus-L Plus (`plus-enhanced`)** fork are documented here.
Base upstream: [`cmh95209/Amadeus-L`](https://github.com/cmh95209/Amadeus-L) (**GNU AGPL-3.0**).

## v3.6.0-plus.2 (2026-12-26)

### Added
- **世界线切换「时空跃迁」过场动画 & 原创冷冽合成音效**：切换 `α / β / S;G` 时辉光管高速滚屏、CRT 扫描线微闪，并配有原创 Web Audio 合成音效（CRT 变压器低鸣 + 机械继电器咔哒 + 反向吸气感 + 冰冷 FM 玻璃泛音上挑与冷混响尾音）；同时支持用户本地自备 `frontend/public/sfx/worldline_shift.mp3/.wav`（已加入 `.gitignore`）。
- **说话声波律动 / 呼吸光环 (`Speaking Visualizer`)**：自动监听页面 `<audio>` 播放，红莉栖开口时舞台背后浮现柔和呼吸光环，左下角显示 5 柱声波条。
- **学习 / 番茄钟「陪跑安静模式」 + 专注统计**：启动专注后弱化聊天干扰并弹出顶部极简倒计时条；新增 `POST /amadeus_focus/log` 与 `GET /amadeus_focus/stats`（写入已忽略的 `backend/data/focus_log.json`）。
- **LAB 观测时间轴回忆卡片**：新增只读聚合接口 `GET /amadeus_timeline`，在「记忆档案」抽屉展示陪伴天数、羁绊值、本周专注时长与竖向里程碑时间轴。
- **可扩展主题皮肤与文档 (`docs/THEMING_ZH.md`)**：辉光管菜单新增 `Lab 琥珀 / 冰蓝 / 纸感` 3 套内置主题一键切换。
- **情绪联动语音参数 (`backend/tts.py`)**：根据红莉栖当前心情（`feelings.py`）与深夜时段微调 GPT-SoVITS 的 `speed_factor` (`0.90–1.10`) 与 `temperature` (`0.58–0.82`)，可用 `AMADEUS_MOOD_VOICE=0` 关闭。

### Changed
- **桌角迷你挂件模式 (`body.am-mini-mode`) 精修**：全屏 Live2D 角色 + 居中紧凑辉光管 + 底部半透明台词与极简输入浮窗，适合常驻桌面角落陪伴。
- **抽屉、辉光管与弹窗滑入/滑出动画**：`MemoryProfileDrawer`、`WorkspaceAgentDrawer` 与辉光管菜单补齐平滑滑入/滑出、卡片错峰入场及设置弹窗浮入动画（支持 `prefers-reduced-motion`）。
- **纯 CSS 全套质感轻精修**：统一滚动条、设置弹窗卡片、右侧抽屉磨砂深度、顶栏工具按钮、输入框按钮与空状态层级。

### Fixed
- 修复 `联网开` 时 `_pretend_lookup_net` 重写提示导致模型漏答正文、输出“不是搜出来的”免责声明的问题。
- 修复顶栏辉光管与底部 Dock 的 `z-index` 遮挡设置弹窗的问题。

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
