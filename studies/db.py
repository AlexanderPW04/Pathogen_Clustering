"""Database engine, sessions, and migrations for persistent studies."""

import threading
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"
UTC_SESSION = "-c timezone=UTC"  # a PostgreSQL connection option: this connection's time zone is UTC
# Alembic keeps one context for the whole process, so two upgrades at once in one process use each other's
# connection. On an empty PostgreSQL database two first requests then waited for each other without end (seen on
# PostgreSQL 18 with the server's four threads); with this lock they take turns and the second finds nothing to do.
MIGRATING = threading.Lock()


def engine_address(url):
    """The address given to SQLAlchemy and Alembic. Hosting providers hand out postgresql:// or postgres://
    addresses; both are rewritten to postgresql+psycopg://, the driver this project installs (psycopg 3). Every
    other address is used as given. The address may hold a password, so it is never printed or logged."""

    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def sqlite_folder(url):
    """Make the folder of a sqlite:/// database file, so a new database can be created there. Only migrate and
    the engine call this: verify, backup and retention-report refuse a missing database and create nothing."""

    if url.startswith("sqlite:///"):
        path = url[len("sqlite:///"):]
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)


def make_engine(url):
    """An engine; SQLite gets foreign keys, a busy timeout, write-ahead logging for concurrent readers, and
    deleted values overwritten.

    hide_parameters: the message of a failed statement names no value, because Flask logs it and a value can be a
    study's source address (account group D)."""

    url = engine_address(url)
    if url.startswith("sqlite:///"):
        sqlite_folder(url)
        engine = create_engine(url, connect_args={"timeout": 30, "check_same_thread": False}, hide_parameters=True)

        @event.listens_for(engine, "connect")
        def sqlite_settings(connection, _record):
            # SQLAlchemy's documented pysqlite recipe: the driver must not begin transactions itself, so the
            # "begin" event below decides how each transaction starts.
            connection.isolation_level = None
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=30000")
            # A deleted or replaced value is overwritten with zeros. Without this its bytes stay in the file's
            # free space and are copied into later backups; a study's removed source address can hold the
            # secret of a share link (account group D).
            cursor.execute("PRAGMA secure_delete=ON")
            cursor.close()

        @event.listens_for(engine, "begin")
        def sqlite_begin(connection):
            # BEGIN IMMEDIATE takes the write lock at the start, so two commits never interleave (no lost updates).
            connection.exec_driver_sql("BEGIN IMMEDIATE")

        return engine
    if url.startswith("postgresql"):
        # PostgreSQL gives every stored time back in the time zone of the connection. The pages and commands print
        # stored times as UTC without converting them, so each connection asks for UTC, whatever the database
        # server's own setting is (seen on PostgreSQL 18 with a server in another time zone: dates one day off).
        # An options= part in the address itself is replaced by this one (the address Render gives has none).
        return create_engine(url, pool_pre_ping=True, hide_parameters=True, connect_args={"options": UTC_SESSION})
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


def alembic_config(url):
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.set_main_option("sqlalchemy.url", engine_address(url).replace("%", "%%"))
    return config


def migrate(url):
    """Bring the database to the newest schema (safe to run repeatedly); a new SQLite folder is made first."""

    sqlite_folder(url)
    with MIGRATING:
        command.upgrade(alembic_config(url), "head")


class Database:
    """One database: an engine plus a session factory."""

    def __init__(self, url, run_migrations=True):
        url = engine_address(url)
        self.url = url
        if run_migrations:
            migrate(url)
        self.engine = make_engine(url)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    @contextmanager
    def session(self):
        """A session in one transaction: committed on success, rolled back on any error."""

        session = self.sessions()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def dispose(self):
        self.engine.dispose()
