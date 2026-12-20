"""ППР-Конструктор: запуск программы.

Без аргументов открывается окно. Дополнительные режимы:
    python main.py --selftest   — автотесты (unitest)
    python main.py --check      — проверить базу без окна
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from ppr_builder.database import DatabaseError, load  # noqa: E402
from ppr_builder import __version__  # noqa: E402


def main() -> int:
    args = set(sys.argv[1:])
    if "--selftest" in args:
        import unittest

        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() else 1
    try:
        db = load(ROOT / "data")
    except DatabaseError as error:
        print(f"База повреждена: {error}")
        return 1
    if "--check" in args:
        print(f"ППР-Конструктор {__version__}: база в порядке — {len(db.normatives)} документов, "
              f"{len(db.works)} видов работ, {len(db.factors)} особых условий.")
        return 0
    from ppr_builder.gui import run

    run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
