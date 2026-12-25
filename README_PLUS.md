# Amadeus-L Enhanced Edition (Plus)

基于开源项目 **[cmh95209/Amadeus-L](https://github.com/cmh95209/Amadeus-L)**（**GNU AGPL-3.0**）的个人增强分支，面向 Windows 桌面端日常陪伴与轻办公场景，新增主动性闭环、记忆画像、轻量省内存运行与 UI 精修。

> **开源声明 & 版权提示**
> - 本项目严格延续上游 **GNU AGPL-3.0** 协议（见 [LICENSE](./LICENSE)），任何二次分发均须保留本协议并注明出处。
> - 《命运石之门 0》/ Amadeus / 牧濑红莉栖相关角色立绘、世界观及声音参考素材版权归原权利方所有；**本仓库不包含任何个人 API Key、聊天数据库、用户画像、本地 ASR 模型权重或第三方音频/立绘新增分发文件**。

> **快速上手**：Windows 用户直接看 **[plus_scripts/QUICKSTART_ZH.md](./plus_scripts/QUICKSTART_ZH.md)**（双击 `plus_scripts/Launch-Amadeus-Plus.vbs` 无黑框一键启动）。

---

## 核心增强功能

### 1. 主动性闭环（参考 Today / Muse）
- **未闭环事件追踪 (`backend/open_loops.py`)**：正则预筛（闲聊 0 token）+ 异步 LLM 提取聊天里“明天答辩 / 在调 bug / 熬夜”等未完成线索。
- **主动心跳引擎 (`backend/proactive_engine.py`)**：
  - 3 档节奏：`quiet`（≤2 次/天）/ `balanced`（≤3 次/天，默认）/ `clingy`（≤5 次/天）。
  - 夜间免打扰：`23:30–08:00`；连续忽略 2 次自动退避翻倍间隔。
  - **锚点优先**：优先追问到期未闭环事件 / 临期待办 / 特殊日子，不发空洞“在吗”。
  - **三级触达**：直接写回主对话 + 原生 Windows Toast（普通）/ 语音来电（高优）。
  - **主动草稿**：命中 `open_loop` 时只读扫描工作区目录并提前生成准备清单草稿到 `<workspace>/reports/`。
- **角色观察笔记 (`backend/observations.py`)**：每晚 21:00 后自动写下 1–2 句红莉栖第一人称观察笔记，并注入后续主动开口以保持情绪连续性。
- **LAB 本周观测周报 (`backend/weekly_report.py`)**：汇总画像、羁绊度、待办完成率、未闭环事件与观察笔记，导出 Markdown（周日 19:00 后自动生成）。
- **节日与纪念日彩蛋 (`backend/special_days.py`)**：内置平安夜 (`12-24`)、圣诞、跨年、元旦、情人节、红莉栖生日 (`07-25`) 等，并支持自定义添加。

### 2. 记忆、效率与工具整合
- **记忆档案 (`backend/user_profile.py` + `MemoryProfileDrawer.tsx`)**：可编辑「她眼中的我」、亲密度进度条、MD 导出、一键备份、Open Loops / 观察笔记 / 纪念日管理卡片。
- **受控工作区 Agent (`backend/workspace_agent.py`)**：支持在指定工作区（环境变量 `AMADEUS_WORKSPACE`，默认 `./workspace`）内读写文件、执行命令（`ask` / `auto` / `unrestricted` 三档权限）。
- **自然语言待办 (`backend/todo_manager.py`)**：对话中说“今晚九点半提醒我…”即可自动建待办并到点来电提醒。
- **B 站链接读取 (`backend/bilibili.py`)**、**本地 CPU ASR (`backend/local_asr.py`, `faster-whisper` 空闲 5 分钟自动卸载)**、**D-Mail 时间胶囊 (`backend/dmail.py`)**、**晨报与晚安复盘 (`backend/daily_briefing.py`)**、**看屏幕 / `Ctrl+V` / `Alt+Q` 读剪贴板 (`ScreenCaptureButton.tsx`)**。

### 3. 内存优化与桌面体验
- **静态资源直出**：Flask `5050` 直接托管 `frontend/dist`，去掉常驻的 `npm` / `vite preview` / `esbuild` 进程（省 ~200 MB+）。
- **轻量模式 (Eco)**：托盘右键一键释放 `9870` 记忆引擎与 `9880` 语音引擎（联动 `voice_watchdog.py` 暂停标志），仅留 `5050`（~140 MB）；随时可恢复完整模式。
- **线程收紧**：默认 `OPENBLAS/OMP/MKL_NUM_THREADS=2`、`TOKENIZERS_PARALLELISM=false`。
- **界面精修**：`α / β / S;G` 三条世界线配色、辉光管玻璃反光与投影、时段/节日氛围联动（`GET /amadeus_ambiance`）、底部统一紧凑 Dock、可折叠对话列表（`SidebarToggle.tsx`）、双色磨砂气泡与琥珀脉冲指示点。
- **Live2D 表情增强 (`ExpressiveOverlay.ts`)**：基于真实 `kurisu.moc3` 参数驱动微表情、眼神追随与思考/害羞动作。

---

## 环境变量说明

| 变量 | 说明 | 默认值 |
| :--- | :--- | :--- |
| `AMADEUS_WORKSPACE` | 工作区 Agent 与报告输出根目录 | `<project>/workspace` |
| `AMADEUS_ASR_MODEL` | 本地 CPU `faster-whisper` 模型规格 | `base` |
| `AMADEUS_ASR_IDLE_SECONDS` | ASR 空闲自动卸载秒数 | `300` |
| `AMADEUS_VOICE_IDLE_SECONDS` | GPT-SoVITS (`9880`) 空闲自动休眠秒数（`0` 关闭） | `900` |
| `CM_EMBED_BITS` | CharacterMemory (`9870`) 向量精度（`16` 更省内存） | `16` |
| `CM_IDLE_UNLOAD_SECONDS` | CharacterMemory (`9870`) 空闲自动卸载秒数（`0` 关闭） | `1200` |

## 一键环境自检

```powershell
.\plus_scripts\Check-Amadeus-Env.ps1
```

---

## 致谢

- 上游项目：[cmh95209/Amadeus-L](https://github.com/cmh95209/Amadeus-L)
- 协议：**GNU AGPL-3.0**
