import asyncio
import os
from pathlib import Path
import time
import pytest
from fastapi.testclient import TestClient
from backend.adapters.tts_gptsovits import clean_text_for_tts
from backend.config import Settings
from backend.core.character_loader import CharacterLoader
from backend.core.chat_service import ChatService
from backend.core.proactive import ProactiveService
from backend.core.prompt_builder import build_chat_messages, get_now, split_bubbles, split_emotion_bubbles
from backend.db.database import Database
from backend.db.repository import Repository
from backend.engines.life_engine import LifeEngine
from backend.main import create_app

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CHARACTERS_DIR = PROJECT_ROOT / "characters"


class FakeLLM:
    def __init__(self, reply: str = "[pouting]哪有！||[shy]我才刚醒没多久", json_reply: dict | None = None):
        self.reply = reply
        self.json_reply = json_reply or {
            "mood": "嘴馋",
            "activity": "窝着刷视频",
            "content": "外面有点冷懒得出门，刷到一家烤串店看得好饿。",
            "want_to_message": True,
            "proactive_message": "突然好想吃烧烤||你晚饭吃了没",
        }
        self.last_messages = None

    async def chat(self, messages, temperature=None, max_tokens=512):
        self.last_messages = messages
        return self.reply

    async def chat_json(self, messages, temperature=0.7, max_tokens=512):
        self.last_messages = messages
        return self.json_reply


class FakeTTS:
    def __init__(self, audio_dir: Path):
        self.audio_dir = audio_dir
        self.calls: list[tuple[int, str, str]] = []

    async def synthesize(self, message_id: int, text: str, tts_cfg, emotion: str = "") -> str | None:
        self.calls.append((message_id, text, emotion))
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        fname = f"msg_{message_id}.wav"
        (self.audio_dir / fname).write_bytes(b"RIFFfakewav")
        return fname


class FakeWeather:
    async def get_summary(self, location) -> str:
        return f"{location.city} 晴 12°C"


class FakeNotifier:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    async def send(self, sender_name: str, message_text: str) -> bool:
        self.sent.append((sender_name, message_text))
        return True


def test_split_bubbles_and_tts_clean():
    bubbles = split_bubbles("*歪头* [pouting]哪有！||[shy]我才刚醒没多久||别乱说")
    assert bubbles == ["哪有！", "我才刚醒没多久", "别乱说"]
    emo_bubbles = split_emotion_bubbles(
        "[pouting]哪有！||[shy]我才刚醒没多久||[whisper]慢慢呼吸||[whisper]晚安做个好梦",
        allowed_emotions={"pouting", "shy", "whisper"},
        max_bubbles=3,
    )
    assert emo_bubbles == [
        ("pouting", "哪有！"),
        ("shy", "我才刚醒没多久"),
        ("whisper", "慢慢呼吸 晚安做个好梦"),
    ]
    assert all("[" not in text for _, text in emo_bubbles)
    assert clean_text_for_tts("快看这个 https://b23.tv/abc 笑死我了") == "快看这个 笑死我了"
    assert clean_text_for_tts("https://b23.tv/abc") == ""


def test_character_hot_reload(tmp_path: Path):
    yaml_file = tmp_path / "demo.yaml"
    yaml_file.write_text(
        "meta:\n  id: demo\n  name: 测试角色\ncorrections: []\n",
        encoding="utf-8",
    )
    loader = CharacterLoader(tmp_path)
    cfg1 = loader.get("demo")
    assert cfg1.corrections == []

    # 修改文件内容并推进 mtime，验证热加载生效
    yaml_file.write_text(
        'meta:\n  id: demo\n  name: 测试角色\ncorrections:\n  - "不要每句话都加波浪号"\n',
        encoding="utf-8",
    )
    future = time.time() + 2
    os.utime(yaml_file, (future, future))

    cfg2 = loader.get("demo")
    assert cfg2.corrections == ["不要每句话都加波浪号"]


