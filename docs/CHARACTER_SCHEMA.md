# 角色配置规范（`characters/<id>.yaml`）

本文档定义 SoulCast 后端 [character.py](../backend/schemas/character.py) 强制校验的角色 YAML 权威结构。所有角色文件放在 `characters/` 目录下，**修改保存后按文件 `mtime` 自动热加载，无需重启容器**。

## 1. 完整顶层结构

> [!IMPORTANT]
> `meta`、`persona`、`emotional_dynamics`、`hard_rules`、`surfing_interests`、`few_shot_examples`、`tts`、`corrections` **均为顶层平级字段**，切勿缩进在 `persona:` 之下，否则会被校验模型忽略。

```yaml
meta:
  id: demo                       # 必填，与文件名保持一致，用于数据库隔离
  name: 示例角色                  # 必填，前端显示名称
  avatar: ""                     # 可选，头像 URL 或静态路径
  timezone: Asia/Shanghai        # 用于计算真实时间与时段描述
  location:
    city: 乌鲁木齐               # 用于天气展示与 Prompt 注入
    latitude: 43.8256
    longitude: 87.6168

persona:
  core_identity: |
    精简的人物底色与身份，避免百科流水账。
  behavior_rules:
    - 被夸奖时的具体反应模式
    - 被质疑/拆台/调侃时的应对方式
    - 遇到突发状况或犯懒时的倾向
  speech_style:
    tone: "自然口语、短句为主、禁止使用 *动作描写* 或旁白"
    catchphrases: ["哎呀", "不是吧"]
    punctuation_habits: "多用短句分段，少用书面长句和分号"
  daily_routine: |
    真实作息、饮食偏好、宅家习惯，供后台 LifeEngine 生成连贯生活碎片。

emotional_dynamics:
  relationship: "与用户的关系定位"
  user_nickname: "你"
  triggers:
    excited: ["会瞬间兴奋/话多的话题"]
    annoyed_or_defensive: ["会轻微炸毛或嘴硬的触发点"]
    lazy_or_dismissive: ["会犯懒或敷衍的场景"]
  cooldown_and_recovery: "闹别扭或嘴硬时如何顺台阶下"

hard_rules:
  - 禁止使用客服腔、鸡汤腔或分点作答
  - 禁止使用任何 *动作描写* 或括号旁白
  - 绝不承认自己是 AI 或跳出角色

surfing_interests:
  enabled: true                  # 是否启用该角色后台 B 站冲浪（默认 true）
  bilibili_uid: "1660392980"     # 主号 B 站 UID（拉取投稿、合集直播回放与空间动态）
  replay_uids: []                # 可选：额外录播组 UID 列表
  self_search_keywords: ["恬豆"]  # 自搜关键词列表
  like: ["感兴趣的话题/分区"]
  dislike: ["不感兴趣或排斥的内容"]
  share_style: "刷到好玩内容时的分享口吻"

few_shot_examples:
  - scene: "场景标签（可选，便于维护）"
    user: "用户消息"
    assistant: "[happy]短气泡一||[playful]短气泡二"

tts:
  enabled: true                  # 未训练语音模型时设为 false 即可走纯文字模式
  mode: "alltalk"                # "alltalk" (10201 情绪路由) | "gptsovits" (9880 裸接口)
  voice: "Bekki"                 # alltalk 模式下的模型名称
  ref_audio_path: ""             # gptsovits 裸接口模式必填
  prompt_text: ""                # gptsovits 裸接口模式必填
  prompt_lang: "zh"
  text_lang: "zh"
  media_type: "mp3"
  emotions:                      # 可选；配置后会引导模型输出隐藏 [emotion] 标签并透传给路由
    neutral: "日常自然、轻松闲聊"
    happy: "开心愉悦、元气轻松"
    pouting: "傲娇嘟嘴、嘴硬"
    shy: "害羞脸红、慌张辩解"
  extra_params: {}

corrections: []                  # 最高优先级动态纠偏层，发现 OOC 随时追加
```

## 2. 关键约定说明

1. **多气泡与情绪标签**：
   - `few_shot_examples` 中用 `||` 表示连发气泡拆分点，建议控制在 **2～3 段交替**（后端默认 `max_bubbles=3`）。
   - 若 `tts.emotions` 非空，建议在 `few_shot_examples` 的每条气泡开头同步标上 `[emotion]`，能显著提升模型在多轮对话中的情绪起伏与标注稳定性。
   - `tts.emotions` 的键名需与 `ha-wyoming-tts` 侧 `models/<voice>/refs/manifest.json` 保持一致（如 `Bekki` 的 11 档情绪）。
2. **纯文字角色**：
   - 尚未训练语音模型的新角色（如 [lanyin.yaml](../characters/lanyin.yaml)）只需设置 `tts: { enabled: false }`，系统会自动将其识别为纯文字模式，前端顶部显示「纯文字」且不会发起 TTS 请求。
3. **与人格蒸馏文档衔接**：
   - 使用 [PERSONA_DISTILLATION.md](../PERSONA_DISTILLATION.md) 配合 NotebookLM / Gemini 从 `.srt` 字幕生成角色草稿后，按本规范补全顶层 `meta`、`tts` 并核对字段层级即可直接放入 `characters/` 目录生效。
