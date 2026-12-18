# SoulCast 系统架构（当前实现）

本文档描述 SoulCast **当前代码库已落地**的真实架构与数据流，随架构演进同步维护。

## 1. 整体架构

采用 **单容器单体模块化后端 + 静态托管 Vue 3 PWA 前端 + SQLite**，零外部中间件依赖。

```mermaid
flowchart LR
    U["Web / PWA 前端 (Vue 3 + SW)"] <-->|REST + WebSocket| API["FastAPI (backend/)"]
    API --> CS["ChatService"]
    API --> LS["LifeScheduler (随机间隔) / MemoryEngine"]
    LS --> LE["LifeEngine"]
    API --> RC["RuntimeConfig (全局设置 + 用户作息)"]
    RC --> DB[("SQLite WAL + FTS5")]
    CS --> PB["PromptBuilder (人设+时空+作息+生活+记忆+纠偏)"]
    CS --> LLM["LLMAdapter (DeepSeek / OpenAI 兼容)"]
    CS --> TTS["GPTSoVITSAdapter (alltalk 10201 / api_v2 9880)"]
    LE --> PRO["ProactiveService (静默/主动冷却/近期聊天冷却)"]
    PRO --> Notify["NotifyAdapter (企业微信 / Apprise)"]
    CS --> DB
    LE --> DB
    CL["CharacterLoader (mtime 热加载 + 在线保存)"] --> PB
    CL --> LE
    W["WeatherAdapter (Open-Meteo + 30m 缓存)"] --> PB
    W --> LE
```

## 2. 模块职责划分

| 目录 / 模块 | 职责 |
| :--- | :--- |
| `backend/main.py` | FastAPI 应用工厂、`lifespan` 依赖装配、随机生活调度器与每日记忆摘要任务、生产环境静态托管 `frontend/dist` |
| `backend/api/` | `routes.py` 提供 REST 接口（角色列表/配置读写、状态、历史消息、生活日志、记忆、运行时全局设置、语音开关与音频文件服务）；`ws.py` 管理活跃 WebSocket 连接与实时消息收发 |
| `backend/core/character_loader.py` | 加载与保存 `characters/*.yaml`，基于文件 `mtime` 自动热重载，并通过 Pydantic 校验 |
| `backend/core/runtime_config.py` | 运行时全局配置管理（持久化至 SQLite `app_state`，支持 LLM/TTS/推送/生活调度/冷却参数实时生效）与 `UserSchedule` 全局用户作息格式化 |
| `backend/core/memory_manager.py` | 统一记忆审核与分区召回守门人：校验来源归属（防止观众评论/其他回放账号/模拟生活混入 `self`）、保留时间与证据等级、多来源重复合并、冲突双向标记（`disputed`）、有效时间与 `supersede` 修正链，以及带预算的按 `scope` 分区召回（含克制型多来源画像召回） |
| `backend/core/memory_consolidator.py` | 保守只读型记忆整合判定器：仅针对候选题与相关旧记忆输出 `distinct` / `corroborate` / `conflict` / `supersede` 四选一结构化判定，不直接改写旧记忆正文，LLM 异常时安全降级为 `distinct` |
| `backend/core/prompt_builder.py` | 动态拼装 System Prompt（人设 + 情绪张力 + 实时时空/天气 + 用户作息提示 + 今日生活 + 近期 B 站见闻 + 分主体长期记忆 + `hard_rules` + `corrections` + 情绪标签要求）与历史上下文；解析 `||` 多气泡与 `[emotion]` 标签 |
| `backend/core/chat_service.py` | 编排用户对话：落库 → 拉取上下文 → LLM 回复 → 拆气泡逐条落库并推送 → 后台 `asyncio.create_task` 异步合成 TTS 并推送 `audio_ready` / `audio_failed` |
| `backend/core/proactive.py` | 统一主动消息出口（供 `LifeEngine` 及未来冲浪引擎共用）：校验静默时段、主动冷却与近期聊天冷却 → 落库 + WS 推送 + 异步 TTS + 无活跃客户端时企业微信提醒 |
| `backend/engines/` | `life_scheduler.py` 按角色独立随机调度生活任务；`life_engine.py` 结合天气、用户作息与近期 B 站见闻生成生活日志；`surf_scheduler.py` 按角色独立随机调度 B 站冲浪；`surf_engine.py` 拉取主号投稿/合集回放/动态及自搜切片并提炼见闻与主动分享；`memory_engine.py` 每日 `23:55` 提炼当天对话摘要存入 `memories` |
| `backend/adapters/` | 外部服务隔离层：`llm.py`、`tts_gptsovits.py`、`weather.py`、`notify.py`、`bilibili.py`（WBI 签名、Netscape `cookies.txt` 解析与 L1/L2/L3 三级内容提炼漏斗） |
| `backend/db/` | `database.py` 负责 SQLite WAL 初始化、FTS5 `trigram` 虚表与幂等列迁移；`repository.py` 封装全部 CRUD 与记忆检索 |
| `frontend/src/` | Vue 3 仿微信 PWA 界面：响应式桌面左侧联系人侧边栏（`ContactSidebar.vue`）与移动端自适应抽屉、网页端设置中心（`SettingsModal.vue`，含全局设置/用户作息/角色 YAML 在线编辑）、右侧动态与记忆治理抽屉（`LifeDrawer.vue` + `MemoryPanel.vue`，支持生活碎片、B 站冲浪及长期记忆查看/来源追溯/冲突裁决/手动纠偏）、Service Worker（`sw.js`）与多尺寸 PWA 图标、时间分割线、多气泡连发、语音条重试、`useAudioPlayer.ts` 顺序自动播放队列 |

