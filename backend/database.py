"""Application schema v2 (additive). Corpus and legacy data/app.db are never modified here."""
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import ssl
import threading

from sqlalchemy import (Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Index,
                        Integer, MetaData, Numeric, String, Table, Text, create_engine, event, inspect)
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.engine import URL
from sqlalchemy.pool import StaticPool

from . import config

SCHEMA_VERSION = 2
metadata = MetaData()
long_text = Text().with_variant(LONGTEXT(), "mysql")
options = dict(mysql_engine="InnoDB", mysql_charset="utf8mb4", mysql_collate="utf8mb4_unicode_ci")
users = Table("users", metadata,
    Column("id", Integer, primary_key=True),
    Column("user_name", String(32), nullable=False, unique=True),
    Column("password_hash", String(512), nullable=False),
    Column("role", String(16), nullable=False, default="USER"),
    Column("is_active", Boolean, nullable=False, default=True),
    Column("created_at", DateTime, nullable=False), **options)
sessions = Table("sessions", metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("created_at", DateTime, nullable=False),
    Column("expires_at", DateTime, nullable=False, index=True), **options)
conversations = Table("conversations", metadata,
    Column("id", Integer, primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("title", String(200), nullable=False),
    Column("knowledge_scope", String(32), nullable=False, default="ALL"),
    Column("tutor_style", String(16), nullable=False, default="academic"),
    Column("is_pinned", Boolean, nullable=False, default=False),
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
    Index("ix_conversations_owner_updated", "user_id", "updated_at"), **options)
messages = Table("messages", metadata,
    Column("id", Integer, primary_key=True),
    Column("conversation_id", ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("role", String(16), nullable=False),
    Column("content", long_text, nullable=False),
    Column("sources_json", long_text, nullable=False, default="[]"),
    Column("metadata_json", long_text, nullable=False, default="{}"),
    Column("created_at", DateTime, nullable=False),
    CheckConstraint("role IN ('user', 'assistant')", name="ck_message_role"), **options)

# Additive v2 tables only: no changes to existing auth/history columns or data.
feedback = Table("feedback", metadata,
    Column("assistant_message_id", ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("reaction", String(8), nullable=True), Column("comment", Text, nullable=False, default=""),
    Column("created_at", DateTime, nullable=False), Column("updated_at", DateTime, nullable=False),
    CheckConstraint("reaction IN ('like','dislike') OR reaction IS NULL", name="ck_feedback_reaction"), **options)
usage_daily = Table("usage_daily", metadata,
    Column("namespace", String(64), primary_key=True), Column("usage_day", Date, primary_key=True),
    Column("subject", String(64), primary_key=True), Column("request_count", Integer, nullable=False),
    Column("accounted_usd", Numeric(18,8), nullable=False), Column("updated_at", DateTime, nullable=False), **options)
retrieval_logs = Table("retrieval_logs", metadata,
    Column("request_id", String(64), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("conversation_id", ForeignKey("conversations.id", ondelete="SET NULL")),
    Column("user_message_id", ForeignKey("messages.id", ondelete="SET NULL")),
    Column("assistant_message_id", ForeignKey("messages.id", ondelete="SET NULL")),
    Column("namespace", String(64), nullable=False), Column("usage_day", Date, nullable=False),
    Column("dataset_version", String(64)), Column("embedding_provider", String(32)),
    Column("embedding_model", String(160)), Column("embedding_dimension", Integer),
    Column("faiss_artifact_version", String(64)), Column("faiss_sha256", String(64)),
    Column("llm_provider", String(32)), Column("llm_model", String(160)),
    Column("is_mock", Boolean, nullable=False), Column("status", String(32), nullable=False),
    Column("error_code", String(64)), Column("metadata_json", long_text, nullable=False, default="{}"),
    Column("reserved_usd", Numeric(18,8), nullable=False), Column("usage_cost_usd", Numeric(18,8)),
    Column("accounted_usd", Numeric(18,8), nullable=False),
    Column("created_at", DateTime, nullable=False), Column("updated_at", DateTime, nullable=False),
    Index("ix_research_owner_time", "namespace", "user_id", "created_at"), **options)
chat_leases = Table("chat_leases", metadata,
    Column("request_id", ForeignKey("retrieval_logs.request_id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("namespace", String(64), nullable=False), Column("expires_at", DateTime, nullable=False),
    Index("ix_chat_leases_namespace_expiry", "namespace", "expires_at"), **options)

engine = None
_sqlite_transaction_lock = threading.RLock()


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def utc_now_iso():
    return utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def iso(value):
    return value.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def build_engine():
    if config.DATABASE_BACKEND == "sqlite":
        if config.APP_ENV == "production":
            raise RuntimeError("Production requires MySQL")
        path = config.APP_DB_PATH.resolve()
        if path == (config.DATA_DIR / "app.db").resolve():
            raise RuntimeError("Legacy data/app.db must not be modified; choose a new DEV database")
        path.parent.mkdir(parents=True, exist_ok=True)
        return make_sqlite_engine(URL.create("sqlite+pysqlite", database=str(path)))
    if config.DATABASE_BACKEND != "mysql":
        raise RuntimeError("DATABASE_BACKEND must be mysql or explicit DEV/test sqlite")
    if not all((config.MYSQL_HOST, config.MYSQL_DATABASE, config.MYSQL_USER)):
        raise RuntimeError("Configure MYSQL_HOST, MYSQL_DATABASE and MYSQL_USER")
    args = dict(connect_timeout=10, read_timeout=15, write_timeout=15,
                init_command="SET time_zone = '+00:00'")
    if config.MYSQL_TLS:
        if not config.MYSQL_CA_PATH:
            raise RuntimeError("MYSQL_CA_PATH is required for verified TLS")
        args["ssl"] = ssl.create_default_context(cafile=config.MYSQL_CA_PATH)
    elif config.APP_ENV == "production" or config.MYSQL_HOST not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("TLS may only be disabled for a loopback DEV/test database")
    url = URL.create("mysql+pymysql", username=config.MYSQL_USER, password=config.MYSQL_PASSWORD,
                     host=config.MYSQL_HOST, port=config.MYSQL_PORT, database=config.MYSQL_DATABASE,
                     query={"charset": "utf8mb4"})
    return create_engine(url, connect_args=args, pool_size=3, max_overflow=2,
                         pool_timeout=10, pool_recycle=1800, pool_pre_ping=True,
                         echo=False, hide_parameters=True)


def make_sqlite_engine(url):
    result = create_engine(url, connect_args={"check_same_thread": False},
                           poolclass=StaticPool, hide_parameters=True)
    @event.listens_for(result, "connect")
    def foreign_keys(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
    return result


def get_engine():
    global engine
    if engine is None:
        engine = build_engine()
    return engine


def init_db():
    """Idempotent initialization, no seed, DROP or silent legacy migration."""
    target = get_engine()
    inspector = inspect(target)
    existing = set(inspector.get_table_names())
    for table in metadata.sorted_tables:
        if table.name in existing:
            found = {c["name"] for c in inspector.get_columns(table.name)}
            if not set(table.c.keys()) <= found:
                raise RuntimeError(f"Incompatible application schema: {table.name}; use a fresh database or reviewed migration")
    metadata.create_all(target)


@contextmanager
def get_conn():
    target=get_engine()
    # StaticPool shares one SQLite connection across DEV threads: serialize transactions.
    lock=_sqlite_transaction_lock if target.dialect.name=="sqlite" else nullcontext()
    with lock, target.connect() as conn:
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


if __name__ == "__main__":
    init_db()
    print(f"Application schema v{SCHEMA_VERSION} initialized (no demo accounts)")
