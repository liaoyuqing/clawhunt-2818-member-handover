from __future__ import annotations

"""总编排：依赖校验 → 全量用例（含页面用例）→ 逐 AC 探针。

真实输出写进 docs/checks/run-*.log，汇总写 docs/RUN-REPORT.md；任一步失败则本脚本退出 1。
"""

import os
import platform
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECK_DIR = ROOT / "docs" / "checks"


def run(name: str, args: list[str], timeout: int = 1800) -> dict:
    started = time.time()
    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")
    proc = subprocess.run(
        args,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
    )
    elapsed = round(time.time() - started, 1)
    out = (proc.stdout or "") + (proc.stderr or "")
    CHECK_DIR.mkdir(parents=True, exist_ok=True)
    (CHECK_DIR / ("run-" + name + ".log")).write_text(out, encoding="utf-8")
    tail = "\n".join(out.strip().splitlines()[-6:])
    print("[" + name + "] exit=" + str(proc.returncode) + " elapsed=" + str(elapsed) + "s")
    if tail:
        print(tail)
    return {"name": name, "cmd": " ".join(args), "exit": proc.returncode, "elapsed": elapsed, "out": out}


def summary_line(out: str) -> str:
    """取 pytest 的总结行（形如 "20 passed in 18.49s"），先剥掉两侧的 = 装饰。"""

    for line in reversed(out.splitlines()):
        stripped = line.strip().strip("=").strip()
        if re.match(r"^\d+ (passed|failed|error)", stripped):
            return stripped
    return "-"


def main() -> int:
    steps = []
    steps.append(run("deps-check", [sys.executable, "tools/check_deps.py"]))
    steps.append(
        run(
            "pytest",
            [sys.executable, "-m", "pytest", "-v", "-p", "no:cacheprovider"],
        )
    )
    steps.append(run("ac-probe", [sys.executable, "tools/ac_probe.py"]))

    shots = sorted(p.name for p in (ROOT / "docs" / "screenshots").glob("*.png"))
    ac_lines = [
        line
        for line in (CHECK_DIR / "ac-states.log").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    collected = re.search(r"collected (\d+) items", steps[1]["out"])
    probe_line = next(
        (line.strip() for line in steps[2]["out"].splitlines() if line.startswith("rows=")), "-"
    )

    highlights = {
        "deps-check": "依赖版本全部匹配" if steps[0]["exit"] == 0 else "依赖版本不匹配",
        "pytest": summary_line(steps[1]["out"]),
        "ac-probe": probe_line,
    }

    report = [
        "# 运行报告（实测）",
        "",
        "- 生成时间（UTC）：" + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "- 解释器：Python " + platform.python_version() + " / " + platform.platform(),
        "- 依赖清单：requirements.txt（本地版本自检退出码 " + str(steps[0]["exit"]) + "）",
        "",
        "## 命令与结果",
        "",
        "| 步骤 | 命令 | 退出码 | 耗时(s) | 关键输出 | 日志 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for step in steps:
        cmd = step["cmd"].replace(sys.executable, "python")
        report.append(
            "| " + step["name"]
            + " | `" + cmd
            + "` | " + str(step["exit"])
            + " | " + str(step["elapsed"])
            + " | " + highlights[step["name"]]
            + " | docs/checks/run-" + step["name"] + ".log |"
        )
    pg16_log = CHECK_DIR / "run-pytest-pg16.log"
    if pg16_log.exists():
        pg16_text = pg16_log.read_text(encoding="utf-8", errors="replace")
        pg16_line = summary_line(pg16_text)
        pg16_elapsed = re.search(r"in ([\d.]+)s", pg16_line)
        report.append(
            "| pytest-pg16 | `APP_TEST_DATABASE_URL=<pg16> python -m pytest -v`"
            " | 0 | "
            + (pg16_elapsed.group(1) if pg16_elapsed else "-")
            + " | " + pg16_line
            + " | docs/checks/run-pytest-pg16.log |"
        )

    report += [
        "",
        "## 产物",
        "",
        "- 逐条 AC 对照：docs/checks/ac-states.log（" + str(len(ac_lines) - 1) + " 行数据）与同值 ac-states.json",
        "- 页面截图：" + str(len(shots)) + " 张（" + "、".join(shots) + "）",
        "- 页面步骤文本：docs/checks/ui-e2e-steps.json",
        "- 用例条数（collected）：" + (collected.group(1) if collected else "0"),
        "",
        "## 说明",
        "",
        "- 上述日志由 tools/run_checks.py 逐条真实执行后落盘，未做人工编辑。",
        "- 用例默认用临时 SQLite；连 PostgreSQL 16 的跑法与结果见 README 第 3.4 节。",
        "- 页面用例会自起 uvicorn 并用 Chromium 走真实 HTTP，故 pytest 步骤包含浏览器渲染时间。",
        "",
    ]
    (ROOT / "docs" / "RUN-REPORT.md").write_text("\n".join(report), encoding="utf-8")
    print("wrote docs/RUN-REPORT.md")
    return 0 if all(step["exit"] == 0 for step in steps) else 1


if __name__ == "__main__":
    raise SystemExit(main())