@pytest.mark.asyncio
async def test_chat_life_proactive_and_memory_pipeline(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    await db.init()
    repo = Repository(db)

    chars_dir = tmp_path / "characters"
    chars_dir.mkdir()
    src_yaml = (CHARACTERS_DIR / "tiandou.yaml").read_text(encoding="utf-8")
    # 填入 ref_audio_path 与一条 correction 用于测试 TTS 与纠偏注入
    src_yaml = src_yaml.replace('ref_audio_path: ""', 'ref_audio_path: "/tmp/ref.wav"')
    src_yaml = src_yaml.replace("corrections: []", 'corrections:\n  - "不要用波浪号"')
    (chars_dir / "tiandou.yaml").write_text(src_yaml, encoding="utf-8")

    loader = CharacterLoader(chars_dir)
    events: list[dict] = []

    async def broadcast(ev: dict):
        events.append(ev)

    llm = FakeLLM()
    tts = FakeTTS(tmp_path / "audio")
    weather = FakeWeather()
    notifier = FakeNotifier()

    proactive = ProactiveService(
        repo=repo,
        loader=loader,
        tts=tts,
        notifier=notifier,
        broadcast=broadcast,
        has_active_clients=lambda: False,
        tts_global_enabled=True,
    )
    life_engine = LifeEngine(
        repo=repo,
        loader=loader,
        llm=llm,
        weather=weather,
        proactive=proactive,
        broadcast=broadcast,
    )
    chat_service = ChatService(
        repo=repo,
        loader=loader,
        llm=llm,
        tts=tts,
        weather=weather,
        broadcast=broadcast,
        tts_global_enabled=True,
    )

    # 1. 写入一条记忆并验证检索
    now = get_now("Asia/Shanghai")
    await repo.add_memory("tiandou", "daily_summary", "对方说周五晚上想一起去吃火锅", now.isoformat())
    found = await repo.search_memories("tiandou", "火锅", limit=3)
    assert len(found) == 1
    assert "火锅" in found[0].content

    # 2. 触发生活引擎（含强制主动搭话与企业微信推送）
    log = await life_engine.tick("tiandou", allow_proactive=True, force_proactive=True)
    assert log.activity == "窝着刷视频"
    assert len(notifier.sent) == 1
    assert notifier.sent[0][0] == "恬豆"
    assert "烧烤" in notifier.sent[0][1]

    # 3. 发送对话消息，验证 Prompt 注入与多气泡 + 情绪透传 + 异步 TTS
    replies = await chat_service.handle_user_message("tiandou", "你是不是又熬夜了", bubble_delay_seconds=0)
    assert len(replies) == 2
    assert replies[0].content == "哪有！"
    assert replies[0].emotion == "pouting"
    assert replies[1].content == "我才刚醒没多久"
    assert replies[1].emotion == "shy"

    # 验证 alltalk 模式下直接返回流式音频代理地址，支持边播边缓存
    assert replies[0].audio_status == "ready"
    assert replies[0].audio_url == f"/api/audio/stream/{replies[0].id}"

    # 验证 System Prompt 包含了红线、纠偏、天气和今日生活碎片
    sys_prompt = llm.last_messages[0]["content"]
    assert "不要用波浪号" in sys_prompt
    assert "绝对红线" in sys_prompt
    assert "乌鲁木齐 晴 12°C" in sys_prompt
    assert "窝着刷视频" in sys_prompt


def test_fastapi_endpoints_and_spa(tmp_path: Path):
    cfg = Settings(
        data_dir=tmp_path / "data",
        characters_dir=CHARACTERS_DIR,
        life_engine_enabled=False,
    )
    app = create_app(custom_settings=cfg, enable_scheduler=False)
    with TestClient(app) as client:
        assert client.get("/api/health").json() == {"status": "ok"}
        status_resp = client.get("/api/status")
        assert status_resp.status_code == 200
        data = status_resp.json()
        assert data["id"] == "tiandou"
        assert data["name"] == "恬豆"

        # 验证角色列表包含 tiandou 与 lanyin，且均已配置语音
        chars_resp = client.get("/api/characters")
        assert chars_resp.status_code == 200
        chars_map = {c["id"]: c for c in chars_resp.json()}
        assert "tiandou" in chars_map
        assert "lanyin" in chars_map
        assert chars_map["lanyin"]["name"] == "兰音"
        assert chars_map["lanyin"]["tts_configured"] is True

        # 切换 TTS 开关
        assert client.post("/api/settings/tts", json={"enabled": False}).json() == {"enabled": False}
        assert client.get("/api/status").json()["tts_enabled"] is False

        # 验证已构建的前端 SPA 静态首页可访问
        spa_resp = client.get("/")
        assert spa_resp.status_code == 200
        assert "SoulCast" in spa_resp.text


@pytest.mark.asyncio
async def test_recent_chat_cooldown(tmp_path: Path):
    from datetime import timedelta

    db = Database(tmp_path / "cooldown.db")
    await db.init()
    repo = Repository(db)
    chars_dir = tmp_path / "characters"
    chars_dir.mkdir()
    (chars_dir / "tiandou.yaml").write_text(
        (CHARACTERS_DIR / "tiandou.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    loader = CharacterLoader(chars_dir)

    async def broadcast(_ev: dict):
        pass

    proactive = ProactiveService(
        repo=repo,
        loader=loader,
        tts=FakeTTS(tmp_path / "audio"),
        notifier=FakeNotifier(),
        broadcast=broadcast,
        has_active_clients=lambda: False,
        quiet_hours_start=1,
        quiet_hours_end=8,
        cooldown_minutes=240,
        recent_chat_cooldown_minutes=60,
    )

    now = get_now("Asia/Shanghai").replace(hour=14, minute=0, second=0, microsecond=0)
    # 无历史对话时允许发送
    assert await proactive.can_send_proactive("tiandou", now) is True

    # 15 分钟前刚聊过天 -> 应被最近对话冷却拦截
    await repo.add_message(
        character_id="tiandou",
        role="user",
        content="在干嘛",
        group_id="g1",
        created_at=(now - timedelta(minutes=15)).isoformat(),
    )
    assert await proactive.can_send_proactive("tiandou", now) is False

    # 70 分钟后 -> 超过 60 分钟冷却，允许发送
    assert await proactive.can_send_proactive("tiandou", now + timedelta(minutes=70)) is True


def test_settings_and_character_config_apis(tmp_path: Path):
    chars_dir = tmp_path / "characters"
    chars_dir.mkdir()
    (chars_dir / "tiandou.yaml").write_text(
        (CHARACTERS_DIR / "tiandou.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    cfg = Settings(
        data_dir=tmp_path / "data",
        characters_dir=chars_dir,
        llm_api_key="sk-secret-test-12345678",
        life_engine_enabled=True,
    )
    app = create_app(custom_settings=cfg, enable_scheduler=True)
    with TestClient(app) as client:
        # 1. 读取全局设置：API Key 已脱敏，且随机调度器已为角色排程
        g = client.get("/api/settings/global").json()
        assert g["has_api_key"] is True
        assert "12345678" not in g["llm_api_key_masked"]
        assert "tiandou" in g["next_life_runs"]

        # 2. 更新全局设置（llm_api_key 传 null 保留原值）
        update_payload = {
            "llm_base_url": g["llm_base_url"],
            "llm_api_key": None,
            "llm_model": "deepseek-chat",
            "llm_temperature": 0.9,
            "tts_enabled": True,
            "tts_base_url": g["tts_base_url"],
            "tts_timeout_seconds": 45.0,
            "notify_webhook_url": "https://example.com/hook",
            "app_public_url": "http://127.0.0.1:8001",
            "life_engine_enabled": True,
            "life_interval_min_minutes": 60,
            "life_interval_max_minutes": 120,
            "quiet_hours_start": 2,
            "quiet_hours_end": 9,
            "proactive_cooldown_minutes": 180,
            "recent_chat_cooldown_minutes": 45,
            "user_schedule": {
                "wake_time": "08:30",
                "breakfast_range": "08:30-09:30",
                "lunch_range": "12:30-14:00",
                "dinner_range": "19:00-20:30",
                "sleep_time": "23:45",
                "custom_notes": "工作日白天上班",
            },
        }
        r = client.put("/api/settings/global", json=update_payload)
        assert r.status_code == 200
        g2 = r.json()
        assert g2["has_api_key"] is True
        assert g2["life_interval_min_minutes"] == 60
        assert g2["recent_chat_cooldown_minutes"] == 45
        assert g2["user_schedule"]["lunch_range"] == "12:30-14:00"
        assert g2["user_schedule"]["custom_notes"] == "工作日白天上班"
        assert app.state.proactive.recent_chat_cooldown_minutes == 45
        assert app.state.llm.api_key == "sk-secret-test-12345678"

        # 验证作息上下文格式化命中饭点与睡前提示
        from backend.core.runtime_config import format_user_schedule_context

        lunch_dt = get_now("Asia/Shanghai").replace(hour=13, minute=0)
        ctx_lunch = format_user_schedule_context(app.state.global_settings.user_schedule, lunch_dt)
        assert "午餐时段" in ctx_lunch
        assert "工作日白天上班" in ctx_lunch

        sleep_dt = get_now("Asia/Shanghai").replace(hour=23, minute=20)
        ctx_sleep = format_user_schedule_context(app.state.global_settings.user_schedule, sleep_dt)
        assert "睡觉时间" in ctx_sleep

        # 3. 角色表单更新 corrections
        c = client.get("/api/characters/tiandou/config").json()
        assert c["config"]["meta"]["name"] == "恬豆"
        r_upd = client.put(
            "/api/characters/tiandou/config",
            json={"corrections": ["不要每句话都加感叹号"]},
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["config"]["corrections"] == ["不要每句话都加感叹号"]

        # 4. 非法 YAML 应被 400 拦截，不破坏原文件
        r_bad = client.put("/api/characters/tiandou/config", json={"raw_yaml": "just_a_string"})
        assert r_bad.status_code == 400


def test_bilibili_cookie_parse_and_wbi_sign():
    from backend.adapters.bilibili import sample_long_text, sign_wbi_params
    from backend.core.runtime_config import normalize_bilibili_cookie, parse_bilibili_cookie

    netscape_sample = """# Netscape HTTP Cookie File
#HttpOnly_.bilibili.com\tTRUE\t/\tTRUE\t1799999999\tSESSDATA\tabc123%2Cxyz
.bilibili.com\tTRUE\t/\tFALSE\t1799999999\tbuvid3\tB3-TEST-UUID
.example.com\tTRUE\t/\tFALSE\t1799999999\tOTHER\tignore_me
"""
    parsed = parse_bilibili_cookie(netscape_sample)
    assert parsed["SESSDATA"] == "abc123%2Cxyz"
    assert parsed["buvid3"] == "B3-TEST-UUID"
    assert "OTHER" not in parsed

    norm = normalize_bilibili_cookie(netscape_sample)
    assert "SESSDATA=abc123%2Cxyz" in norm
    assert "buvid3=B3-TEST-UUID" in norm

    signed = sign_wbi_params({"mid": "1660392980"}, "a" * 32, "b" * 32, wts=1700000000)
    assert signed["wts"] == 1700000000
    assert len(signed["w_rid"]) == 32

    sampled = sample_long_text("一二三四五六七八九十" * 300, max_chars=200)
    assert "……" in sampled
    assert len(sampled) <= 230


@pytest.mark.asyncio
async def test_surf_engine_isolation_digest_and_link_card(tmp_path: Path):
    from backend.adapters.bilibili import BiliCandidate
    from backend.engines.surf_engine import SurfEngine

    db = Database(tmp_path / "surf.db")
    await db.init()
    repo = Repository(db)

    chars_dir = tmp_path / "characters"
    chars_dir.mkdir()
    (chars_dir / "tiandou.yaml").write_text(
        (CHARACTERS_DIR / "tiandou.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (chars_dir / "lanyin.yaml").write_text(
        (CHARACTERS_DIR / "lanyin.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    loader = CharacterLoader(chars_dir)

    class FakeBili:
        async def fetch_user_replay_collections(self, uid: str, limit: int = 3):
            return [
                BiliCandidate(
                    source_type="self_replay",
                    item_key="BV1TESTREPLAY",
                    bvid="BV1TESTREPLAY",
                    title="【直播回放】昨晚吃辣杂谈",
                    url="https://www.bilibili.com/video/BV1TESTREPLAY",
                    author="恬豆发芽了",
                    pubdate=1766000000,
                    tag="直播回放",
                )
            ]

        async def fetch_user_videos(self, uid: str, limit: int = 4):
            return []

        async def fetch_user_dynamics(self, uid: str, limit: int = 3):
            return []

        async def search_videos(self, keyword: str, limit: int = 5):
            return []

        async def extract_video_context(self, bvid: str):
            return {
                "bvid": bvid,
                "title": "【直播回放】昨晚吃辣杂谈",
                "author": "恬豆发芽了",
                "level": "L1",
                "content": "AI总结：昨晚聊了老干妈和梅西比赛，还吐槽了衣柜太小。",
            }

    class FakeSurfLLM:
        async def chat_json(self, messages, temperature=0.7, max_tokens=360):
            return {
                "summary": "昨晚直播跟大家聊了老干妈和梅西比赛，还差点被发现衣柜乱糟糟的。",
                "want_to_share": True,
                "share_message": "[excited]昨晚直播回放传好啦||[playful]你要是没看赶紧去补一下",
            }

        async def chat(self, messages, temperature=None, max_tokens=200):
            return "[happy]快来看看这个回放！"

    events: list[dict] = []

    async def broadcast(ev: dict):
        events.append(ev)

    notifier = FakeNotifier()
    proactive = ProactiveService(
        repo=repo,
        loader=loader,
        tts=FakeTTS(tmp_path / "audio"),
        notifier=notifier,
        broadcast=broadcast,
        has_active_clients=lambda: False,
        tts_global_enabled=False,
    )
    engine = SurfEngine(
        repo=repo,
        loader=loader,
        llm=FakeSurfLLM(),
        bilibili=FakeBili(),
        proactive=proactive,
        broadcast=broadcast,
    )

    items = await engine.tick("tiandou", allow_proactive=True, force_share=True)
    assert len(items) == 1
    assert items[0].item_key == "BV1TESTREPLAY"

    # 角色严格隔离：lanyin 不应看到 tiandou 的 surf_items
    assert await repo.list_surf_items("lanyin") == []

    # 再次 tick 去重，不会重复创建同一条
    items_again = await engine.tick("tiandou", allow_proactive=False, force_share=False)
    assert items_again == []

    # 验证主动分享消息携带了 link_card，且正文剥离了 [emotion] 标签
    msgs = await repo.list_messages("tiandou", limit=10)
    assert len(msgs) == 2
    assert msgs[0].source == "proactive_surf"
    assert "[" not in msgs[0].content
    assert msgs[1].link_card is not None
    assert msgs[1].link_card.title == "【直播回放】昨晚吃辣杂谈"
    assert msgs[1].link_card.url == "https://www.bilibili.com/video/BV1TESTREPLAY"

    # 验证 PromptBuilder 正确注入近期 B 站见闻
    char = loader.get("tiandou")
    recent_surf = await repo.list_recent_surf_items("tiandou", hours=48, limit=5)
    prompt_msgs = build_chat_messages(
        char=char,
        now=get_now("Asia/Shanghai"),
        weather="乌鲁木齐 晴",
        last_msg_at=None,
        today_logs=[],
        memories=[],
        recent_messages=[],
        user_input="你昨晚直播干嘛了",
        recent_surf=recent_surf,
    )
    assert "昨晚直播跟大家聊了老干妈" in prompt_msgs[0]["content"]


@pytest.mark.asyncio
async def test_memory_identity_m0_m1_m2_acceptance(tmp_path: Path):
    """覆盖 docs/MEMORY_ARCHITECTURE.md 第 11 节全部 10 条验收标准。"""
    from datetime import timedelta
    import aiosqlite
    from backend.adapters.bilibili import BiliCandidate
    from backend.core.memory_manager import MemoryManager
    from backend.engines.memory_engine import MemoryEngine
    from backend.engines.surf_engine import SurfEngine
    from backend.schemas.models import MemoryCandidate

    # [验收 9] 模拟旧版 4 列 memories 表数据库，验证幂等平滑迁移与旧数据保留
    db_path = tmp_path / "legacy_upgrade.db"
    async with aiosqlite.connect(db_path) as conn:
        await conn.executescript(
            """
            CREATE TABLE memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                character_id TEXT NOT NULL,
                mem_type TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            INSERT INTO memories (character_id, mem_type, content, created_at)
            VALUES ('tiandou', 'daily_summary', '早期聊过冬天想吃火锅', '2026-12-01T23:55:00+08:00');
            """
        )
        await conn.commit()

    db = Database(db_path)
    await db.init()
    repo = Repository(db)
    mm = MemoryManager(repo)

    legacy_items = await repo.list_memories("tiandou")
    assert len(legacy_items) == 1
    assert legacy_items[0].scope == "unknown"
    assert legacy_items[0].source_type == "legacy"
    assert legacy_items[0].status == "active"

    chars_dir = tmp_path / "characters"
    chars_dir.mkdir()
    (chars_dir / "tiandou.yaml").write_text(
        (CHARACTERS_DIR / "tiandou.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (chars_dir / "lanyin.yaml").write_text(
        (CHARACTERS_DIR / "lanyin.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    loader = CharacterLoader(chars_dir)

    # [验收 2/3/4/5/8] 审校规则：来源可追溯、身份归属防误标、证据等级保留、published_at 不污染 event_at、life_log 隔离
    pub_iso = "2024-07-01T12:00:00+00:00"
    ingested = await mm.ingest_candidates(
        "tiandou",
        [
            # 本人回放字幕 -> 允许进入 self，保留 subtitle 证据；event_at 若误填为 published_at 会被清空
            MemoryCandidate(
                scope="self",
                mem_type="episode",
                content="在2024年直播中聊到梅西夺冠时超级激动",
                event_at=pub_iso,
                source_type="bilibili_replay",
                source_ref="surf:1:BV1SELF",
                attribution="character_self",
                evidence_level="subtitle",
                confidence=0.9,
                importance=0.85,
                metadata={
                    "bvid": "BV1SELF",
                    "url": "https://www.bilibili.com/video/BV1SELF",
                    "published_at": pub_iso,
                    "source_account_role": "character_self",
                },
            ),
            # 其他回放号（replay_uids）尝试标 self -> 必须被降级，不得进入 self
            MemoryCandidate(
                scope="self",
                mem_type="episode",
                content="其他主播聊了滑雪经历",
                source_type="bilibili_replay",
                source_ref="surf:2:BV1OTHER",
                attribution="character_self",
                evidence_level="official_summary",
                metadata={"source_account_role": "replay_account"},
            ),
            # 观众热门评论尝试标 self -> 强制转为 external_perception / audience
            MemoryCandidate(
                scope="self",
                mem_type="fact",
                content="观众觉得这场直播嘴硬特别好笑",
                source_type="bilibili_clip",
                source_ref="surf:3:BV1CLIP",
                attribution="audience",
                evidence_level="audience_comment",
                metadata={"source_account_role": "third_party"},
            ),
            # 模拟生活日志尝试进入事实记忆 -> 直接拦截拒绝
            MemoryCandidate(
                scope="self",
                mem_type="episode",
                content="模拟生活：下午泡了杯热茶",
                source_type="life_log",
            ),
        ],
    )
    assert len(ingested) == 3
    by_ref = {m.source_ref: m for m in ingested}
    assert by_ref["surf:1:BV1SELF"].scope == "self"
    assert by_ref["surf:1:BV1SELF"].evidence_level == "subtitle"
    assert by_ref["surf:1:BV1SELF"].event_at == ""  # 不混淆 published_at
    assert by_ref["surf:1:BV1SELF"].metadata["bvid"] == "BV1SELF"
    assert by_ref["surf:2:BV1OTHER"].scope == "unknown"  # 录播组其他号不得自动归为 self
    assert by_ref["surf:3:BV1CLIP"].scope == "external_perception"  # 观众评论强制外部观察
    assert by_ref["surf:3:BV1CLIP"].attribution == "audience"

    # [验收 1] 角色隔离：lanyin 召回不到 tiandou 的任何 self 记忆
    lanyin_recalled = await mm.recall_grouped("lanyin", "梅西")
    assert lanyin_recalled == {}

    # [验收 6] 长期召回：即便 surf_items 为空（超出 48h 窗口），仍能通过 memories 召回旧回放记忆并分区注入 Prompt
    grouped = await mm.recall_grouped("tiandou", "梅西")
    assert "self" in grouped
    assert any("梅西" in m.content for m in grouped["self"])
    prompt_msgs = build_chat_messages(
        char=loader.get("tiandou"),
        now=get_now("Asia/Shanghai"),
        weather="乌鲁木齐 晴",
        last_msg_at=None,
        today_logs=[],
        memories=[],
        recent_messages=[],
        user_input="你之前直播是不是聊过梅西",
        grouped_memories=grouped,
    )
    sys_prompt = prompt_msgs[0]["content"]
    assert "关于你自己的记忆" in sys_prompt
    assert "B站回放·字幕" in sys_prompt

    # [验收 7] 记忆更新修正链：supersede 后旧记录标记 superseded，不再进入普通 active 召回
    old_self = by_ref["surf:1:BV1SELF"]
    new_self = await mm.supersede(
        "tiandou",
        old_self.id,
        MemoryCandidate(
            scope="self",
            mem_type="preference",
            content="依然喜欢梅西，但最近熬夜看球变少了",
            source_type="chat",
            source_ref="msg:10",
            attribution="character_self",
            evidence_level="direct_statement",
            importance=0.9,
        ),
    )
    assert new_self is not None
    assert new_self.supersedes_id == old_self.id
    active_self = await repo.list_memories("tiandou", scope="self", status="active")
    assert [m.id for m in active_self] == [new_self.id]

    # [验收 8] LifeEngine 生成生活碎片不会写入 memories
    mem_count_before = len(await repo.list_memories("tiandou", status=None))
    async def noop_broadcast(_ev: dict):
        pass
    le = LifeEngine(
        repo=repo,
        loader=loader,
        llm=FakeLLM(),
        weather=FakeWeather(),
        proactive=ProactiveService(
            repo=repo, loader=loader, tts=FakeTTS(tmp_path / "a"), notifier=FakeNotifier(),
            broadcast=noop_broadcast, has_active_clients=lambda: True, tts_global_enabled=False,
        ),
        broadcast=noop_broadcast,
    )
    await le.tick("tiandou", allow_proactive=False)
    assert len(await repo.list_memories("tiandou", status=None)) == mem_count_before

    # [验收 10] 故障降级：记忆召回失败不影响基本文字聊天
    class BrokenMemoryManager(MemoryManager):
        async def recall_grouped(self, character_id: str, query: str, max_total_chars: int = 900):
            return {}

    cs = ChatService(
        repo=repo,
        loader=loader,
        llm=FakeLLM(reply="[happy]没事没事，照常聊！"),
        tts=FakeTTS(tmp_path / "b"),
        weather=FakeWeather(),
        broadcast=noop_broadcast,
        tts_global_enabled=False,
        memory_manager=BrokenMemoryManager(repo),
    )
    chat_replies = await cs.handle_user_message("tiandou", "在吗", bubble_delay_seconds=0)
    assert len(chat_replies) == 1
    assert chat_replies[0].content == "没事没事，照常聊！"

    # M2 对话结构化提取验证
    now = get_now("Asia/Shanghai")
    for idx in range(4):
        await repo.add_message("lanyin", "user" if idx % 2 == 0 else "assistant", f"测试对话{idx}", "g1", now.isoformat())

    class FakeChatMemLLM:
        async def chat_json(self, messages, temperature=0.35, max_tokens=450):
            return {
                "memories": [
                    {
                        "scope": "user",
                        "mem_type": "fact",
                        "content": "对方正在研究 ESP32 语音硬件终端",
                        "attribution": "user",
                        "importance": 0.85,
                    }
                ]
            }

    me = MemoryEngine(repo=repo, loader=loader, llm=FakeChatMemLLM(), memory_manager=mm)
    extracted = await me.summarize_day("lanyin", now.strftime("%Y-%m-%d"))
    assert extracted is not None
    assert extracted.scope == "user"
    assert extracted.source_type == "chat"
    assert "ESP32" in extracted.content


@pytest.mark.asyncio
async def test_m2_1_hardening_regressions(tmp_path: Path):
    """覆盖 M2.1 审查报告中的全部 5 项 P1 边界回归 + FTS5 历史重建与重复初始化幂等。"""
    import aiosqlite
    from backend.adapters.bilibili import BiliCandidate
    from backend.core.memory_manager import MemoryManager
    from backend.engines.memory_engine import MemoryEngine
    from backend.engines.surf_engine import SurfEngine
    from backend.schemas.models import MemoryCandidate

    # [回归 6] 旧库已有历史记忆且尚无 FTS5 索引 -> 升级 + 重复 init 后可检索旧记忆
    db_path = tmp_path / "hardening.db"
    async with aiosqlite.connect(db_path) as conn:
        await conn.executescript(
            """
            CREATE TABLE memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                character_id TEXT NOT NULL,
                mem_type TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            INSERT INTO memories (character_id, mem_type, content, created_at)
            VALUES ('tiandou', 'daily_summary', '历史记录：去年在新疆吃过手抓羊肉', '2026-11-01T23:55:00+08:00');
            """
        )
        await conn.commit()

    db = Database(db_path)
    await db.init()
    await db.init()  # 重复初始化不应破坏索引
    repo = Repository(db)
    mm = MemoryManager(repo)

    old_hits = await repo.recall_relevant("tiandou", "手抓羊肉")
    assert len(old_hits) == 1
    assert "手抓羊肉" in old_hits[0].content

    # [回归 1 / P1-01] 无关查询（如问天气）不应召回其他无关记忆
    await mm.ingest_candidates(
        "tiandou",
        [
            MemoryCandidate(
                scope="self",
                mem_type="preference",
                content="非常喜欢梅西和阿根廷国家队",
                source_type="bilibili_replay",
                source_ref="surf:1:BV1M",
                attribution="character_self",
                evidence_level="subtitle",
                importance=0.9,
            )
        ],
    )
    assert await mm.recall_grouped("tiandou", "今天外面天气怎么样") == {}
    assert "self" in await mm.recall_grouped("tiandou", "梅西比赛")

    # [回归 3 / P1-03] 跨角色 supersede 必须被拦截，且原记忆保持 active
    lanyin_mems = await mm.ingest_candidates(
        "lanyin",
        [
            MemoryCandidate(
                scope="self",
                mem_type="fact",
                content="兰音喜欢用 Logic Pro 写歌",
                source_type="chat",
                source_ref="msg:1",
                attribution="character_self",
                evidence_level="direct_statement",
            )
        ],
    )
    assert len(lanyin_mems) == 1
    lanyin_mem_id = lanyin_mems[0].id
    with pytest.raises(ValueError):
        await mm.supersede(
            "tiandou",
            lanyin_mem_id,
            MemoryCandidate(
                scope="self",
                mem_type="fact",
                content="试图跨角色篡改",
                source_type="chat",
                attribution="character_self",
                evidence_level="direct_statement",
            ),
        )
    # 确认 lanyin 原记录完好且 tiandou 无脏数据
    lanyin_after = await repo.list_memories("lanyin", scope="self", status="active")
    assert len(lanyin_after) == 1 and lanyin_after[0].id == lanyin_mem_id
    tiandou_all = await repo.list_memories("tiandou", status=None)
    assert all("篡改" not in m.content for m in tiandou_all)

    chars_dir = tmp_path / "characters"
    chars_dir.mkdir()
    (chars_dir / "tiandou.yaml").write_text(
        (CHARACTERS_DIR / "tiandou.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (chars_dir / "lanyin.yaml").write_text(
        (CHARACTERS_DIR / "lanyin.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    loader = CharacterLoader(chars_dir)

    # [回归 2 / P1-02] 用户回忆过去事件不默认用聊天日期填 event_at，且保留精确 source_msg_ids
    now = get_now("Asia/Shanghai")
    m1 = await repo.add_message("lanyin", "user", "我去年就开始研究 ESP32 了", "g1", now.isoformat())
    await repo.add_message("lanyin", "assistant", "好厉害呀", "g1", now.isoformat())
    await repo.add_message("lanyin", "user", "最近还在调音频", "g1", now.isoformat())
    await repo.add_message("lanyin", "assistant", "加油加油", "g1", now.isoformat())

    class PastEventLLM:
        async def chat_json(self, messages, temperature=0.35, max_tokens=450):
            return {
                "memories": [
                    {
                        "scope": "user",
                        "mem_type": "fact",
                        "content": "用户去年就开始研究 ESP32",
                        "attribution": "user",
                        "event_at": "",
                        "source_msg_ids": [m1.id],
                        "importance": 0.85,
                    }
                ]
            }

    me = MemoryEngine(repo=repo, loader=loader, llm=PastEventLLM(), memory_manager=mm)
    past_mem = await me.summarize_day("lanyin", now.strftime("%Y-%m-%d"))
    assert past_mem is not None
    assert past_mem.event_at == ""
    assert past_mem.source_ref == f"msg:{m1.id}"
    assert past_mem.metadata["source_msg_ids"] == [m1.id]

    # [回归 4 / P1-04] B 站 LLM 提取失败不生成虚假 Self Memory，且 memory_status=failed
    class FakeBiliOne:
        def __init__(self, bvid: str):
            self.bvid = bvid

        async def fetch_user_replay_collections(self, uid: str, limit: int = 3):
            return [
                BiliCandidate(
                    source_type="self_replay",
                    item_key=self.bvid,
                    bvid=self.bvid,
                    title="测试直播回放",
                    url=f"https://www.bilibili.com/video/{self.bvid}",
                    author="恬豆发芽了",
                    author_uid="1660392980",
                    pubdate=1766000000,
                    tag="直播回放",
                )
            ]

        async def fetch_user_videos(self, uid: str, limit: int = 4):
            return []

        async def fetch_user_dynamics(self, uid: str, limit: int = 3):
            return []

        async def search_videos(self, keyword: str, limit: int = 5):
            return []

        async def extract_video_context(self, bvid: str):
            return {
                "bvid": bvid,
                "title": "测试直播回放",
                "author": "恬豆发芽了",
                "author_uid": "1660392980",
                "level": "L2",
                "evidence_level": "subtitle",
                "content": "字幕内容",
                "comments": [],
            }

    class FailingLLM:
        async def chat_json(self, *args, **kwargs):
            raise RuntimeError("LLM timeout")

    async def noop_broadcast(_ev: dict):
        pass

    proactive = ProactiveService(
        repo=repo, loader=loader, tts=FakeTTS(tmp_path / "a"), notifier=FakeNotifier(),
        broadcast=noop_broadcast, has_active_clients=lambda: True, tts_global_enabled=False,
    )
    before_fail_count = len(await repo.list_memories("tiandou", status=None))
    se_fail = SurfEngine(
        repo=repo, loader=loader, llm=FailingLLM(), bilibili=FakeBiliOne("BV1FAIL"),
        proactive=proactive, broadcast=noop_broadcast, memory_manager=mm,
    )
    failed_items = await se_fail.tick("tiandou", allow_proactive=False)
    assert len(failed_items) == 1
    assert failed_items[0].memory_status == "failed"
    assert len(await repo.list_memories("tiandou", status=None)) == before_fail_count

    # [M2.1 收尾-1] 首次 LLM 失败的 BV1FAIL 在下一次 tick 时应自动恢复重试为 completed 并写入记忆
    class RecoverLLM:
        async def chat_json(self, *args, **kwargs):
            return {
                "summary": "恢复后成功总结了昨晚直播聊火锅",
                "memory_candidates": [
                    {
                        "scope": "self",
                        "mem_type": "episode",
                        "content": "恢复重试：昨晚直播聊到超想吃重庆火锅",
                        "attribution": "character_self",
                    }
                ],
            }

    se_recover = SurfEngine(
        repo=repo, loader=loader, llm=RecoverLLM(), bilibili=FakeBiliOne("BV1FAIL"),
        proactive=proactive, broadcast=noop_broadcast, memory_manager=mm,
    )
    await se_recover.tick("tiandou", allow_proactive=False)
    refreshed_after_retry = {s.item_key: s for s in await repo.list_surf_items("tiandou", limit=10)}
    assert refreshed_after_retry["BV1FAIL"].memory_status == "completed"
    assert "火锅" in refreshed_after_retry["BV1FAIL"].summary
    self_mems_after = await repo.list_memories("tiandou", scope="self", status="active")
    assert any("重庆火锅" in m.content for m in self_mems_after)

    # [回归 5 / P1-05] LLM 返回非法枚举值时单条归一化/容错，不中断冲浪任务
    class BadEnumLLM:
        async def chat_json(self, *args, **kwargs):
            return {
                "summary": "聊了唱歌和甜品",
                "want_to_share": False,
                "share_message": "",
                "memory_candidates": [
                    {
                        "scope": "personal",  # 非法枚举
                        "mem_type": "experience",  # 非法枚举
                        "content": "非法枚举测试候选内容",
                        "attribution": "character_self",
                    },
                    {
                        "scope": "self",
                        "mem_type": "episode",
                        "content": "直播中聊到最近在练新歌",
                        "attribution": "character_self",
                    },
                ],
            }

    se_bad = SurfEngine(
        repo=repo, loader=loader, llm=BadEnumLLM(), bilibili=FakeBiliOne("BV1BADENUM"),
        proactive=proactive, broadcast=noop_broadcast, memory_manager=mm,
    )
    ok_items = await se_bad.tick("tiandou", allow_proactive=False)
    assert len(ok_items) == 1
    refreshed = await repo.list_surf_items("tiandou", limit=5)
    by_key = {s.item_key: s for s in refreshed}
    assert by_key["BV1BADENUM"].memory_status == "completed"
    self_mems = await repo.list_memories("tiandou", scope="self", status="active")
    assert any("练新歌" in m.content for m in self_mems)

    # [M2.1 收尾-2] 数据库写入记忆失败时，memory_status 必须保持 failed，绝不能误标 completed
    class BrokenWriteRepo(Repository):
        async def add_memory(self, *args, **kwargs):
            raise RuntimeError("disk full")

    class FreshCandLLM:
        async def chat_json(self, *args, **kwargs):
            return {
                "summary": "聊到想去北海道看雪",
                "want_to_share": False,
                "share_message": "",
                "memory_candidates": [
                    {
                        "scope": "self",
                        "mem_type": "episode",
                        "content": "直播中说冬天想去北海道看雪",
                        "attribution": "character_self",
                    }
                ],
            }

    broken_mm = MemoryManager(BrokenWriteRepo(db))
    se_db_fail = SurfEngine(
        repo=repo, loader=loader, llm=FreshCandLLM(), bilibili=FakeBiliOne("BV1DBFAIL"),
        proactive=proactive, broadcast=noop_broadcast, memory_manager=broken_mm,
    )
    db_fail_items = await se_db_fail.tick("tiandou", allow_proactive=False)
    assert len(db_fail_items) == 1
    assert db_fail_items[0].memory_status == "failed"

    # [M2.1 收尾-3] 对同一旧记忆并发发起两次 supersede，仅允许 1 次成功，不产生双 active
    target_old = (await repo.list_memories("lanyin", scope="self", status="active"))[0]
    cand_a = MemoryCandidate(
        scope="self",
        mem_type="fact",
        content="并发修正A：改用 Ableton Live 编曲",
        source_type="chat",
        attribution="character_self",
        evidence_level="direct_statement",
    )
    cand_b = MemoryCandidate(
        scope="self",
        mem_type="fact",
        content="并发修正B：改用 Cubase 编曲",
        source_type="chat",
        attribution="character_self",
        evidence_level="direct_statement",
    )
    results = await asyncio.gather(
        mm.supersede("lanyin", target_old.id, cand_a),
        mm.supersede("lanyin", target_old.id, cand_b),
        return_exceptions=True,
    )
    successes = [r for r in results if not isinstance(r, Exception)]
    errors = [r for r in results if isinstance(r, ValueError)]
    assert len(successes) == 1
    assert len(errors) == 1
    active_lanyin_self = await repo.list_memories("lanyin", scope="self", status="active")
    assert len(active_lanyin_self) == 1
    assert active_lanyin_self[0].supersedes_id == target_old.id





