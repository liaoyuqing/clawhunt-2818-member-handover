"""工作台 /handover 页面的页面对象：把选择器与动作收在一处，用例只写业务流程。

提案里承诺的 `tests/e2e/pages/handover_page.py` 即本文件；页面相关选择器与
`data-testid` 约定都只在这里出现，页面改版时只改这一处。
"""

from __future__ import annotations

from playwright.sync_api import Page


class HandoverPage:
    """会员空间平台 · 招商交接工作台（服务端渲染单页 + 原生 fetch 调接口）。"""

    # 页面上的稳定锚点（templates/handover.html 内的 data-testid）
    VIEWER = "[data-testid='viewer']"
    COUNT = "[data-testid='handover-count']"
    TICKET_STATUS = "[data-testid='ticket-status']"
    TICKET_TITLE = "[data-testid='ticket-title']"
    COMPANY_NAME = "[data-testid='company-name']"
    OPP_CARD = "[data-testid='opp-card']"
    ASSIGNED_MANAGER = "[data-testid='assigned-manager']"
    CLAIM_BUTTON = "[data-testid='claim-ticket']"
    TASK_ROWS = "ul.tasks li"

    def __init__(self, page: Page, base_url: str) -> None:
        self.page = page
        self.base_url = base_url.rstrip("/")

    # ---- 导航 ----

    def open(self, as_code: str | None = None) -> "HandoverPage":
        """打开工作台；as_code 可切换联调身份（默认取第一个会员经理）。"""

        url = self.base_url + "/handover"
        if as_code:
            url += "?as_code=" + as_code
        self.page.goto(url, wait_until="networkidle")
        return self

    # ---- 读取 ----

    def badge_text(self) -> str:
        """交接单状态徽标文案：待领取 / 已领取 / 已完成。"""

        return self.page.inner_text(self.TICKET_STATUS).strip()

    def card_text(self) -> str:
        """商机卡文案：待会员经理领取 / 会员经理已领取 / 交接已完成。"""

        return self.page.inner_text(self.OPP_CARD).strip()

    def company_name(self) -> str:
        return self.page.inner_text(self.COMPANY_NAME).strip()

    def assigned_manager(self) -> str:
        return self.page.inner_text(self.ASSIGNED_MANAGER).strip()

    def task_count(self) -> int:
        return self.page.locator(self.TASK_ROWS).count()

    def task_status_text(self, kind: str) -> str:
        return self.page.inner_text("[data-testid='task-status-" + kind + "']").strip()

    def screenshot(self, path: str) -> None:
        self.page.screenshot(path=path, full_page=True)

    # ---- 动作 ----

    def claim(self) -> "HandoverPage":
        """点「领取交接单」，等到徽标变「已领取」。"""

        self.page.click(self.CLAIM_BUTTON)
        self.wait_badge("已领取")
        return self

    def complete_task(self, kind: str) -> "HandoverPage":
        """点某项任务的「完成」，等该行变成已完成后返回（避开刷新中的旧 DOM）。"""

        self.page.click("[data-testid='complete-" + kind + "']")
        self.page.wait_for_selector("[data-testid='done-" + kind + "']", timeout=20000)
        return self

    def complete_all_tasks(self, kinds: tuple[str, ...]) -> "HandoverPage":
        for kind in kinds:
            self.complete_task(kind)
        return self

    # ---- 等待 ----

    def wait_badge(self, expected: str, timeout: int = 20000) -> None:
        self.page.wait_for_selector(
            self.TICKET_STATUS + ":text('" + expected + "')", timeout=timeout
        )

    def wait_card_contains(self, expected: str, timeout: int = 20000) -> None:
        self.page.wait_for_selector(self.OPP_CARD + ":text('" + expected + "')", timeout=timeout)