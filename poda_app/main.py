"""PODA application entrypoint. Thin: wiring only. Behaviour lives in the domain packages."""
from __future__ import annotations

from contextlib import asynccontextmanager
import asyncio

from fastapi import FastAPI
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .runtime import config, inference
from .runtime.db import init_database, connect
from .runtime import capability
from .memory import store, surface
from .security.auth import security_middleware
from .runtime.router import router as runtime_router
from .memory.router import router as memory_router
from .brain.router import router as brain_router
from .memory.knowledge_router import router as knowledge_router
from .connectors.research_router import router as research_router
from .connectors.desktop_access import router as desktop_access_router
from .computer_use import router as computer_use_router, stop_all as stop_computer_use
from .connectors.voice import router as voice_router
from .connectors.github.router import router as github_router
from .chat import discussions
from .chat.router import router as chat_router
from .chat.runs import router as chat_runs_router, interrupt_checkpoints
from .workload.router import router as workload_router
from .agent.router import router as agent_router
from .agent.sandbox_router import router as sandbox_router
from .agent.orchestrator import interrupt_running
from .planner.router import router as planner_router
from .security.router import router as privacy_router
from .connectors.notion.router import router as notion_router
from .connectors.calendar.router import router as calendar_router
from .connectors.email.router import router as email_router
from .agent.software_router import router as software_router  # registers software tools at import
from .imports.router import router as imports_router
from .project_manager.router import router as project_manager_router
from .workload.pace_router import router as pace_router
from .runtime.model_management import router as model_manager_router
from .daily_updates.router import router as daily_updates_router
from .daily_updates import service as daily_service
from .runtime.skill_library import router as skills_router
from .runtime.adaptive_routing import router as adaptive_router
from .memory.hindsight_bridge import router as hindsight_router, background_sync
from .connectors.messaging.router import router as messaging_router
from .connectors.messaging.remote import scheduler as messaging_scheduler
from .connectors.messaging.notifications import scheduler as notification_scheduler

STARTUP_REPORT: dict = {}

async def deferred_start(factory, delay):
    """Stagger optional startup workers so first interactive requests are not
    contending with every encrypted-profile maintenance probe at once."""
    await asyncio.sleep(delay)
    await factory()



def refresh_startup_capabilities() -> None:
    try:
        capability.sync_ledger()
    except Exception as exc:
        print(f"[PODA capability ledger] startup refresh failed: {exc}")
    surface.schedule_startup_rebuild()


@asynccontextmanager
async def lifespan(app: FastAPI):
    STARTUP_REPORT.update(init_database())
    conn = connect()
    try:
        store.ensure_seed(conn)
        interrupt_running(conn)
        interrupt_checkpoints(conn)
        conn.commit()
    finally:
        conn.close()
    discussions.clear_old_caches()
    print(f"[PODA] v{config.VERSION} build {config.BUILD_ID} data={config.DATA_DIR} encryption={STARTUP_REPORT.get('encryption_status', {}).get('database_encrypted_on_disk')}")
    from .brain import learning as brain_learning
    sleep_runner = asyncio.create_task(brain_learning.scheduler(), name="poda-brain-sleep")
    from .brain import training as brain_training
    training_runner = asyncio.create_task(brain_training.scheduler(), name="poda-brain-training")
    runner = asyncio.create_task(deferred_start(daily_service.scheduler,2), name='poda-daily-scheduler')
    from .brain import scheduler as brain_scheduler
    verification_runner=asyncio.create_task(deferred_start(brain_scheduler.scheduler,4),name='poda-verification-scheduler')

    memory_runner = asyncio.create_task(deferred_start(background_sync,6),name='poda-hindsight-sync')
    message_runner = asyncio.create_task(deferred_start(messaging_scheduler,8),name='poda-messaging-scheduler')
    notification_runner = asyncio.create_task(deferred_start(notification_scheduler,10),name='poda-notification-scheduler')
    capability_runner = asyncio.create_task(deferred_start(lambda: asyncio.to_thread(refresh_startup_capabilities),12), name="poda-startup-capabilities")
    try:
        yield
    finally:
        await asyncio.to_thread(brain_training.stop_all)
        training_runner.cancel()
        sleep_runner.cancel()
        runner.cancel()
        verification_runner.cancel()

        memory_runner.cancel()
        message_runner.cancel()
        notification_runner.cancel()
        capability_runner.cancel()
        for running in (training_runner, sleep_runner, runner, verification_runner, memory_runner, message_runner, notification_runner, capability_runner):
            try: await running
            except asyncio.CancelledError: pass
        await asyncio.to_thread(stop_computer_use)
        await asyncio.to_thread(inference.shutdown)


app = FastAPI(title=config.APP_NAME, version=config.VERSION, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.middleware("http")(security_middleware)

for r in (runtime_router, github_router, research_router, desktop_access_router, computer_use_router, voice_router, memory_router, brain_router, chat_router, chat_runs_router, agent_router, sandbox_router, planner_router, pace_router, workload_router, privacy_router, notion_router, calendar_router, email_router, software_router, imports_router, project_manager_router, model_manager_router, daily_updates_router, skills_router, adaptive_router, hindsight_router, knowledge_router, messaging_router):
    app.include_router(r)


@app.get("/")
def index():
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/memory-viewer")
@app.get("/memory-viewer/")
def memory_viewer():
    """The single canonical PODA memory editor. No legacy modal viewer is served."""
    return FileResponse(config.STATIC_DIR / "memory.html")


@app.get("/favicon.ico")
def favicon():
    icon = config.STATIC_DIR / "favicon.svg"
    if icon.exists():
        return FileResponse(icon, media_type="image/svg+xml")
    return Response(status_code=204)


@app.get("/system/startup")
def startup_report():
    return STARTUP_REPORT


app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")
