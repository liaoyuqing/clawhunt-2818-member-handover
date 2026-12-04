from __future__ import annotations

"""逐条 AC 探针：真实调用服务接口，把「AC / 检查项 / 期望 / 实测 / 证据」写入 docs/checks/ac-states.log。

输出固定五列，任何 AC 不达标时退出码为 1。全部数据为虚构联调数据。
"""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.seed import ensure_reference_data  # noqa: E402

CHECK_DIR = ROOT / "docs" / "checks"
COMPANY_ID = "c0a80101-0000-4000-8000-0000000000a1"
CONTRACT_ID = "c0a80101-0000-4000-8000-00000000c001"

ROWS: list[dict] = []


def record(ac: str, item: str, expected, actual, evidence: str) -> None:
    ok = expected == actual
    ROWS.append(
        {
            "ac": ac,
            "item": item,
            "expected": expected,
            "actual": actual,
            "evidence": evidence,
            "pass": ok,
        }
    )


def build_client() -> TestClient:
    tmp = Path(tempfile.mkdtemp(prefix="ac2818-"))
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{(tmp / 'probe.db').as_posix()}",
        claim_window_hours=48,
        auto_create_schema=True,
        bootstrap_seed=False,
        dev_endpoints_enabled=True,
    )
    app = create_app(settings)
    with app.state.session_factory() as session:
        ensure_reference_data(session, settings.org_id, settings.site_id)
        session.commit()
    return TestClient(app)


def main() -> int:
    CHECK_DIR.mkdir(parents=True, exist_ok=True)
    client = build_client()
    with client:
        staff = {row["code"]: row["id"] for row in client.get("/api/v1/staff").json()}
        record("AC1", "人员基线（2 名会员经理）", 2,
               sum(1 for row in client.get("/api/v1/staff").json() if row["role"] == "member_manager"),
               "api /api/v1/staff")

        event = {
            "event_id": "evt-ac-0001",
            "event_type": "contract.signed",
            "occurred_at": "2026-05-06T02:00:00Z",
            "data": {
                "contract_id": CONTRACT_ID,
                "company_id": COMPANY_ID,
                "company_name": "示例智造科技（虚构）",
                "industry_direction": "先进制造",
                "sales_consultant_id": staff["SC-2001"],
                "contract_signed_at": "2026-05-06T02:00:00Z",
                "contract_amount_cents": 12800000,
            },
        }
        receipt = client.post("/api/v1/events/contract-signed", json=event).json()
        ticket_id = receipt["ticket_id"]

        ticket = client.get(f"/api/v1/handover/tickets/{ticket_id}").json()
        record("AC1", "交接单初始状态", "pending_claim", ticket["status"], "api /handover/tickets/{id}")
        record("AC1", "交接单任务项数", 3, len(ticket["tasks"]), "api /handover/tickets/{id}")
        record("AC1", "任务标题序列", ["欢迎礼包", "能力卡共建", "首月资源推荐"],
               [task["title"] for task in ticket["tasks"]], "api /handover/tickets/{id}")
        record("AC1", "领取前商机卡文案", "待会员经理领取",
               client.get(f"/api/v1/handover/tickets/{ticket_id}/opportunity").json()["label"],
               "api /handover/tickets/{id}/opportunity")

        # 48 小时提醒：先在 47h59m 检查边界
        client.post("/api/v1/clock/advance", json={"hours": 47, "minutes": 59})
        scan0 = client.post("/api/v1/reminders/scan").json()
        record("AC2", "47h59m 时提醒条数", 0, scan0["created"], "api /reminders/scan")
        client.post("/api/v1/clock/advance", json={"minutes": 1})
        scan1 = client.post("/api/v1/reminders/scan").json()
        record("AC2", "48h 整扫描新增提醒", 1, scan1["created"], "api /reminders/scan")
        scan2 = client.post("/api/v1/reminders/scan").json()
        record("AC2", "重复扫描新增提醒", 0, scan2["created"], "api /reminders/scan")
        client.post("/api/v1/clock/advance", json={"hours": 24})
        scan3 = client.post("/api/v1/reminders/scan").json()
        record("AC2", "72h 再扫描新增提醒", 0, scan3["created"], "api /reminders/scan")
        reminders = client.get("/api/v1/reminders", params={"kind": "handover_unclaimed_48h"}).json()
        record("AC2", "48h 未领取提醒总条数", 1, len(reminders), "api /reminders?kind=handover_unclaimed_48h")
        record("AC2", "提醒接收人角色", "supervisor",
               reminders[0]["recipient_role"] if reminders else None, "api /reminders")

        claim = client.post(f"/api/v1/handover/tickets/{ticket_id}/claim", json={"manager_id": staff["MM-1001"]})
        record("AC1", "领取后状态", "claimed", claim.json()["status"], "api POST /handover/tickets/{id}/claim")

        company = client.get(f"/api/v1/companies/{COMPANY_ID}").json()
        record("AC3", "企业 member_manager 写入", staff["MM-1001"], company["member_manager_id"],
               "api /companies/{id}")
        record("AC3", "企业续约负责人（招商顾问）", staff["SC-2001"], company["renewal_owner_id"],
               "api /companies/{id}")
        record("AC3", "两字段互不相同", True,
               company["member_manager_id"] != company["renewal_owner_id"], "api /companies/{id}")
        record("AC3", "企业状态", "active_member", company["status"], "api /companies/{id}")
        record("AC3", "在籍会员列表可见", True,
               any(row["id"] == COMPANY_ID for row in client.get("/api/v1/companies", params={"status": "active_member"}).json()),
               "api /companies?status=active_member")

        sop = client.get("/api/v1/sop/instances", params={"company_id": COMPANY_ID}).json()
        record("AC4", "入会 SOP 实例数（领取后）", 1, len(sop), "api /sop/instances?company_id=...")
        record("AC4", "SOP 模板编码", "NEW_MEMBER_ONBOARDING",
               sop[0]["template_code"] if sop else None, "api /sop/instances")

        for kind in ("welcome_pack", "capability_card", "first_month_resource"):
            done = client.post(
                f"/api/v1/handover/tickets/{ticket_id}/tasks/{kind}/complete",
                json={"operator_id": staff["MM-1001"]},
            )
        record("AC1", "三项任务完成后的状态", "completed", done.json()["status"],
               "api POST /handover/tickets/{id}/tasks/{kind}/complete")
        sop_after = client.get("/api/v1/sop/instances", params={"company_id": COMPANY_ID}).json()
        record("AC4", "任务推进后 SOP 实例数", 1, len(sop_after), "api /sop/instances")

    header = ["AC", "check_item", "expected", "actual", "evidence"]
    lines = [",".join(header)]
    for row in ROWS:
        lines.append(
            ",".join(
                [
                    row["ac"],
                    row["item"],
                    json.dumps(row["expected"], ensure_ascii=False),
                    json.dumps(row["actual"], ensure_ascii=False),
                    row["evidence"],
                ]
            )
        )
    (CHECK_DIR / "ac-states.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (CHECK_DIR / "ac-states.json").write_text(
        json.dumps(ROWS, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    failed = [row for row in ROWS if not row["pass"]]
    print(f"rows={len(ROWS)} passed={len(ROWS) - len(failed)} failed={len(failed)}")
    for row in failed:
        print(f"  MISMATCH {row['ac']} {row['item']}: expected={row['expected']!r} actual={row['actual']!r}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
