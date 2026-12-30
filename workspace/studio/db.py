from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import DateTime, create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.types import TypeDecorator

from . import config


def now():
    return datetime.now(timezone.utc)


class UTC(TypeDecorator):
    """Times are stored in UTC and always come back timezone-aware."""
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, v, dialect):
        if v is None:
            return None
        if v.tzinfo is None:
            raise ValueError("naive datetime")
        return v.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, v, dialect):
        return v.replace(tzinfo=timezone.utc) if v else None


class Base(DeclarativeBase):
    pass


config.ensure_dirs()
engine = create_engine(f"sqlite:///{config.DB_FILE}", connect_args={"timeout": 30, "check_same_thread": False})


@event.listens_for(engine, "connect")
def _pragmas(c, _):
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA synchronous=NORMAL")


Session = sessionmaker(engine, expire_on_commit=False)


@contextmanager
def session():
    s = Session()
    try:
        yield s
        s.commit()
    except BaseException:
        s.rollback()
        raise
    finally:
        s.close()


def migrate():
    from alembic import command
    from alembic.config import Config
    c = Config()
    c.set_main_option("script_location", str(config.ROOT / "migrations"))
    command.upgrade(c, "head")
