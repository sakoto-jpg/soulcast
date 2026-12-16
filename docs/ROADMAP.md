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
- [ ] **信息源抓取适配器**：支持 B 站热门 / 指定 UP 主动态 / RSSHub 订阅拉取
- [ ] **按人设兴趣过滤**：直接读取角色 YAML 中的 `surfing_interests`（`like` / `dislike` / `share_style`），由 LLM 判定是否产生分享欲或吐槽欲
- [ ] **主动分享破冰**：复用现有 `ProactiveService`（`source="proactive_surf"`），自动写入聊天记录并触发 WebSocket / 企业微信提醒

### Phase 2：交互体验与记忆增强（按需推进）
- [ ] **历史消息上拉分页加载**：前端对接后端已有的 `GET /api/messages?before_id=...`
- [ ] **角色级语音与草稿体验优化**：详见 [docs/TECHNICAL_DEBT.md](TECHNICAL_DEBT.md)
- [ ] **长期记忆语义增强**：评估在 FTS5 之外是否引入轻量 Embedding 检索或显式“重要事实提取”
- [x] **兰音（`Reine`）多参考音频情绪路由接入**：支持 `refs/refs.json` 单情绪多参考音频随机抽样与 `whisper` 专属推理参数覆盖
