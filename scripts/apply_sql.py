r"""把 SQL 脚本应用到保险业务库。

用法（在 agent-service 目录下）：
    .\.venv\Scripts\python.exe scripts\apply_sql.py                       # 默认执行新增险种的脚本
    .\.venv\Scripts\python.exe scripts\apply_sql.py 某个脚本.sql           # 执行指定脚本
    .\.venv\Scripts\python.exe scripts\apply_sql.py --dry-run              # 只解析，不连库
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # agent-service/
sys.path.insert(0, str(ROOT))

DEFAULT_SQL = ROOT.parent / "deploy" / "postgres" / "init" / "03-add-product-categories.sql"


def split_statements(sql: str) -> list[str]:
    """按分号切分语句，先去掉整行注释。

    本项目脚本里没有内联注释、也没有带分号的字符串字面量，简单切分即可。
    """
    lines = [line for line in sql.splitlines() if not line.strip().startswith("--")]
    cleaned = "\n".join(lines)
    return [statement.strip() for statement in cleaned.split(";") if statement.strip()]


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--dry-run"]
    dry_run = "--dry-run" in sys.argv[1:]

    target = Path(args[0]) if args else DEFAULT_SQL
    if not target.is_absolute():
        target = (Path.cwd() / target).resolve()
    if not target.exists():
        print(f"找不到 SQL 文件：{target}")
        return 1

    statements = split_statements(target.read_text(encoding="utf-8"))
    print(f"SQL 文件：{target}")
    print(f"解析出 {len(statements)} 条语句")
    for index, statement in enumerate(statements, 1):
        head = " ".join(statement.split())[:78]
        print(f"  {index}. {head}...")
    if dry_run:
        print("dry-run：未连接数据库")
        return 0

    import psycopg
    from app.core.config import settings

    with psycopg.connect(settings.db.checkpoint_url) as conn:
        with conn.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)
        conn.commit()

        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT category, count(*) FROM products WHERE status = 'active' "
                "GROUP BY category ORDER BY category"
            )
            rows = cursor.fetchall()

    print("\n执行完成，当前产品分布：")
    total = 0
    for category, count in rows:
        print(f"  {category:<18} {count:>3} 款")
        total += count
    print(f"  {'合计':<17} {total:>3} 款")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())