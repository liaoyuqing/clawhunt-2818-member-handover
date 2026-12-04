from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import events, handover, sop, system
from app.clock import Clock
from app.config import Settings, load_settings
from app.db import build_engine, build_session_factory
from app.errors import install_error_handlers
from app.models import Base
from app.web import router as web_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """装配应用：每次调用得到独立引擎、会话工厂与可控时钟（用例用独立 SQLite 文件）。"""

    resolved = settings or load_settings()
    engine = build_engine(resolved)
    session_factory = build_session_factory(engine)
    clock = Clock()

    if resolved.auto_create_schema:
        Base.metadata.create_all(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if resolved.bootstrap_seed:
            from app.services.seed import ensure_reference_data

            with session_factory() as session:
                ensure_reference_data(session, resolved.org_id, resolved.site_id)
                session.commit()
        yield
        engine.dispose()

    app = FastAPI(
        title="会员空间平台 · 招商交接与入会引导",
        version="1.0.0",
        description=(
            "contract.signed 事件消费 → 交接单 → 领取 → 任务完成 → CRM 在籍会员 / SOP 实例；"
            "本服务只覆盖本单范围，上下游以接口桩对接。"
        ),
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.state.session_factory = session_factory
    app.state.engine = engine
    app.state.clock = clock

    install_error_handlers(app)
    app.include_router(system.router)
    app.include_router(events.router)
    app.include_router(handover.router)
    app.include_router(sop.router)
    app.include_router(web_router)
    return app


app = create_app()
