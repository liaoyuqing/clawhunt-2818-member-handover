from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import constants as C
from app.config import Settings
from app.deps import get_session, get_settings
from app.models import SopInstance
from app.schemas import SopInstanceView

router = APIRouter(prefix="/api/v1/sop", tags=["sop"])


@router.get("/instances", response_model=list[SopInstanceView])
def list_instances(
    company_id: str | None = Query(default=None),
    template_code: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[SopInstanceView]:
    """SOP 引擎实例列表；本单只断言「新会员入会」实例存在且同企业唯一。"""

    query = select(SopInstance).where(
        SopInstance.org_id == settings.org_id,
        SopInstance.deleted_at.is_(None),
    )
    if company_id:
        query = query.where(SopInstance.company_id == company_id)
    if template_code:
        query = query.where(SopInstance.template_code == template_code)
    rows = session.scalars(query.order_by(SopInstance.started_at)).all()
    return [SopInstanceView.model_validate(row, from_attributes=True) for row in rows]


@router.get("/instances/count")
def count_instances(
    company_id: str | None = Query(default=None),
    template_code: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    query = select(func.count(SopInstance.id)).where(
        SopInstance.org_id == settings.org_id,
        SopInstance.deleted_at.is_(None),
    )
    if company_id:
        query = query.where(SopInstance.company_id == company_id)
    if template_code:
        query = query.where(SopInstance.template_code == template_code)
    return {"count": int(session.scalar(query) or 0)}
