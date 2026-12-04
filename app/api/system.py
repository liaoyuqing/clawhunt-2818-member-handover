from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import Clock
from app.config import Settings
from app.deps import get_clock, get_session, get_settings
from app.models import Company, HandoverRule, Staff, SopInstance
from app.schemas import ClockAdvanceRequest, ClockSetRequest, ClockView
from app.services.seed import ensure_reference_data

router = APIRouter(prefix="/api/v1", tags=["system"])


def require_dev_endpoints(settings: Settings = Depends(get_settings)) -> None:
    """联调/用例端点默认关闭；未开启时 /clock/* 与 /system/reset 一律 404。"""

    if not settings.dev_endpoints_enabled:
        raise HTTPException(status_code=404, detail="Not Found")


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "member-space-handover"}


@router.get("/clock", response_model=ClockView)
def get_clock_state(
    clock: Clock = Depends(get_clock),
    settings: Settings = Depends(get_settings),
    _dev: None = Depends(require_dev_endpoints),
) -> ClockView:
    """可控时钟读数；controlled 表示是否被用例拨动过。"""

    return ClockView(now=clock.now(), controlled=clock.controlled)


@router.post("/clock/set", response_model=ClockView)
def set_clock(
    body: ClockSetRequest,
    clock: Clock = Depends(get_clock),
    _dev: None = Depends(require_dev_endpoints),
) -> ClockView:
    clock.set(body.now)
    return ClockView(now=clock.now(), controlled=clock.controlled)


@router.post("/clock/advance", response_model=ClockView)
def advance_clock(
    body: ClockAdvanceRequest,
    clock: Clock = Depends(get_clock),
    _dev: None = Depends(require_dev_endpoints),
) -> ClockView:
    clock.advance(hours=body.hours, minutes=body.minutes)
    return ClockView(now=clock.now(), controlled=clock.controlled)


@router.get("/staff")
def list_staff(
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[dict]:
    rows = session.scalars(
        select(Staff).where(Staff.org_id == settings.org_id, Staff.deleted_at.is_(None))
    ).all()
    return [
        {
            "id": row.id,
            "code": row.code,
            "name": row.display_name,
            "role": row.role,
            "industry_direction": row.industry_direction,
        }
        for row in rows
    ]


@router.get("/handover-rules")
def list_rules(
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[dict]:
    rows = session.scalars(
        select(HandoverRule).where(
            HandoverRule.org_id == settings.org_id,
            HandoverRule.deleted_at.is_(None),
        )
    ).all()
    return [
        {
            "industry_direction": row.industry_direction,
            "member_manager_id": row.member_manager_id,
            "supervisor_id": row.supervisor_id,
        }
        for row in rows
    ]


@router.post("/system/reset")
def reset(
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
    settings: Settings = Depends(get_settings),
    _dev: None = Depends(require_dev_endpoints),
) -> dict:
    """清空业务数据并重建基线（仅供联调与用例使用）。"""

    from app.models import (
        Base,
        EventLog,
        HandoverTask,
        HandoverTicket,
        Notification,
        Opportunity,
    )

    for model in (
        HandoverTask,
        HandoverTicket,
        Notification,
        SopInstance,
        Opportunity,
        EventLog,
        Company,
    ):
        for row in session.scalars(select(model)).all():
            session.delete(row)
    session.flush()
    ensure_reference_data(session, settings.org_id, settings.site_id)
    clock.reset_to_real()
    return {"status": "reset", "now": clock.now()}
