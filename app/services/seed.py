from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.models import Company, HandoverRule, Opportunity, Staff

# 全部为虚构联调数据：机构名、人名、产业方向均非真实主体。
STAFF_SEED = (
    ("MM-1001", "示例会员经理甲", C.ROLE_MEMBER_MANAGER, "先进制造"),
    ("MM-1002", "示例会员经理乙", C.ROLE_MEMBER_MANAGER, "数字创意"),
    ("SC-2001", "示例招商顾问甲", C.ROLE_SALES_CONSULTANT, "先进制造"),
    ("SC-2002", "示例招商顾问乙", C.ROLE_SALES_CONSULTANT, "数字创意"),
    ("SUP-3001", "示例运营主管", C.ROLE_SUPERVISOR, None),
)

# 产业方向 → 会员经理；两名会员经理各管一个方向
RULE_SEED = (
    ("先进制造", "MM-1001"),
    ("数字创意", "MM-1002"),
)


def ensure_reference_data(session: Session, org_id: str, site_id: str) -> None:
    """幂等写入人员与交接规则；已存在则跳过。"""

    existing_codes = set(session.scalars(select(Staff.code)).all())
    for code, name, role, direction in STAFF_SEED:
        if code in existing_codes:
            continue
        session.add(
            Staff(
                org_id=org_id,
                site_id=site_id,
                code=code,
                display_name=name,
                role=role,
                industry_direction=direction,
                created_by="seed",
            )
        )
    session.flush()

    staff_by_code = {row.code: row for row in session.scalars(select(Staff)).all()}
    supervisor = staff_by_code["SUP-3001"]
    existing_rules = set(
        session.scalars(
            select(HandoverRule.industry_direction).where(HandoverRule.org_id == org_id)
        ).all()
    )
    for direction, manager_code in RULE_SEED:
        if direction in existing_rules:
            continue
        session.add(
            HandoverRule(
                org_id=org_id,
                site_id=site_id,
                industry_direction=direction,
                member_manager_id=staff_by_code[manager_code].id,
                supervisor_id=supervisor.id,
                created_by="seed",
            )
        )
    session.flush()


def backfill_contract_signed_companies(session: Session, org_id: str) -> int:
    """前置数据：已签约但还没商机卡的企业补齐商机卡（联调环境一次性对齐）。"""

    signed = session.scalars(
        select(Company).where(
            Company.org_id == org_id,
            Company.status == C.COMPANY_CONTRACT_SIGNED,
            Company.deleted_at.is_(None),
        )
    ).all()
    created = 0
    for company in signed:
        exists = session.scalars(
            select(Opportunity).where(Opportunity.company_id == company.id)
        ).first()
        if exists is not None:
            continue
        session.add(
            Opportunity(
                org_id=company.org_id,
                site_id=company.site_id,
                company_id=company.id,
                stage="contract_signed",
                card_status=C.CARD_PENDING_MANAGER_CLAIM,
                created_by="backfill",
            )
        )
        created += 1
    session.flush()
    return created


def staff_id_by_code(session: Session, code: str) -> str:
    row = session.scalars(select(Staff).where(Staff.code == code)).first()
    if row is None:
        raise KeyError(code)
    return row.id
