from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from app.services.seed import ensure_reference_data  # noqa: E402

FIXTURE_CONTRACT_ID = "c0a80101-0000-4000-8000-00000000c001"
FIXTURE_COMPANY_ID = "c0a80101-0000-4000-8000-0000000000a1"
FIXTURE_COMPANY_NAME = "示例智造科技（虚构）"
FIXTURE_DIRECTION = "先进制造"
FIXTURE_SALES_CODE = "SC-2001"
FIXTURE_MANAGER_CODE = "MM-1001"
OTHER_MANAGER_CODE = "MM-1002"


EXTERNAL_DB_ENV = "APP_TEST_DATABASE_URL"


def _settings(tmp_path: Path, name: str) -> Settings:
    """默认用临时 SQLite；设置 APP_TEST_DATABASE_URL 时改用该库（例如 PG 16 实例）。"""

    external = (os.getenv(EXTERNAL_DB_ENV) or "").strip()
    if external:
        return Settings(
            database_url=external,
            claim_window_hours=48,
            auto_create_schema=False,
            bootstrap_seed=False,
            echo_sql=False,
            db_schema=(os.getenv("APP_DB_SCHEMA") or "").strip() or None,
            dev_endpoints_enabled=True,
        )
    db_path = (tmp_path / f"{name}.db").as_posix()
    return Settings(
        database_url=f"sqlite+pysqlite:///{db_path}",
        claim_window_hours=48,
        auto_create_schema=True,
        bootstrap_seed=False,
        echo_sql=False,
        dev_endpoints_enabled=True,
    )


_MIGRATED: set[str] = set()


def _run_migrations_once(settings: Settings) -> None:
    """连外部库时先跑一遍 Alembic 迁移（表结构来自迁移而不是 create_all）。"""

    key = f"{settings.database_url}|{settings.db_schema}"
    if key in _MIGRATED:
        return
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    os.environ["APP_DATABASE_URL"] = settings.database_url
    if settings.db_schema:
        os.environ["APP_DB_SCHEMA"] = settings.db_schema
    command.upgrade(cfg, "head")
    _MIGRATED.add(key)


def _truncate_all(engine, schema: str | None) -> None:
    from sqlalchemy import text

    names = [
        "handover_task",
        "handover_ticket",
        "notification",
        "sop_instance",
        "opportunity",
        "event_log",
        "company",
        "handover_rule",
        "staff",
    ]
    if schema:
        ident = ", ".join(f'"{schema}"."{n}"' for n in names)
    else:
        ident = ", ".join(f'"{n}"' for n in names)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {ident} RESTART IDENTITY CASCADE"))


@pytest.fixture
def app(tmp_path: Path):
    settings = _settings(tmp_path, "handover")
    external = bool((os.getenv(EXTERNAL_DB_ENV) or "").strip())
    if external:
        # 外部库（PG 16）：表结构由 Alembic 迁移建好，这里只清数据，保证用例互不污染
        _run_migrations_once(settings)
        probe = create_app(settings)
        _truncate_all(probe.state.engine, settings.db_schema)
        probe.state.engine.dispose()

    application = create_app(settings)
    with application.state.session_factory() as session:
        ensure_reference_data(
            session, application.state.settings.org_id, application.state.settings.site_id
        )
        session.commit()
    return application


@pytest_asyncio.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


async def staff_ids(client: AsyncClient) -> dict[str, str]:
    resp = await client.get("/api/v1/staff")
    resp.raise_for_status()
    return {row["code"]: row["id"] for row in resp.json()}


async def emit_contract_signed(
    client: AsyncClient,
    event_id: str = "evt-2818-0001",
    company_id: str = FIXTURE_COMPANY_ID,
    company_name: str = FIXTURE_COMPANY_NAME,
    direction: str = FIXTURE_DIRECTION,
    contract_id: str = FIXTURE_CONTRACT_ID,
) -> dict:
    ids = await staff_ids(client)
    body = {
        "event_id": event_id,
        "event_type": "contract.signed",
        "occurred_at": "2026-05-06T02:00:00Z",
        "data": {
            "contract_id": contract_id,
            "company_id": company_id,
            "company_name": company_name,
            "industry_direction": direction,
            "sales_consultant_id": ids[FIXTURE_SALES_CODE],
            "contract_signed_at": "2026-05-06T02:00:00Z",
            "contract_amount_cents": 12800000,
        },
    }
    resp = await client.post("/api/v1/events/contract-signed", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.fixture
def fixture_ids() -> dict[str, str]:
    return {
        "contract_id": FIXTURE_CONTRACT_ID,
        "company_id": FIXTURE_COMPANY_ID,
        "company_name": FIXTURE_COMPANY_NAME,
        "direction": FIXTURE_DIRECTION,
        "manager_code": FIXTURE_MANAGER_CODE,
        "other_manager_code": OTHER_MANAGER_CODE,
        "sales_code": FIXTURE_SALES_CODE,
    }


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch):
    """用例不读真实环境里的数据库地址，避免误连外部实例。"""

    monkeypatch.delenv("APP_DATABASE_URL", raising=False)
    yield
