# SoulCast 产品开发路线图（Roadmap）

本路线图追踪项目阶段目标与功能状态。已完成功能保留用于进度追溯，未来计划随实际使用体验动态调整。

## 已完成

### Phase 1：SoulCast 本体 MVP & 核心体验
- [x] **核心对话与真实时空注入**：对接 DeepSeek（OpenAI 兼容接口），注入当前时间、星期、对话间隔与 Open-Meteo 实时天气，支持纯口语 1～3 条短气泡连发
- [x] **后台生活模拟引擎与随机调度（LifeEngine & LifeScheduler）**：按角色独立在随机时间区间内生成连贯的每日生活碎片与状态，支持静默时段、主动冷却与近期聊天冷却防打扰，偶发触发主动搭话
- [x] **运行时设置中心与全局用户作息感知**：网页端可直接修改 LLM/TTS/推送/调度参数、在线编辑保存角色 YAML（免重启生效），并支持配置用户起床/三餐/就寝作息注入对话与生活引擎
- [x] **轻量长期记忆（MemoryEngine）**：每日对话摘要 + SQLite FTS5 `trigram` 关键词检索
- [x] **GPT-SoVITS v2Pro 与显式情绪路由 TTS**：支持裸 `api_v2 (9880)` 与 `ha-wyoming-tts (10201)` 双模式；模型输出隐藏 `[emotion]` 标签并透传给 11 档情绪路由，前端自动顺序连播
- [x] **企业微信 / Apprise 主动提醒通道**：前端离线或手动测试时自动将角色主动搭话推送到手机
- [x] **仿微信响应式 Web/PWA 界面与多角色切换**：桌面端左侧常驻联系人侧边栏 + 移动端完整 PWA（Service Worker 与多尺寸图标），多角色 `character_id` 严格隔离、未读红点与纯文字角色识别、时间分割线、语音条重试与「今日动态」抽屉
- [x] **标准化角色 YAML 与热加载**：内置 `hard_rules`、`emotional_dynamics`、`surfing_interests`、`corrections` 动态纠偏层，改文件免重启生效
- [x] **SRT 人格蒸馏工作流**：沉淀为 [PERSONA_DISTILLATION.md](../PERSONA_DISTILLATION.md)，配合 Gemini / NotebookLM 将录播字幕高效提炼为高活人感角色配置（已完成 `lanyin.yaml` 验证）
- [x] **单容器 Docker 部署与自动化测试**：多阶段 `Dockerfile` + `docker compose` 一键启动，`pytest` 核心链路测试全绿

---

## 计划中

### Phase 1.5：自主冲浪引擎（Surf Engine）
- [x] **B 站适配器与三级轻量化提炼漏斗（BilibiliAdapter）**：支持 WBI 动态签名与 `Get cookies.txt LOCALLY` 格式 Cookie 自动解析；抓取主号投稿、合集直播回放、空间动态及关键词自搜，按 L1（官方 AI 总结）→ L2（官方字幕抽样）→ L3（简介+热门评论）降级提炼
- [x] **按角色严格隔离的兴趣过滤与静默见闻沉淀（SurfEngine & SurfScheduler）**：直接读取角色 YAML 中的 `surfing_interests`（`bilibili_uid` / `self_search_keywords` / `like` / `dislike` / `share_style`），独立随机调度并静默写入 `surf_items` 注入日常对话与生活引擎
- [x] **主动分享破冰与轻量标题卡片**：复用 `ProactiveService`（`source="proactive_surf"` + `link_card`），前端渲染仿微信轻量 B 站卡片、动态抽屉新增「B站冲浪」页签、设置中心支持 Cookie 测试与单角色 UID/自搜词管理

### Phase 2：交互体验与记忆增强（按需推进）
- [ ] **历史消息上拉分页加载**：前端对接后端已有的 `GET /api/messages?before_id=...`
- [ ] **角色级语音与草稿体验优化**：详见 [docs/TECHNICAL_DEBT.md](TECHNICAL_DEBT.md)
- [x] **Memory & Identity System（多主体长期记忆基础架构 M0–M3-A）**：已完成结构化记忆数据模型与幂等迁移（M0）、统一审校器 `MemoryManager` 与 B 站 Self Memory 接入（M1）、对话记忆分类提取与分主体召回注入（M2），以及多来源证据表 `memory_sources`、重复合并、保守冲突标记（`disputed`）、有效时间与 `GET /api/memories/{id}/sources`（M3-A）。实施规格见 [MEMORY_ARCHITECTURE.md](MEMORY_ARCHITECTURE.md)
- [ ] **记忆管理界面与手动纠偏（M3-B）**：详见 [docs/BACKLOG.md](BACKLOG.md) BL-003
- [ ] **纵向自我认知与自我变化回顾（M3-C）**：待 M3-B 治理能力完善后再推进，详见 [docs/BACKLOG.md](BACKLOG.md) BL-008
- [ ] **语义检索增强**：评估在 FTS5 之外是否确有必要引入轻量 Embedding 检索；不把独立向量数据库作为第一阶段前置条件
- [x] **兰音（`Reine`）多参考音频情绪路由接入**：支持 `refs/refs.json` 单情绪多参考音频随机抽样与 `whisper` 专属推理参数覆盖
