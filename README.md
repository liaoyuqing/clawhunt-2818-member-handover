# clawhunt-2818 · 会员空间平台 · 招商闭环：签约后交接会员经理与入会引导

本仓是工单 2818 的端到端联调用例与最小可运行服务：消费 `contract.signed` 事件 → 在工作台 `/handover`
生成「入会引导」交接单（欢迎礼包 / 能力卡共建 / 首月资源推荐 3 项任务）→ 会员经理领取 → 完成能力卡共建，
并验证 CRM 企业字段、48 小时未领取提醒、「新会员入会」SOP 实例。

- 技术栈：Python 3.11 / FastAPI / SQLAlchemy 2 / Alembic；测试 pytest + httpx（同步 ASGI 与真实 uvicorn 两种），
  领取页面用 Playwright（Chromium）。
- 测试数据全部虚构（企业名带「（虚构）」，人员为「示例会员经理甲/乙」），不含任何真实主体信息。
- 依赖的其他工单（S3-SALES 业务员工作台、S2-CRM 核心对象、S3-SOP SOP 引擎）本仓用本地接口桩模拟，
  对接点见文末「对接点」一节。

## 1. 依赖与环境

```bash
python -m venv .venv
. .venv/Scripts/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium   # 仅跑页面用例时需要
```

版本下限：Python 3.11。`requirements.txt` 锁定实测版本（FastAPI 0.115.6、SQLAlchemy 2.0.36、Alembic 1.14.0、
pytest 8.4.2、pytest-asyncio 1.5.0、httpx 0.27.2、playwright 1.64.1）。

数据库：默认 SQLite（零配置，用例各用独立临时文件）；也可指向 PostgreSQL 16，表结构由 Alembic 迁移创建。
连接串只从环境变量读取，仓库内不存任何账号口令。

| 环境变量 | 作用 | 缺省 |
| --- | --- | --- |
| `APP_DATABASE_URL` | 服务运行库；支持 `postgresql+psycopg://…` 与 `sqlite+pysqlite:///…` | 仓库内 `var/app.db` |
| `APP_DB_SCHEMA` | PostgreSQL 专用 schema 隔离（多工单共用一个实例时避免写 public） | 空（用连接默认） |
| `APP_ORG_ID` / `APP_SITE_ID` | 统一业务表的组织与站点标识 | 内置固定 UUID |
| `APP_CLAIM_WINDOW_HOURS` | 未领取提醒阈值（小时） | 48 |
| `APP_BOOTSTRAP` | 启动时写入人员与交接规则基线 | 0 |
| `APP_TEST_DATABASE_URL` | 用例指向外部库（不设则用例用临时 SQLite） | 空 |

## 2. 起服务

```bash
export APP_BOOTSTRAP=1
python -m uvicorn app.main:app --port 8080
```

预期输出（节选）：`Application startup complete.`（默认只监听本机回环，需要外部访问时自行加 `--host`）；
`GET /api/v1/health` 返回 `{"status":"ok","service":"member-space-handover"}`。
工作台页面：`/handover`（可用 `?as_code=MM-1002` 切换操作人身份，仅联调期使用）。

PostgreSQL 16 上跑迁移：

```bash
export APP_DATABASE_URL='postgresql+psycopg://<user>:<password>@<host>:<port>/<db>'
export APP_DB_SCHEMA='pid2818_handover'
python -m alembic upgrade head      # 预期末行：Running upgrade  -> 0001_initial, …
```

实测环境为 PostgreSQL 16.16（`select version()` 前缀 `PostgreSQL 16.16 on x86_64-pc-linux-gnu`），
迁移在独立 schema `pid2818_handover` 内建 9 张表，未触碰同实例的 public schema。

## 3. 逐条测试与预期输出

### 3.1 全量用例

```bash
python -m pytest -q
```

预期：`20 passed`，退出码 0（15 条接口/状态机用例 + 4 条闭环端到端用例 + 1 条 Playwright 页面用例）。

| 用例文件 | 条数 | 覆盖 |
| --- | --- | --- |
| `tests/test_ac1_state_flow.py` | 4 | AC1：pending_claim → claimed → completed 三态流转、三项任务、反向状态机、事件幂等 |
| `tests/test_ac2_reminder.py` | 4 | AC2：47h59m 不提醒 / 48h 提醒恰 1 条 / 重复扫描与 72h 不新增 / 已领取不提醒 |
| `tests/test_ac3_fields.py` | 4 | AC3：member_manager 与 renewal_owner 两字段、在籍会员列表、越权领取被拒、按产业方向派单 |
| `tests/test_ac4_sop.py` | 3 | AC4：SOP 实例数恰为 1、任务推进不新增实例、领取前实例数为 0 |
| `tests/e2e/test_handover_closed_loop.py` | 4 | 闭环：同一条轨迹上一次走完四个验收点（`-k states/reminder/fields/sop` 可单跑） |
| `tests/test_ui_handover_page.py` | 1 | 领取页面：Playwright（页面对象 `tests/e2e/pages/handover_page.py`）真实点击领取与完成三项任务，三步截图 |

