from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SHOT_DIR = REPO_ROOT / "docs" / "screenshots"
CHECK_DIR = REPO_ROOT / "docs" / "checks"

playwright_api = pytest.importorskip("playwright.sync_api")

from tests.e2e.pages.handover_page import HandoverPage  # noqa: E402

COMPANY_ID = "c0a80101-0000-4000-8000-0000000000a1"
CONTRACT_ID = "c0a80101-0000-4000-8000-00000000c001"
TASK_KINDS = ("welcome_pack", "capability_card", "first_month_resource")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def live_server(tmp_path_factory):
    """起一个真实 uvicorn 进程（独立 SQLite 文件），供浏览器走真实 HTTP。"""

    from app.services.seed import ensure_reference_data  # noqa: F401  (导入即注册模型)

    host = socket.gethostname()
    port = _free_port()
    data_dir = tmp_path_factory.mktemp("ui")
    db_file = (data_dir / "ui.db").as_posix()
    env = os.environ.copy()
    env.update(
        {
            "APP_DATABASE_URL": f"sqlite+pysqlite:///{db_file}",
            "APP_BOOTSTRAP": "1",
            "APP_AUTO_CREATE_SCHEMA": "1",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONPATH": str(REPO_ROOT),
        }
    )
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            host,
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    base_url = f"http://{host}:{port}"
    deadline = time.time() + 40
    while time.time() < deadline:
        try:
            resp = httpx.get(f"{base_url}/api/v1/health", timeout=1.5)
            if resp.status_code == 200:
                break
        except Exception:
            time.sleep(0.4)
    else:
        proc.kill()
        raise RuntimeError("uvicorn 未在 40 秒内就绪")
    yield base_url
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def _emit_event(base_url: str) -> None:
    staff = httpx.get(f"{base_url}/api/v1/staff", timeout=10).json()
    ids = {row["code"]: row["id"] for row in staff}
    body = {
        "event_id": "evt-ui-0001",
        "event_type": "contract.signed",
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "data": {
            "contract_id": CONTRACT_ID,
            "company_id": COMPANY_ID,
            "company_name": "示例智造科技（虚构）",
            "industry_direction": "先进制造",
            "sales_consultant_id": ids["SC-2001"],
            "contract_amount_cents": 12800000,
        },
    }
    resp = httpx.post(f"{base_url}/api/v1/events/contract-signed", json=body, timeout=15)
    assert resp.status_code == 200, resp.text


def test_claim_flow_on_workbench_page(live_server):
    """领取页面：浏览器里看到「待会员经理领取」→ 点领取 → 完成三项任务，全程截图。"""

    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    CHECK_DIR.mkdir(parents=True, exist_ok=True)
    _emit_event(live_server)

    steps: list[dict] = []
    with playwright_api.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        workbench = HandoverPage(page, live_server).open()

        # --- 待领取 ---
        badge_before = workbench.badge_text()
        card_before = workbench.card_text()
        steps.append(
            {
                "step": "pending_claim",
                "ticket_status_text": badge_before,
                "opportunity_card": card_before,
                "task_rows": workbench.task_count(),
                "assigned_manager": workbench.assigned_manager(),
            }
        )
        workbench.screenshot(str(SHOT_DIR / "01-handover-pending-claim.png"))

        assert badge_before == "待领取"
        assert "待会员经理领取" in card_before
        assert workbench.task_count() == 3
        assert "示例会员经理甲" in workbench.assigned_manager()

        # --- 已领取 ---
        workbench.claim()
        steps.append(
            {
                "step": "claimed",
                "ticket_status_text": workbench.badge_text(),
                "opportunity_card": workbench.card_text(),
            }
        )
        workbench.screenshot(str(SHOT_DIR / "02-handover-claimed.png"))
        assert workbench.badge_text() == "已领取"
        assert "会员经理已领取" in workbench.card_text()

        # --- 三项任务全部完成后：已完成 ---
        workbench.complete_all_tasks(TASK_KINDS)
        workbench.wait_badge("已完成")
        steps.append(
            {
                "step": "completed",
                "ticket_status_text": workbench.badge_text(),
                "opportunity_card": workbench.card_text(),
            }
        )
        workbench.screenshot(str(SHOT_DIR / "03-handover-completed.png"))
        assert workbench.badge_text() == "已完成"
        assert "交接已完成" in workbench.card_text()

        # --- 页面点击后的接口终态交叉核对 ---
        api_ticket = httpx.get(f"{live_server}/api/v1/handover/tickets", timeout=10).json()[0]
        company = httpx.get(f"{live_server}/api/v1/companies/{COMPANY_ID}", timeout=10).json()
        sop = httpx.get(
            f"{live_server}/api/v1/sop/instances/count",
            params={"company_id": COMPANY_ID},
            timeout=10,
        ).json()
        steps.append(
            {
                "step": "api_cross_check",
                "ticket_status": api_ticket["status"],
                "company_status": company["status"],
                "member_manager_id": company["member_manager_id"],
                "renewal_owner_id": company["renewal_owner_id"],
                "sop_instances": sop["count"],
            }
        )
        browser.close()

    (CHECK_DIR / "ui-e2e-steps.json").write_text(
        json.dumps(steps, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    assert steps[-1]["ticket_status"] == "completed"
    assert steps[-1]["company_status"] == "active_member"
    assert steps[-1]["sop_instances"] == 1
    assert steps[-1]["member_manager_id"] != steps[-1]["renewal_owner_id"]