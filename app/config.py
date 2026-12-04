from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_ORG_ID = "11111111-1111-4111-8111-111111111111"
DEFAULT_SITE_ID = "22222222-2222-4222-8222-222222222222"


def _flag(name: str, default: str = "1") -> bool:
    return (os.getenv(name, default) or "").strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    return int(raw)


@dataclass(frozen=True)
class Settings:
    """运行期配置。全部来自环境变量，代码与文档里不写任何连接串口令。"""

    database_url: str
    org_id: str = DEFAULT_ORG_ID
    site_id: str = DEFAULT_SITE_ID
    claim_window_hours: int = 48
    auto_create_schema: bool = True
    bootstrap_seed: bool = False
    echo_sql: bool = False
    # PostgreSQL 专用：联调库上多个工单共用一个实例，用独立 schema 隔离
    db_schema: str | None = None
    # 联调/用例专用端点（/clock/*、/system/reset）：默认关闭，生产不暴露
    dev_endpoints_enabled: bool = False


def load_settings() -> Settings:
    """从环境变量装配配置；未提供 APP_DATABASE_URL 时用仓库内的本地 SQLite 文件。"""

    db_url = (os.getenv("APP_DATABASE_URL") or "").strip()
    if not db_url:
        db_path = REPO_ROOT / "var" / "app.db"
        db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    return Settings(
        database_url=db_url,
        org_id=(os.getenv("APP_ORG_ID") or DEFAULT_ORG_ID).strip(),
        site_id=(os.getenv("APP_SITE_ID") or DEFAULT_SITE_ID).strip(),
        claim_window_hours=_int("APP_CLAIM_WINDOW_HOURS", 48),
        auto_create_schema=_flag("APP_AUTO_CREATE_SCHEMA", "1"),
        bootstrap_seed=_flag("APP_BOOTSTRAP", "0"),
        echo_sql=_flag("APP_ECHO_SQL", "0"),
        db_schema=(os.getenv("APP_DB_SCHEMA") or "").strip() or None,
        dev_endpoints_enabled=_flag("APP_DEV_ENDPOINTS", "0"),
    )


def sqlite_file_path(database_url: str) -> Path | None:
    """返回 SQLite 文件路径（非 SQLite 返回 None），用于建库前创建目录。"""

    prefix = "sqlite+pysqlite:///"
    if not database_url.startswith(prefix):
        return None
    raw = database_url[len(prefix):]
    if not raw or raw == ":memory:":
        return None
    return Path(raw)
