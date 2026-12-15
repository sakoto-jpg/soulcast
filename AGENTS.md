# AGENTS.md — SoulCast AI 开发规范

本文档记录长期有效的开发约束、代码地图与文档同步规范，供所有 AI Agent 在跨会话或新分支协作时遵循。

## 1. 核心开发原则

- **KISS 优先**：保持单容器、单进程异步后端 + SQLite，不引入 Redis、Celery、重型向量库等非必要中间件。
- **事实为本**：改动前先读相关代码与文档；文档只描述真实实现，不把未落地的设想混进 `ARCHITECTURE.md`。
- **严防密钥泄露**：`.env`、`data/`、`.venv/` 严禁入库；提交前须确认 `.gitignore` 生效。
- **容器命令**：统一使用 `docker compose`（而非已废弃的 `docker-compose`）。

## 2. 项目目录地图

```text
soulcast/
├── backend/
│   ├── main.py                  # FastAPI 入口、lifespan 装配、调度器与 SPA 静态托管
│   ├── config.py                # pydantic-settings 环境变量配置
│   ├── api/                     # routes.py (REST) + ws.py (WebSocket 连接管理)
│   ├── core/                    # character_loader.py, runtime_config.py, prompt_builder.py, chat_service.py, proactive.py
│   ├── engines/                 # life_scheduler.py (随机调度), life_engine.py (生活模拟), memory_engine.py (每日摘要)
│   ├── adapters/                # llm.py, tts_gptsovits.py, weather.py, notify.py
│   ├── db/                      # database.py (SQLite + FTS5 + 平滑迁移), repository.py
│   ├── schemas/                 # character.py (YAML 校验), models.py (API 模型)
│   └── tests/                   # pytest 自动化测试
├── frontend/                    # Vue 3 + TS + Tailwind + PWA (public/sw.js, src/components/, src/composables/)
├── characters/                  # 角色 YAML（基于 mtime 热加载，严禁在代码中硬编码人设）
└── docs/                        # 项目核心文档（PRODUCT, ARCHITECTURE, CHARACTER_SCHEMA, ROADMAP, BACKLOG, TECHNICAL_DEBT）
```

## 3. 关键模块修改约束

1. **多角色隔离**：所有数据库查询、记忆检索、主动消息冷却与前端 WebSocket 渲染必须严格按 `character_id` 隔离，禁止跨角色上下文污染。
2. **角色 YAML Schema**：修改 `backend/schemas/character.py` 时，必须同步更新 `docs/CHARACTER_SCHEMA.md`，并保持对已有 `characters/*.yaml` 的向后兼容。
3. **隐藏情绪标签**：`[emotion]` 标签仅用于 LLM → 后端 → TTS 路由，存入 `messages.content` 和推送给前端的文本必须彻底剥离标签。
4. **数据库演进**：修改表结构时需在 `backend/db/database.py` 中提供幂等的 `PRAGMA table_info` + `ALTER TABLE` 平滑迁移，确保不破坏现有 `data/soulcast.db`。
5. **外部服务降级**：天气、TTS、推送等外部依赖失败不得阻塞核心文字聊天。

## 4. 常用开发与验证命令

```bash
# 运行后端测试（改动后端逻辑后必跑）
.venv/bin/pytest -v

# 前端类型检查与生产构建（改动前端后必跑）
cd frontend && npm run build

# 容器构建与启动
docker compose up -d --build
```

## 5. 产品待办管理（Backlog 规范）

- 开发过程中发现有价值但不属于当前任务范围的功能想法，应建议记录到 `docs/BACKLOG.md`，不得擅自纳入当前开发计划。
- 新增待办条目需包含**功能描述、提出原因、前置条件、预期价值**与当前状态（`Idea` / `Planned` / `Ready` / `Blocked` / `In Progress` / `Done` / `On Hold` / `Won't Do`）。
- 准备实现新功能前，先检查 `docs/BACKLOG.md` 是否已有相似条目；正式进入开发计划时，同步更新 `docs/ROADMAP.md`。
- 已完成或决定不做的条目应更新状态并保留原因，不得无故删除历史记录。

## 6. 文档维护规范（Definition of Done）

每次完成一个功能或重构任务后，须检查以下清单并同步更新受影响的文档：

- [ ] 相关自动化测试（`pytest`）与前端构建（`npm run build`）全部通过
- [ ] 是否改变了模块结构、数据流或表结构 → 更新 `docs/ARCHITECTURE.md`
- [ ] 是否改变了角色 YAML 字段或情绪表 → 更新 `docs/CHARACTER_SCHEMA.md`
- [ ] 是否改变了产品边界、完成了路线图条目或流转了待办状态 → 更新 `docs/PRODUCT.md` / `docs/ROADMAP.md` / `docs/BACKLOG.md`
- [ ] 是否引入新的临时妥协或关闭了旧技术债 → 更新 `docs/TECHNICAL_DEBT.md`
- [ ] 是否改变了部署方式、环境变量或常用命令 → 更新 `README.md` / `AGENTS.md` / `.env.example`

> **文档生命周期约定**：持续性文档（`README` / `PRODUCT` / `ARCHITECTURE` / `CHARACTER_SCHEMA` / `AGENTS`）始终只保留当前真实状态，不堆砌历史流水账；阶段性计划完成后归档或清理；技术债解决后及时从 `TECHNICAL_DEBT.md` 标记关闭。
