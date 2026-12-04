from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, sqlite_file_path


def build_engine(settings: Settings):
    url = settings.database_url
    if url.startswith("sqlite"):
        path = sqlite_file_path(url)
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        return create_engine(
            url,
            echo=settings.echo_sql,
            connect_args={"check_same_thread": False},
            future=True,
        )
    connect_args = {}
    if settings.db_schema:
        # 通过连接选项设定 search_path，避免与其他工单共用 public schema
        connect_args["options"] = f"-csearch_path={settings.db_schema}"
    return create_engine(
        url,
        echo=settings.echo_sql,
        pool_pre_ping=True,
        future=True,
        connect_args=connect_args,
    )


def build_session_factory(engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