### 3.2 逐条 AC 的机器可读对照

```bash
python tools/ac_probe.py
```

预期：`rows=21 passed=21 failed=0`，退出码 0；同时写 `docs/checks/ac-states.log`（五列 CSV：
AC / check_item / expected / actual / evidence）与 `docs/checks/ac-states.json`。

### 3.3 页面用例

```bash
python -m pytest -q tests/test_ui_handover_page.py
```

用例自起 uvicorn（随机空闲端口、主机名寻址），浏览器走真实 HTTP：断言领取前「待领取 / 商机卡：待会员经理领取」、
领取后「已领取 / 商机卡：会员经理已领取」、三项任务完成后「已完成 / 商机卡：交接已完成」，
产图 `docs/screenshots/01-handover-pending-claim.png`、`02-handover-claimed.png`、`03-handover-completed.png`，
并把每步文本状态写入 `docs/checks/ui-e2e-steps.json`（与截图同值）。

### 3.4 可选：在 PostgreSQL 16 上跑同一套用例

```bash
export APP_TEST_DATABASE_URL='postgresql+psycopg://<user>:<password>@<host>:<port>/<db>'
export APP_DB_SCHEMA='pid2818_handover'
python -m pytest -q --ignore=tests/test_ui_handover_page.py
```

预期：`19 passed`（15 条接口用例 + 4 条闭环用例，页面用例跳过），退出码 0。用例首次运行会自动跑 Alembic 迁移，之后每个用例前 TRUNCATE 本 schema 的 9 张表。

## 4. 交付物清单

| 路径 | 内容 |
| --- | --- |
| `app/` | FastAPI 服务：事件消费、交接单状态机、提醒扫描、CRM 字段与 SOP 实例 |
| `app/web.py` + `templates/handover.html` | 工作台 `/handover` 页面（服务端渲染 + 原生 fetch 调接口） |
| `alembic/versions/0001_initial.py` | 9 张业务表的初始迁移（含 id/org_id/site_id/created_at/created_by/updated_at/deleted_at） |
| `tests/` | 20 条用例（pytest + httpx + Playwright），含 `tests/e2e/` 闭环与页面对象 |
| `tools/ac_probe.py` | 逐 AC 探针，产出 `docs/checks/ac-states.log` |
| `docs/screenshots/` | 3 张领取流程截图 |
| `docs/checks/` | `ac-states.log`、`ac-states.json`、`ui-e2e-steps.json`、`run-*.log` 运行报告 |
| `docs/RUN-REPORT.md` | 实测运行报告（命令、退出码、用例数、环境） |

## 5. 对接点（依赖工单的接口桩）

| 依赖 | 本仓桩 | 真实对接点 |
| --- | --- | --- |
| S3-SALES 业务员工作台 | `POST /api/v1/events/contract-signed` 接收事件信封；`opportunity` 表存商机卡状态 | 事件总线改为订阅 `contract.signed`；商机卡文案由 SALES 工作台按 `card_status` 渲染 |
| S2-CRM 核心对象 | `company` 表（status / member_manager_id / renewal_owner_id） | 换成 CRM 的企业服务调用，字段语义一致 |
| S3-SOP SOP 引擎 | `sop_instance` 表 + `POST` 领取时落一条 `NEW_MEMBER_ONBOARDING` 实例 | 改为调用 SOP 引擎的实例创建接口，幂等键 `(org_id, template_code, company_id)` |

Mock 边界：不连外部服务、不发真实通知（提醒只落 `notification` 表，channel=inbox），
时钟通过 `/api/v1/clock/{set,advance}` 可控，便于复现 48 小时边界；这些联调端点（含 `/api/v1/system/reset`）默认关闭，需要时以 `APP_DEV_ENDPOINTS=1` 启动，生产不暴露。

## 6. 已知边界

1. 页面是服务端渲染的单页工作台，用于验证领取交互与状态文案，不是完整前端工程（TDesign 组件库未引入）。
2. 未接真实事件总线与消息队列，事件通过 HTTP 入口投递；生产需替换为订阅消费并提供消费位点。
3. 提醒只写站内信表，短信/企业微信通道未接。
4. 只实现本单范围的招商交接闭环，未实现会员权益、账单等其余工单内容。
