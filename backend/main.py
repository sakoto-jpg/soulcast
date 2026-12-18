from contextlib import asynccontextmanager
import logging
from pathlib import Path
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from backend.adapters.bilibili import BilibiliAdapter
from backend.adapters.llm import LLMAdapter
from backend.adapters.notify import NotifyAdapter
from backend.adapters.tts_gptsovits import GPTSoVITSAdapter
from backend.adapters.weather import WeatherAdapter
from backend.api.routes import router as api_router
from backend.api.ws import ConnectionManager, router as ws_router
from backend.config import Settings, settings as default_settings
from backend.core.character_loader import CharacterLoader
from backend.core.chat_service import ChatService
from backend.core.memory_consolidator import MemoryConsolidator
from backend.core.memory_manager import MemoryManager
from backend.core.proactive import ProactiveService
from backend.core.runtime_config import GlobalSettings, load_global_settings
from backend.db.database import Database
from backend.db.repository import Repository
from backend.engines.life_engine import LifeEngine
from backend.engines.life_scheduler import LifeScheduler
from backend.engines.memory_engine import MemoryEngine
from backend.engines.surf_engine import SurfEngine
from backend.engines.surf_scheduler import SurfScheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("soulcast")


def create_app(custom_settings: Settings | None = None, enable_scheduler: bool = True) -> FastAPI:
    cfg = custom_settings or default_settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        cfg.ensure_dirs()
        db = Database(cfg.db_path)
        await db.init()
        repo = Repository(db)
        loader = CharacterLoader(cfg.characters_dir)
        ws_manager = ConnectionManager()
        global_cfg = await load_global_settings(repo, cfg)

        llm = LLMAdapter(
            base_url=global_cfg.llm_base_url,
            api_key=global_cfg.llm_api_key,
            model=global_cfg.llm_model,
            temperature=global_cfg.llm_temperature,
        )
        tts = GPTSoVITSAdapter(
            base_url=global_cfg.tts_base_url,
            audio_dir=cfg.audio_dir,
            timeout_seconds=global_cfg.tts_timeout_seconds,
        )
        weather = WeatherAdapter()
        notifier = NotifyAdapter(global_cfg.notify_webhook_url, global_cfg.app_public_url)
        bilibili = BilibiliAdapter(cookie=global_cfg.bilibili_cookie)
        memory_consolidator = MemoryConsolidator(llm)
        memory_manager = MemoryManager(repo, consolidator=memory_consolidator)

        chat_service = ChatService(
            repo=repo,
            loader=loader,
            llm=llm,
            tts=tts,
            weather=weather,
            broadcast=ws_manager.broadcast,
            tts_global_enabled=global_cfg.tts_enabled,
            get_user_schedule=lambda: app.state.global_settings.user_schedule,
            memory_manager=memory_manager,
        )
        proactive = ProactiveService(
            repo=repo,
            loader=loader,
            tts=tts,
            notifier=notifier,
            broadcast=ws_manager.broadcast,
            has_active_clients=ws_manager.has_clients,
            tts_global_enabled=global_cfg.tts_enabled,
            quiet_hours_start=global_cfg.quiet_hours_start,
            quiet_hours_end=global_cfg.quiet_hours_end,
            cooldown_minutes=global_cfg.proactive_cooldown_minutes,
            recent_chat_cooldown_minutes=global_cfg.recent_chat_cooldown_minutes,
        )
        life_engine = LifeEngine(
            repo=repo,
            loader=loader,
            llm=llm,
            weather=weather,
            proactive=proactive,
            broadcast=ws_manager.broadcast,
            get_user_schedule=lambda: app.state.global_settings.user_schedule,
        )
        surf_engine = SurfEngine(
            repo=repo,
            loader=loader,
            llm=llm,
            bilibili=bilibili,
            proactive=proactive,
            broadcast=ws_manager.broadcast,
            memory_manager=memory_manager,
        )
        memory_engine = MemoryEngine(
            repo=repo,
            loader=loader,
            llm=llm,
            memory_manager=memory_manager,
        )

        scheduler: AsyncIOScheduler | None = None
        life_scheduler: LifeScheduler | None = None
        surf_scheduler: SurfScheduler | None = None
        if enable_scheduler:
            scheduler = AsyncIOScheduler()
            life_scheduler = LifeScheduler(
                scheduler=scheduler,
                life_engine=life_engine,
                loader=loader,
                default_character_id=cfg.default_character_id,
                enabled=global_cfg.life_engine_enabled,
                min_minutes=global_cfg.life_interval_min_minutes,
                max_minutes=global_cfg.life_interval_max_minutes,
                has_api_key_fn=lambda: bool(app.state.global_settings.llm_api_key.strip()),
            )
            surf_scheduler = SurfScheduler(
                scheduler=scheduler,
                surf_engine=surf_engine,
                loader=loader,
                default_character_id=cfg.default_character_id,
                enabled=global_cfg.surf_engine_enabled,
                min_minutes=global_cfg.surf_interval_min_minutes,
                max_minutes=global_cfg.surf_interval_max_minutes,
                has_api_key_fn=lambda: bool(app.state.global_settings.llm_api_key.strip()),
            )

            async def _scheduled_daily_summary() -> None:
                if not app.state.global_settings.llm_api_key.strip():
                    return
                for cid in loader.list_ids() or [cfg.default_character_id]:
                    try:
                        await memory_engine.summarize_day(cid)
                    except Exception as exc:
                        logger.warning("Scheduled daily summary failed for %s: %s", cid, exc)

            scheduler.add_job(
                _scheduled_daily_summary,
                "cron",
                hour=23,
                minute=55,
                id="daily_memory_summary",
                replace_existing=True,
            )
            scheduler.start()
            life_scheduler.reschedule_all()
            surf_scheduler.reschedule_all()
            logger.info(
                "SoulCast scheduler started (life=%s %d-%dm, surf=%s %d-%dm)",
                global_cfg.life_engine_enabled,
                global_cfg.life_interval_min_minutes,
                global_cfg.life_interval_max_minutes,
                global_cfg.surf_engine_enabled,
                global_cfg.surf_interval_min_minutes,
                global_cfg.surf_interval_max_minutes,
            )

        def apply_global_settings(new_cfg: GlobalSettings) -> None:
            app.state.global_settings = new_cfg
            llm.update_config(
                base_url=new_cfg.llm_base_url,
                api_key=new_cfg.llm_api_key,
                model=new_cfg.llm_model,
                temperature=new_cfg.llm_temperature,
            )
            tts.base_url = new_cfg.tts_base_url.rstrip("/")
            tts.timeout_seconds = new_cfg.tts_timeout_seconds
            notifier.webhook_url = new_cfg.notify_webhook_url.strip()
            notifier.app_public_url = new_cfg.app_public_url.strip()
            bilibili.update_cookie(new_cfg.bilibili_cookie)
            chat_service.tts_global_enabled = new_cfg.tts_enabled
            proactive.tts_global_enabled = new_cfg.tts_enabled
            proactive.quiet_hours_start = new_cfg.quiet_hours_start
            proactive.quiet_hours_end = new_cfg.quiet_hours_end
            proactive.cooldown_minutes = new_cfg.proactive_cooldown_minutes
            proactive.recent_chat_cooldown_minutes = new_cfg.recent_chat_cooldown_minutes
            if life_scheduler is not None:
                life_scheduler.update_config(
                    enabled=new_cfg.life_engine_enabled,
                    min_minutes=new_cfg.life_interval_min_minutes,
                    max_minutes=new_cfg.life_interval_max_minutes,
                )
            if surf_scheduler is not None:
                surf_scheduler.update_config(
                    enabled=new_cfg.surf_engine_enabled,
                    min_minutes=new_cfg.surf_interval_min_minutes,
                    max_minutes=new_cfg.surf_interval_max_minutes,
                )

        app.state.settings = cfg
        app.state.global_settings = global_cfg
        app.state.apply_global_settings = apply_global_settings
        app.state.db = db
        app.state.repo = repo
        app.state.loader = loader
        app.state.ws_manager = ws_manager
        app.state.llm = llm
        app.state.tts = tts
        app.state.weather = weather
        app.state.notifier = notifier
        app.state.bilibili = bilibili
        app.state.chat_service = chat_service
        app.state.proactive = proactive
        app.state.life_engine = life_engine
        app.state.life_scheduler = life_scheduler
        app.state.surf_engine = surf_engine
        app.state.surf_scheduler = surf_scheduler
        app.state.memory_consolidator = memory_consolidator
        app.state.memory_manager = memory_manager
        app.state.memory_engine = memory_engine

        yield

        if scheduler:
            scheduler.shutdown(wait=False)

    app = FastAPI(title="SoulCast", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)
    app.include_router(ws_router)

    # 生产环境直接托管 frontend/dist 静态文件
    frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    if frontend_dist.exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            target = frontend_dist / full_path
            if full_path and target.exists() and target.is_file():
                headers = (
                    {"Cache-Control": "no-cache"}
                    if full_path in ("sw.js", "manifest.json")
                    else None
                )
                return FileResponse(target, headers=headers)
            return FileResponse(frontend_dist / "index.html")

    return app


app = create_app()
