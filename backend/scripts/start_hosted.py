"""Provision the hosted database and serve PaperX on Render's assigned port."""

import os
from pathlib import Path
import sys

from alembic import command
from alembic.config import Config


root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

from app.database import engine


def main() -> None:
    os.chdir(root)
    command.upgrade(Config("alembic.ini"), "head")
    sql = (root / "sql" / "enable_passage_retrieval.sql").read_text(encoding="utf-8")
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.exec_driver_sql(sql)
    engine.dispose()
    os.execv(sys.executable, [
        sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0",
        "--port", os.getenv("PORT", "10000"),
    ])


if __name__ == "__main__":
    main()
