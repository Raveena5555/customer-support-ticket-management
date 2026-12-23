from pathlib import Path

from alembic import command
from alembic.config import Config


def run_migrations() -> None:
    """Bring the database up to the latest schema."""
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "migrations"))
    command.upgrade(cfg, "head")
