"""招商交接与入会引导：初始表结构（含统一业务表字段与软删除）"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def _base_columns() -> list[sa.Column]:
    return [
        sa.Column("org_id", sa.String(length=36), nullable=False),
        sa.Column("site_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "staff",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("display_name", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=24), nullable=False),
        sa.Column("industry_direction", sa.String(length=32), nullable=True),
        *_base_columns(),
    )
    op.create_index("ix_staff_org_id", "staff", ["org_id"])
    op.create_index("ix_staff_site_id", "staff", ["site_id"])

    op.create_table(
        "handover_rule",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("industry_direction", sa.String(length=32), nullable=False),
        sa.Column("member_manager_id", sa.String(length=36), nullable=False),
        sa.Column("supervisor_id", sa.String(length=36), nullable=False),
        *_base_columns(),
        sa.UniqueConstraint("org_id", "industry_direction", name="uq_rule_industry"),
    )
    op.create_index("ix_handover_rule_org_id", "handover_rule", ["org_id"])

    op.create_table(
        "company",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("industry_direction", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("member_manager_id", sa.String(length=36), nullable=True),
        sa.Column("renewal_owner_id", sa.String(length=36), nullable=True),
        sa.Column("contract_signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("member_since", sa.DateTime(timezone=True), nullable=True),
        *_base_columns(),
    )
    op.create_index("ix_company_org_id", "company", ["org_id"])
    op.create_index("ix_company_status", "company", ["status"])

    op.create_table(
        "opportunity",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("company_id", sa.String(length=36), nullable=False),
        sa.Column("stage", sa.String(length=24), nullable=False),
        sa.Column("card_status", sa.String(length=32), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=True),
        sa.Column("claimed_by", sa.String(length=36), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        *_base_columns(),
    )
    op.create_index("ix_opportunity_company_id", "opportunity", ["company_id"])

    op.create_table(
        "handover_ticket",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("contract_id", sa.String(length=36), nullable=False),
        sa.Column("company_id", sa.String(length=36), nullable=False),
        sa.Column("ticket_type", sa.String(length=24), nullable=False),
        sa.Column("title", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("industry_direction", sa.String(length=32), nullable=False),
        sa.Column("assigned_manager_id", sa.String(length=36), nullable=False),
        sa.Column("supervisor_id", sa.String(length=36), nullable=False),
        sa.Column("created_by_event", sa.String(length=64), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminder_count", sa.Integer(), nullable=False, server_default="0"),
        *_base_columns(),
        sa.UniqueConstraint("org_id", "contract_id", name="uq_ticket_contract"),
    )
    op.create_index("ix_handover_ticket_org_id", "handover_ticket", ["org_id"])
    op.create_index("ix_handover_ticket_status", "handover_ticket", ["status"])
    op.create_index("ix_handover_ticket_company_id", "handover_ticket", ["company_id"])

    op.create_table(
        "handover_task",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("ticket_id", sa.String(length=36), sa.ForeignKey("handover_ticket.id"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("done_by", sa.String(length=36), nullable=True),
        *_base_columns(),
    )
    op.create_index("ix_handover_task_ticket_id", "handover_task", ["ticket_id"])

    op.create_table(
        "notification",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("ticket_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=48), nullable=False),
        sa.Column("recipient_id", sa.String(length=36), nullable=False),
        sa.Column("recipient_role", sa.String(length=24), nullable=False),
        sa.Column("subject", sa.String(length=160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("channel", sa.String(length=24), nullable=False),
        sa.Column("fired_at", sa.DateTime(timezone=True), nullable=False),
        *_base_columns(),
        sa.UniqueConstraint("org_id", "ticket_id", "kind", name="uq_notification_ticket_kind"),
    )
    op.create_index("ix_notification_ticket_id", "notification", ["ticket_id"])
    op.create_index("ix_notification_recipient_id", "notification", ["recipient_id"])

    op.create_table(
        "sop_instance",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("template_code", sa.String(length=64), nullable=False),
        sa.Column("template_version", sa.String(length=16), nullable=False),
        sa.Column("company_id", sa.String(length=36), nullable=False),
        sa.Column("ticket_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("current_step", sa.String(length=48), nullable=False),
        *_base_columns(),
        sa.UniqueConstraint("org_id", "template_code", "company_id", name="uq_sop_company"),
    )
    op.create_index("ix_sop_instance_company_id", "sop_instance", ["company_id"])

    op.create_table(
        "event_log",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("event_key", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("consumer", sa.String(length=48), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result", sa.String(length=24), nullable=False),
        sa.Column("ref_id", sa.String(length=36), nullable=True),
        *_base_columns(),
        sa.UniqueConstraint("org_id", "event_type", "event_key", name="uq_event_once"),
    )


def downgrade() -> None:
    for table in (
        "event_log",
        "sop_instance",
        "notification",
        "handover_task",
        "handover_ticket",
        "opportunity",
        "company",
        "handover_rule",
        "staff",
    ):
        op.drop_table(table)