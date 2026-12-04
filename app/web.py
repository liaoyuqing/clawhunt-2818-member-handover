from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.config import Settings
from app.deps import get_session, get_settings
from app.models import Staff
from app.services.handover import list_tickets

router = APIRouter(tags=["workbench"])

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))

ROLE_LABELS = {
    C.ROLE_MEMBER_MANAGER: "会员经理",
    C.ROLE_SALES_CONSULTANT: "招商顾问",
    C.ROLE_SUPERVISOR: "运营主管",
}


def _pick_viewer(session: Session, org_id: str, as_code: str | None) -> Staff | None:
    """按 as_code 选操作人，默认取第一个会员经理（联调期用于切换身份）。"""

    rows = session.scalars(
        select(Staff).where(Staff.org_id == org_id, Staff.deleted_at.is_(None))
    ).all()
    by_code = {row.code: row for row in rows}
    if as_code and as_code in by_code:
        return by_code[as_code]
    return by_code.get("MM-1001") or (rows[0] if rows else None)


@router.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/handover", status_code=307)


@router.get("/handover", response_class=HTMLResponse)
def handover_page(
    request: Request,
    as_code: str | None = Query(default=None, description="联调期切换操作人，例如 MM-1002"),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    """工作台 /handover 页面：服务端渲染交接单，按钮走 JSON 接口后整页刷新。"""

    viewer = _pick_viewer(session, settings.org_id, as_code)
    tickets = list_tickets(session, settings.org_id)
    prepared = []
    for ticket in tickets:
        is_manager = viewer is not None and viewer.id == ticket.assigned_manager_id
        prepared.append(
            ticket.model_copy(
                update={
                    "can_claim": bool(is_manager and ticket.status == C.TICKET_PENDING_CLAIM),
                    "can_complete": bool(is_manager and ticket.status == C.TICKET_CLAIMED),
                }
            )
        )
    return templates.TemplateResponse(
        request=request,
        name="handover.html",
        context={
            "viewer": viewer,
            "viewer_role_label": ROLE_LABELS.get(viewer.role, viewer.role) if viewer else "",
            "tickets": prepared,
        },
    )
