from __future__ import annotations

"""依赖自检：按 requirements.txt 的版本约束逐个 import 并核对版本，不需要联网。

输出每行 "<包名> <期望> <实际> ok|mismatch"，任一不满足则退出 1。
"""

import importlib
import importlib.metadata
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (distribution 名, import 名, 读取版本的属性)
PACKAGES = [
    ("fastapi", "fastapi", "__version__"),
    ("uvicorn", "uvicorn", "__version__"),
    ("SQLAlchemy", "sqlalchemy", "__version__"),
    ("alembic", "alembic", "__version__"),
    ("psycopg[binary]", "psycopg", "__version__"),
    ("pydantic", "pydantic", "VERSION"),
    ("jinja2", "jinja2", "__version__"),
    ("httpx", "httpx", "__version__"),
    ("pytest", "pytest", "__version__"),
    ("pytest-asyncio", "pytest_asyncio", "__version__"),
    ("playwright", "playwright", "__version__"),  # 无 __version__，回落到包元数据
]


def expected_versions() -> dict:
    """从 requirements.txt 读 == 锁定的版本，保持单一真源。"""

    result: dict = {}
    for raw in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "==" not in line:
            continue
        name, version = line.split("==", 1)
        clean = name.split("[", 1)[0].strip().lower()
        result[clean] = version.strip()
    return result


def main() -> int:
    expected = expected_versions()
    failures = 0
    for dist, module_name, attr in PACKAGES:
        want = expected.get(dist.split("[", 1)[0].lower(), "-")
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:
            print(dist + " " + want + " MISSING " + type(exc).__name__)
            failures += 1
            continue
        actual = getattr(module, attr, None)
        if actual is None:
            # playwright 等包不暴露 __version__，用安装元数据兜底
            try:
                actual = importlib.metadata.version(dist.split("[", 1)[0])
            except importlib.metadata.PackageNotFoundError:
                actual = "-"
        if isinstance(actual, tuple):
            actual = ".".join(str(part) for part in actual)
        status = "ok" if str(actual) == want else "mismatch"
        if status != "ok":
            failures += 1
        print(dist + " " + want + " " + str(actual) + " " + status)
    print("python " + sys.version.split()[0])
    print("packages=" + str(len(PACKAGES)) + " failures=" + str(failures))
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
