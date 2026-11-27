"""Upgrade/migrate the Mimir SQLite database to the latest schema and backfill data."""

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db import init_db
from config.paths import get_paths


def main() -> None:
    paths = get_paths()
    init_db()
    print(f"Database updated to latest schema at {paths.database_file}")


if __name__ == "__main__":
    main()
