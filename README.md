# SoulCast

**活在真实时间里的专属语音伴侣系统**——脱离传统跑团/静态角色卡框架，结合真实时空感知、后台生活模拟引擎、显式情绪路由克隆语音（GPT-SoVITS v2Pro）与仿微信 Web/PWA 界面，让角色在真实世界的时间流中自然地“活着”并与你对话。

## 核心特性

- **真实时空感知**：自动注入当前时间、星期、对话间隔与 Open-Meteo 实时天气，告别 `*第二天*`。
- **后台生活模拟引擎**：定时生成连贯的每日生活碎片与当前状态，偶发触发主动搭话并通过企业微信/Apprise 推送提醒。
- **显式情绪路由克隆语音**：模型按角色情绪表输出隐藏情绪标签，后端剥离后透传至 `ha-wyoming-tts (10201)` 执行 11 档情绪路由，前端支持多气泡连发与顺序自动连播。
- **多角色严格隔离与热加载**：按 `character_id` 隔离消息、生活日志与记忆；修改 `characters/<id>.yaml`（含 `corrections` 动态纠偏层）无需重启即时生效。
- **SRT 人格蒸馏工作流**：通过 [PERSONA_DISTILLATION.md](PERSONA_DISTILLATION.md) 将单人杂谈录播字幕提炼为高活人感的角色配置。

## 技术栈

- **后端**：Python 3.11 / FastAPI / WebSocket / SQLite (`aiosqlite` + WAL + FTS5) / APScheduler / OpenAI SDK (DeepSeek)
- **前端**：Vue 3 / TypeScript / Vite / Tailwind CSS / PWA（生产环境由 FastAPI 单容器静态托管）
- **语音与推送**：GPT-SoVITS v2Pro（支持 `alltalk` 情绪路由与裸 `api_v2` 双模式）、企业微信 Webhook / Apprise

## 快速启动（Docker Compose）

1. 复制环境变量配置并填入你的 DeepSeek API Key、TTS 服务地址与企业微信 Webhook：

```bash
cp .env.example .env
```

2. 按需在 `characters/` 目录下配置角色 YAML（参考 [docs/CHARACTER_SCHEMA.md](docs/CHARACTER_SCHEMA.md)）。

3. 构建并启动容器：

```bash
docker compose up -d --build
```

访问 `http://<你的IP>:<APP_PORT>`（默认 `8000`，端口冲突可在 `.env` 修改 `APP_PORT`），手机浏览器可“添加到主屏幕”以 PWA 独立模式运行。

## 本地开发与测试

```bash
# 后端开发
.venv/bin/uvicorn backend.main:app --reload --port 8000

# 前端开发（自动代理 /api 与 /ws 到 8000）
cd frontend && npm run dev

# 运行后端自动化测试
.venv/bin/pytest -v
```

## 文档导航

| 文档 | 说明 |
| :--- | :--- |
| [AGENTS.md](AGENTS.md) | AI Agent 开发规范、代码约束与文档维护检查清单（DoD） |
| [docs/PRODUCT.md](docs/PRODUCT.md) | 产品定位、核心使用场景与功能边界（含明确不做什么） |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 当前系统真实架构、模块划分、数据模型与核心调用链 |
| [docs/CHARACTER_SCHEMA.md](docs/CHARACTER_SCHEMA.md) | `characters/<id>.yaml` 权威字段规范、热加载与情绪路由对齐 |
| [docs/ROADMAP.md](docs/ROADMAP.md) | 已完成里程碑、计划中功能与阶段目标 |
| [docs/BACKLOG.md](docs/BACKLOG.md) | 产品待办列表（长期功能蓄水池、提出原因与前置条件） |
| [docs/TECHNICAL_DEBT.md](docs/TECHNICAL_DEBT.md) | 已知技术债、初期有意妥协与后续清理计划 |
| [PERSONA_DISTILLATION.md](PERSONA_DISTILLATION.md) | 录播 `.srt` 字幕 → `persona.yaml` 的人格蒸馏指南 |