## 3. 核心数据模型（SQLite）

数据库位于 `data/soulcast.db`，所有业务表均按 `character_id` 严格隔离：

- **`messages`**：聊天记录（`id`, `character_id`, `role`, `content`, `group_id`, `source`, `emotion`, `link_card`, `audio_path`, `audio_status`, `created_at`）。
- **`life_logs`**：每日生活轨迹（`id`, `character_id`, `log_date`, `time_label`, `mood`, `activity`, `content`, `weather_snapshot`, `created_at`）。
- **`surf_items`**：角色近期 B 站冲浪与回放见闻（`id`, `character_id`, `source_type`, `item_key`, `title`, `url`, `author`, `summary`, `shared`, `created_at`，按 `(character_id, item_key)` 唯一去重）。
- **`memories`** + **`memories_fts`** + **`memory_sources`**：长期记忆结构化记录、FTS5 `trigram` 全文索引（不支持 trigram 时自动降级为 `LIKE`）以及多来源证据追溯表（按 `memory_id` 关联每次提及的 `source_type`/`source_ref`/`evidence_level`/`excerpt`，支持重复记忆合并与来源追踪）。
- **`app_state`**：轻量 KV 状态表（存储 `tts_enabled`、`last_proactive_at:<character_id>` 等）。

## 4. 关键调用链

### 对话与端到端流式情绪路由 TTS 链路
1. 前端通过 WebSocket 发送 `{type: "send_message", content, character_id}`。
2. `ChatService` 并发获取天气、今日 `life_logs`、FTS5 相关记忆与最近 24 条消息，经 `PromptBuilder` 组装后调用 `LLMAdapter.chat_stream()`（`stream=True`）。
3. 流式输出每遇到 `||` 分隔符即刻拆出一条完整气泡，由 `split_emotion_bubbles` 剥离 `[emotion]` 标签并落库、立即通过 WebSocket 推送纯净 `clean_text` 到前端（不等待后续气泡生成完毕）。
4. 音频下发按角色 `tts.mode` 分路：
   - `mode: "alltalk"`（默认流式）：气泡落库时直接附带流式代理地址 `audio_url = "/api/audio/stream/{msg_id}"`。前端收到气泡即刻排队发起播放，后端 `GET /api/audio/stream/{msg_id}` 实时从 `ha-wyoming-tts:10201`（支持长句按逗号早切与单情绪多参考音频随机抽取）读取 MP3 chunk 边转发给浏览器起播、边落盘至 `data/audio/msg_{msg_id}.mp3` 缓存，后续回听直接命中本地缓存。
   - `mode: "gptsovits"`：后台异步请求裸 `api_v2.py` 的 `POST /tts` 落盘后推送 `audio_ready`。
5. 前端 `useAudioPlayer.ts` 在播放音频时通过 Web Audio API (`AnalyserNode`) 实时采样音量包络（`lipSyncVolume`）与当前情绪（`activeEmotion`），并通过 `onAudioFrame` 订阅钩子对外暴露，供后续 VRM 3D 口型（LipSync）与面部表情同步直接复用。

## 5. 部署架构

- **单容器部署**：`Dockerfile` 使用多阶段构建（`node:20-alpine` 编译前端 → `python:3.11-slim` 运行 Uvicorn 并托管 `frontend/dist`）。
- **持久化挂载**：`./data:/app/data`（数据库与音频缓存）、`./characters:/app/characters`（热加载角色配置）。
- **宿主机互通**：`docker-compose.yml` 配置 `host.docker.internal:host-gateway`，支持容器访问宿主机或同局域网的 GPT-SoVITS / Wyoming TTS 服务。
