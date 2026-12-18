# SoulCast 技术债与初期妥协清单

项目初期遵循 KISS 原则做出了一些有意的简化与妥协。本文档集中记录这些已知项，避免临时方案在不知不觉中固化为永久隐患。

## 活跃条目

| ID | 模块 | 现状与原因 | 影响 | 计划处理时机 |
| :--- | :--- | :--- | :--- | :--- |
| TD-01 | `backend` / `frontend` | `tts_enabled` 目前存在 `app_state` 中作为**全局语音开关**，而非按 `character_id` 独立控制 | 多个均配了语音的角色无法分别开关语音（纯文字角色不受影响） | 接入第 2 个带语音的角色时改为 `tts_enabled:<character_id>` |
| TD-02 | `frontend` (`InputBar.vue` / `useAudioPlayer.ts`) | 切换角色时，输入框未发送的草稿不会按角色保存；正在播放的语音条不会自动停止 | 轻微交互瑕疵，不影响任何对话上下文隔离 | Phase 2 前端体验打磨时一并优化 |
| TD-03 | `frontend` (`App.vue`) | 首次加载固定拉取最近 60 条消息，尚未实现上拉加载更早历史（后端已支持 `before_id`） | 聊天记录超过 60 条后前端暂无法翻看更早记录 | Phase 2 优先补齐 |
| TD-04 | `backend/db` (`repository.py`) | 长期记忆采用 SQLite FTS5 `trigram` + `LIKE` 关键词召回，无语义向量检索 | 跨词同义表达（如“烤串” vs “烧烤”）可能漏召回 | 当对话积累数月、记忆条数超过数百条时再评估是否引入轻量向量检索 |
| TD-05 | 跨仓库依赖 (`ha-wyoming-tts`) | 显式情绪透传依赖在 `/root/Speech-based_reasoning/deploy/wyoming-tts/server.py` 中新增的 `emotion` query 参数支持 | 若下游重建或还原该文件，情绪路由会静默降级为关键词/标点自动推断，但不影响可用性 | 保持该改动已纳入 `Speech-based_reasoning` 仓库版本管理 |
| TD-07 | `backend/db` (`repository.py`) | `attach_memory_source()` 当前按 `(source_type, source_ref)` 计数并固定微调置信度，尚未对同场直播的不同转载切片做来源独立性分组 | 同场直播若被多个切片反复转载，可能导致单条记忆的 `source_count` 与置信度略偏高 | 后续 M3-B/M3-C 演进或冲浪规模扩大时引入底层素材分组标识 |
| TD-08 | `backend/api` & `frontend` (`MemoryPanel.vue`) | 手动录入记忆当前复用 `evidence_level="direct_statement"`；前端记忆列表固定拉取最近 150 条并在本地过滤搜索，未接入分页与后端 `q` 检索 | 人工录入与角色原话的证据语义尚未细分；单角色记忆超过 150 条后旧记录需分页才能检索 | 记忆条数增长至数百条或进入 M3-C 时补充 `manual_verified` 证据类型与游标分页/服务端搜索 |

## 已关闭条目

- **TD-06（已关闭）**：已将 [PERSONA_DISTILLATION.md](../PERSONA_DISTILLATION.md) 的 YAML 模板与 [docs/CHARACTER_SCHEMA.md](CHARACTER_SCHEMA.md) 完全对齐（顶层平级字段、`emotional_dynamics` 键名、2～3 段气泡节奏与 `tts` 占位）。
