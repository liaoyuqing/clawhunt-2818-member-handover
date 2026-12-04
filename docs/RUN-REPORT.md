# 运行报告（实测）

- 生成时间（UTC）：2026-12-04 16:31:54
- 解释器：Python 3.11.9 / Windows-10-10.0.26300-SP0
- 依赖清单：requirements.txt（本地版本自检退出码 0）

## 命令与结果

| 步骤 | 命令 | 退出码 | 耗时(s) | 关键输出 | 日志 |
| --- | --- | --- | --- | --- | --- |
| deps-check | `python tools/check_deps.py` | 0 | 1.7 | 依赖版本全部匹配 | docs/checks/run-deps-check.log |
| pytest | `python -m pytest -v -p no:cacheprovider` | 0 | 18.5 | 20 passed in 15.10s | docs/checks/run-pytest.log |
| ac-probe | `python tools/ac_probe.py` | 0 | 2.0 | rows=21 passed=21 failed=0 | docs/checks/run-ac-probe.log |
| pytest-pg16 | `APP_TEST_DATABASE_URL=<pg16> python -m pytest -v` | 0 | 109.17 | 19 passed in 109.17s (0:01:49) | docs/checks/run-pytest-pg16.log |

## 产物

- 逐条 AC 对照：docs/checks/ac-states.log（21 行数据）与同值 ac-states.json
- 页面截图：3 张（01-handover-pending-claim.png、02-handover-claimed.png、03-handover-completed.png）
- 页面步骤文本：docs/checks/ui-e2e-steps.json
- 用例条数（collected）：20

## 说明

- 上述日志由 tools/run_checks.py 逐条真实执行后落盘，未做人工编辑。
- 用例默认用临时 SQLite；连 PostgreSQL 16 的跑法与结果见 README 第 3.4 节。
- 页面用例会自起 uvicorn 并用 Chromium 走真实 HTTP，故 pytest 步骤包含浏览器渲染时间。
