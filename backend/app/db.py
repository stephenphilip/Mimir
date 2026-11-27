"""SQLAlchemy models and lazy database initialization."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    text,
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship, Session

Base = declarative_base()

# Lazily created — no I/O at import time
_engine = None
_SessionLocal = None
_db_initialized = False


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, default="User")
    created_at = Column(DateTime, default=datetime.utcnow)


class Workspace(Base):
    __tablename__ = "workspaces"
    id = Column(String, primary_key=True, index=True)
    name = Column(String, default="Default Workspace")
    model = Column(String, nullable=True)
    settings_json = Column(Text, nullable=True)
    is_default = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Conversation(Base):
    __tablename__ = "conversations"
    id = Column(String, primary_key=True, index=True)
    title = Column(String, default="New Conversation")
    user_id = Column(Integer, ForeignKey("users.id"))
    project_id = Column(String, nullable=True, index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id"), nullable=True, index=True)
    is_pinned = Column(Integer, default=0)
    is_archived = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(String, ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True, index=True)
    sender = Column(String)  # 'user' or 'assistant'
    content = Column(Text)
    tokens_count = Column(Integer, default=0)
    is_pinned = Column(Integer, default=0)
    model_name = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    conversation = relationship("Conversation", back_populates="messages")
    artifacts = relationship("GeneratedArtifact", back_populates="message", cascade="all, delete-orphan")


class Memory(Base):
    __tablename__ = "memory"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_memory_user_key"),)
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    key = Column(String, index=True)
    value = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)


class Project(Base):
    __tablename__ = "projects"
    id = Column(String, primary_key=True, index=True)
    name = Column(String)
    path = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class InstalledModel(Base):
    __tablename__ = "installed_models"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    status = Column(String)  # 'downloading', 'installed', 'error'
    size = Column(String)
    local_path = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ModelCatalog(Base):
    __tablename__ = "model_catalog"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    base_name = Column(String)
    parameter_size = Column(Float)
    file_size_gb = Column(Float)
    context_limit = Column(Integer, default=8192)
    required_ram_gb = Column(Float)
    required_vram_gb = Column(Float)
    total_layers = Column(Integer, default=32)
    score_reasoning = Column(Float)
    score_coding = Column(Float)
    score_math = Column(Float)
    score_conversational = Column(Float)
    tps_cpu = Column(Float)
    tps_gpu = Column(Float)
    is_active = Column(Integer, default=1)
    release_date = Column(DateTime, default=datetime.utcnow)


class Setting(Base):
    __tablename__ = "settings"
    id = Column(Integer, primary_key=True, index=True)
    key = Column(String, unique=True, index=True)
    value = Column(String)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class GeneratedArtifact(Base):
    __tablename__ = "generated_artifacts"
    id = Column(Integer, primary_key=True, index=True)
    artifact_uuid = Column(String, unique=True, index=True, nullable=True)
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=True)
    workspace_id = Column(String, ForeignKey("workspaces.id"), nullable=True, index=True)
    file_name = Column(String)
    file_path = Column(String)
    file_type = Column(String)
    file_size = Column(Integer)
    mime_type = Column(String, nullable=True)
    provider = Column(String, nullable=True)
    status = Column(String, default="ready")
    thumbnail_path = Column(String, nullable=True)
    # Artifact Intelligence
    original_prompt = Column(Text, nullable=True)
    enhanced_prompt = Column(Text, nullable=True)
    execution_plan_json = Column(Text, nullable=True)
    model_name = Column(String, nullable=True)
    intelligence_json = Column(Text, nullable=True)
    version = Column(Integer, default=1)
    validation_status = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    message = relationship("Message", back_populates="artifacts")


class ManagedFile(Base):
    __tablename__ = "managed_files"
    id = Column(String, primary_key=True, index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id"), index=True)
    file_name = Column(String)
    file_path = Column(String)
    mime_type = Column(String)
    file_size = Column(Integer, default=0)
    source = Column(String, default="upload")  # upload | generated
    pinned = Column(Boolean, default=False)
    extracted_text = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Download(Base):
    __tablename__ = "downloads"
    id = Column(Integer, primary_key=True, index=True)
    model_name = Column(String, unique=True, index=True)
    progress = Column(Float, default=0.0)  # 0.0 to 100.0
    status = Column(String)  # 'pending', 'downloading', 'completed', 'failed'
    error = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ExecutionHistory(Base):
    __tablename__ = "execution_history"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(String, ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True)
    message_id = Column(Integer, ForeignKey("messages.id", ondelete="SET NULL"), nullable=True, index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True, index=True)
    command = Column(String)
    code_content = Column(Text)
    stdout = Column(Text, nullable=True)
    stderr = Column(Text, nullable=True)
    exit_code = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


# ── Phase 1: New memory layer tables (additive — existing tables unchanged) ──

class WorkingMemoryLog(Base):
    """
    Optional debug trace of WorkingMemory contents.

    WorkingMemory itself is ephemeral (per-request, never persisted).
    This table is ONLY written when debug tracing is explicitly enabled.
    In normal production use, this table remains empty.

    Phase 1: Table created on startup, never written.
    Phase 4+: Optional debug mode can write agent intermediate states here.
    """
    __tablename__ = "working_memory_log"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(String, ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=True)
    session_id = Column(String, index=True, nullable=True)   # RuntimeCoordinator session
    key = Column(String)
    value = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)


class EpisodicMemory(Base):
    """
    Episodic memories: AI-generated summaries of past conversation sessions.

    Populated by SummarizerAgent (Phase 6) after a conversation ends.
    Used by MemoryAgent (Phase 4) to inject relevant past session context
    into new conversations without replaying full message history.

    Example: "On 2026-07-20, the user worked on a Python FastAPI project
    and asked for help with JWT authentication."

    Phase 1: Table created on startup, never written.
    Phase 6: SummarizerAgent writes summaries here after conversations end.
    """
    __tablename__ = "episodic_memory"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    conversation_id = Column(String, ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True)
    summary = Column(Text)                          # AI-generated session summary
    topics = Column(Text, nullable=True)            # JSON array: ["fastapi", "jwt", "python"]
    sentiment = Column(String, nullable=True)       # "positive" | "neutral" | "negative"
    importance_score = Column(Float, nullable=True) # 0.0–1.0, set by SummarizerAgent
    created_at = Column(DateTime, default=datetime.utcnow)


class EntityMemory(Base):
    """
    Named entity memory: tracks people, places, projects, and concepts
    the user has mentioned across conversations.

    Examples:
      - entity_name="Mimir Next", entity_type="project"
      - entity_name="Stephen", entity_type="person"
      - entity_name="FastAPI", entity_type="technology"

    Populated by entity extraction in Phase 6.
    Used by MemoryAgent (Phase 4) to inject entity-specific context
    (e.g., "You have discussed the Mimir Next project in 3 previous chats").

    Phase 1: Table created on startup, never written.
    Phase 6: EntityExtractor writes records here during post-conversation processing.
    """
    __tablename__ = "entity_memory"
    __table_args__ = (UniqueConstraint("user_id", "entity_name", name="uq_entity_memory_user_name"),)
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    entity_name = Column(String, index=True)
    entity_type = Column(String)           # "person" | "place" | "project" | "technology" | "concept"
    description = Column(Text, nullable=True)
    attributes = Column(Text, nullable=True)  # JSON: {"language": "Python", "framework": "FastAPI"}
    mention_count = Column(Integer, default=1)
    first_seen_at = Column(DateTime, default=datetime.utcnow)
    last_seen_at = Column(DateTime, default=datetime.utcnow)


class SemanticMemoryRecord(Base):
    """Semantic knowledge chunks (uploaded files, distilled facts) with optional vector embeddings."""
    __tablename__ = "semantic_memory"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True, index=True)
    source_id = Column(String, nullable=True, index=True)
    content = Column(Text)
    embedding_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)



def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
    """Enforce foreign keys and WAL concurrency pragmas on every SQLite connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA synchronous=NORMAL")
    finally:
        cursor.close()


def _get_engine():
    global _engine, _SessionLocal
    if _engine is None:
        from config.paths import get_paths

        paths = get_paths()
        paths.ensure_directories()
        _engine = create_engine(
            paths.database_url,
            connect_args={"check_same_thread": False, "timeout": 30},
        )
        if _engine.dialect.name == "sqlite":
            event.listen(_engine, "connect", _configure_sqlite_connection)
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_engine)
    return _engine


class _SessionLocalProxy:
    """Callable that creates sessions after ensuring the engine exists."""

    def __call__(self) -> Session:
        ensure_db_ready()
        assert _SessionLocal is not None
        return _SessionLocal()


# Backward-compatible name used across the codebase
SessionLocal = _SessionLocalProxy()


# Expose engine as a property-like lazy attribute for rare direct access
def get_engine():
    return _get_engine()


# Compatibility: some code may reference `engine`
class _EngineProxy:
    def __getattr__(self, name):
        return getattr(_get_engine(), name)


engine = _EngineProxy()


def ensure_db_ready() -> None:
    """Create tables and seed defaults on first use only."""
    global _db_initialized
    _get_engine()
    if _db_initialized:
        return
    init_db()
    _db_initialized = True


def _migrate_schema(eng) -> None:
    """Add columns, indexes, and constraints for existing SQLite databases without Alembic."""
    with eng.connect() as conn:
        table_names = set(eng.dialect.get_table_names(conn))

        def _columns(table: str) -> set:
            rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            return {r[1] for r in rows}

        def _add_missing_columns(table: str, cols: dict) -> None:
            if table not in table_names:
                return
            existing = _columns(table)
            for col, col_type in cols.items():
                if col not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))

        _add_missing_columns(
            "generated_artifacts",
            {
                "artifact_uuid": "VARCHAR",
                "workspace_id": "VARCHAR",
                "mime_type": "VARCHAR",
                "provider": "VARCHAR",
                "status": "VARCHAR DEFAULT 'ready'",
                "thumbnail_path": "VARCHAR",
                "original_prompt": "TEXT",
                "enhanced_prompt": "TEXT",
                "execution_plan_json": "TEXT",
                "model_name": "VARCHAR",
                "intelligence_json": "TEXT",
                "version": "INTEGER DEFAULT 1",
                "validation_status": "VARCHAR",
            },
        )
        _add_missing_columns(
            "conversations",
            {
                "workspace_id": "VARCHAR",
                "is_pinned": "INTEGER DEFAULT 0",
                "is_archived": "INTEGER DEFAULT 0",
            },
        )
        # Upgrade empty legacy integer-PK projects table to string-UUID PK matching conversations.project_id
        if "projects" in table_names:
            proj_info = conn.execute(text("PRAGMA table_info(projects)")).fetchall()
            id_col = next((r for r in proj_info if r[1] == "id"), None)
            if id_col and "INT" in str(id_col[2]).upper():
                cnt = conn.execute(text("SELECT COUNT(*) FROM projects")).fetchone()[0]
                if cnt == 0:
                    conn.execute(text("DROP TABLE projects"))
                    conn.execute(
                        text(
                            "CREATE TABLE projects ("
                            "id VARCHAR PRIMARY KEY, "
                            "name VARCHAR, "
                            "path VARCHAR, "
                            "created_at DATETIME, "
                            "updated_at DATETIME)"
                        )
                    )
                    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_projects_id ON projects (id)"))
        _add_missing_columns("managed_files", {"extracted_text": "TEXT"})
        _add_missing_columns(
            "messages",
            {
                "is_pinned": "INTEGER DEFAULT 0",
                "workspace_id": "VARCHAR",
                "model_name": "VARCHAR",
            },
        )
        _add_missing_columns(
            "execution_history",
            {
                "conversation_id": "VARCHAR",
                "message_id": "INTEGER",
                "workspace_id": "VARCHAR",
            },
        )

        # Deduplicate rows before creating unique composite indexes on upgraded DBs
        if "memory" in table_names:
            conn.execute(
                text(
                    "DELETE FROM memory WHERE id NOT IN ("
                    "SELECT MAX(id) FROM memory GROUP BY user_id, key)"
                )
            )
        if "entity_memory" in table_names:
            conn.execute(
                text(
                    "DELETE FROM entity_memory WHERE id NOT IN ("
                    "SELECT MAX(id) FROM entity_memory GROUP BY user_id, entity_name)"
                )
            )

        # Ensure indexes exist even when columns were added via ALTER TABLE
        index_statements = [
            ("conversations", "CREATE INDEX IF NOT EXISTS ix_conversations_workspace_id ON conversations (workspace_id)"),
            ("conversations", "CREATE INDEX IF NOT EXISTS ix_conversations_project_id ON conversations (project_id)"),
            ("generated_artifacts", "CREATE UNIQUE INDEX IF NOT EXISTS ix_generated_artifacts_artifact_uuid ON generated_artifacts (artifact_uuid)"),
            ("generated_artifacts", "CREATE INDEX IF NOT EXISTS ix_generated_artifacts_workspace_id ON generated_artifacts (workspace_id)"),
            ("generated_artifacts", "CREATE INDEX IF NOT EXISTS ix_generated_artifacts_message_id ON generated_artifacts (message_id)"),
            ("messages", "CREATE INDEX IF NOT EXISTS ix_messages_workspace_id ON messages (workspace_id)"),
            ("execution_history", "CREATE INDEX IF NOT EXISTS ix_execution_history_conversation_id ON execution_history (conversation_id)"),
            ("execution_history", "CREATE INDEX IF NOT EXISTS ix_execution_history_message_id ON execution_history (message_id)"),
            ("execution_history", "CREATE INDEX IF NOT EXISTS ix_execution_history_workspace_id ON execution_history (workspace_id)"),
            ("memory", "CREATE UNIQUE INDEX IF NOT EXISTS uq_memory_user_key ON memory (user_id, key)"),
            ("entity_memory", "CREATE UNIQUE INDEX IF NOT EXISTS uq_entity_memory_user_name ON entity_memory (user_id, entity_name)"),
        ]
        for tbl, stmt in index_statements:
            if tbl in table_names:
                conn.execute(text(stmt))

        conn.commit()


def _repair_and_backfill_data(db: Session, paths) -> None:
    """Repair stale/null fields and backfill workspace/token/artifact metadata idempotently."""
    import json
    import uuid
    from pathlib import Path
    from app.utils.tokenizer import count_tokens

    # 1. Backfill conversations.workspace_id -> default workspace
    default_ws = (
        db.query(Workspace).filter(Workspace.is_default.is_(True)).first()
        or db.query(Workspace).order_by(Workspace.created_at.asc()).first()
    )
    if default_ws:
        convs_without_ws = (
            db.query(Conversation).filter(Conversation.workspace_id.is_(None)).all()
        )
        for conv in convs_without_ws:
            conv.workspace_id = default_ws.id

        # Backfill messages.workspace_id from conversation or default workspace
        msgs_without_ws = (
            db.query(Message).filter(Message.workspace_id.is_(None)).all()
        )
        for msg in msgs_without_ws:
            conv = db.query(Conversation).filter(Conversation.id == msg.conversation_id).first()
            msg.workspace_id = (conv.workspace_id if conv and conv.workspace_id else default_ws.id)

    # 2. Backfill missing tokens_count on existing messages
    msgs_missing_tokens = (
        db.query(Message)
        .filter((Message.tokens_count.is_(None)) | (Message.tokens_count <= 0))
        .all()
    )
    for msg in msgs_missing_tokens:
        if msg.content:
            msg.tokens_count = count_tokens(msg.content)

    # 3. Repair generated_artifacts metadata
    artifacts = db.query(GeneratedArtifact).all()
    for art in artifacts:
        if not art.artifact_uuid:
            art.artifact_uuid = str(uuid.uuid4())
        if not art.workspace_id and default_ws:
            art.workspace_id = default_ws.id

        intel = None
        if art.intelligence_json:
            try:
                intel = json.loads(art.intelligence_json)
            except Exception:
                intel = None

        if not art.model_name and isinstance(intel, dict) and intel.get("model"):
            art.model_name = intel["model"]
        if not art.model_name and art.message_id:
            msg = db.query(Message).filter(Message.id == art.message_id).first()
            if msg and msg.model_name:
                art.model_name = msg.model_name

        if art.validation_status in (None, "pending"):
            # Verify file exists and is non-empty in artifacts_dir before marking passed
            candidate = Path(paths.artifacts_dir) / art.file_name
            if candidate.is_file() and candidate.stat().st_size > 0:
                art.validation_status = "passed"
                if isinstance(intel, dict) and intel.get("validation_status") in (None, "pending"):
                    intel["validation_status"] = "passed"
                    art.intelligence_json = json.dumps(intel)

    # 4. Sync users.name <-> settings.user_name
    user_row = db.query(User).filter(User.id == 1).first()
    name_setting = db.query(Setting).filter(Setting.key == "user_name").first()
    if user_row and name_setting:
        if user_row.name == "User" and name_setting.value and name_setting.value != "User":
            user_row.name = name_setting.value
        elif name_setting.value == "User" and user_row.name and user_row.name != "User":
            name_setting.value = user_row.name

    # 5. Keep llama3.2:1b catalog scores up to date on existing DBs
    llama1b = db.query(ModelCatalog).filter(ModelCatalog.name == "llama3.2:1b").first()
    if llama1b and (llama1b.score_reasoning < 65.0 or llama1b.score_conversational < 85.0):
        llama1b.score_reasoning = 65.0
        llama1b.score_conversational = 85.0


def init_db() -> None:
    """Create schema and seed default user/settings (idempotent)."""
    import uuid

    from config.paths import get_paths
    from config.settings import get_settings

    paths = get_paths()
    settings = get_settings()
    paths.ensure_directories()

    eng = _get_engine()
    Base.metadata.create_all(bind=eng)
    _migrate_schema(eng)

    assert _SessionLocal is not None
    db = _SessionLocal()
    try:
        if not db.query(User).first():
            user = User(id=1, name=settings.default_user_name)
            db.add(user)

        defaults = {
            "user_name": settings.default_user_name,
            "personality": settings.default_personality,
            "theme": settings.default_theme,
            "execution_env": str(paths.venv_dir),
            "ollama_keep_alive": "15m",
            "background_memory_enabled": "true",
        }
        for k, v in defaults.items():
            if not db.query(Setting).filter(Setting.key == k).first():
                db.add(Setting(key=k, value=v))

        # Keep execution_env aligned with the venv that has fpdf/pandas
        from config.python_env import resolve_python_executable, venv_dir_for_python

        resolved = venv_dir_for_python(resolve_python_executable())
        env_row = db.query(Setting).filter(Setting.key == "execution_env").first()
        if env_row and env_row.value != str(resolved):
            env_row.value = str(resolved)

        if not db.query(Workspace).first():
            default_ws = Workspace(
                id=str(uuid.uuid4()),
                name="Default Workspace",
                is_default=True,
            )
            db.add(default_ws)

        # Seed Model Catalog
        if not db.query(ModelCatalog).first():
            catalog_seeds = [
                ModelCatalog(
                    name="llama3.2:1b",
                    base_name="llama3.2",
                    parameter_size=1.3,
                    file_size_gb=1.3,
                    context_limit=8192,
                    required_ram_gb=4.0,
                    required_vram_gb=2.0,
                    total_layers=28,
                    score_reasoning=65.0,
                    score_coding=35.0,
                    score_math=40.0,
                    score_conversational=85.0,
                    tps_cpu=12.0,
                    tps_gpu=50.0,
                    is_active=1
                ),
                ModelCatalog(
                    name="llama3.2:3b",
                    base_name="llama3.2",
                    parameter_size=3.2,
                    file_size_gb=2.0,
                    context_limit=8192,
                    required_ram_gb=6.0,
                    required_vram_gb=3.2,
                    total_layers=28,
                    score_reasoning=65.0,
                    score_coding=50.0,
                    score_math=55.0,
                    score_conversational=70.0,
                    tps_cpu=8.5,
                    tps_gpu=38.0,
                    is_active=1
                ),
                ModelCatalog(
                    name="qwen2.5-coder:1.5b",
                    base_name="qwen2.5-coder",
                    parameter_size=1.5,
                    file_size_gb=1.6,
                    context_limit=32768,
                    required_ram_gb=4.0,
                    required_vram_gb=2.2,
                    total_layers=28,
                    score_reasoning=60.0,
                    score_coding=68.0,
                    score_math=62.0,
                    score_conversational=65.0,
                    tps_cpu=10.0,
                    tps_gpu=42.0,
                    is_active=1
                ),
                ModelCatalog(
                    name="qwen2.5-coder:7b",
                    base_name="qwen2.5-coder",
                    parameter_size=7.2,
                    file_size_gb=4.7,
                    context_limit=32768,
                    required_ram_gb=16.0,
                    required_vram_gb=8.0,
                    total_layers=28,
                    score_reasoning=80.0,
                    score_coding=85.0,
                    score_math=82.0,
                    score_conversational=80.0,
                    tps_cpu=4.0,
                    tps_gpu=25.0,
                    is_active=1
                ),
                ModelCatalog(
                    name="gemma2:2b",
                    base_name="gemma2",
                    parameter_size=2.6,
                    file_size_gb=1.6,
                    context_limit=8192,
                    required_ram_gb=6.0,
                    required_vram_gb=3.0,
                    total_layers=26,
                    score_reasoning=63.0,
                    score_coding=45.0,
                    score_math=52.0,
                    score_conversational=68.0,
                    tps_cpu=8.0,
                    tps_gpu=35.0,
                    is_active=1
                ),
                ModelCatalog(
                    name="mistral:7b",
                    base_name="mistral",
                    parameter_size=7.2,
                    file_size_gb=4.1,
                    context_limit=32768,
                    required_ram_gb=16.0,
                    required_vram_gb=8.0,
                    total_layers=32,
                    score_reasoning=72.0,
                    score_coding=55.0,
                    score_math=68.0,
                    score_conversational=75.0,
                    tps_cpu=3.5,
                    tps_gpu=22.0,
                    is_active=1
                )
            ]
            db.bulk_save_objects(catalog_seeds)

        db.flush()
        _repair_and_backfill_data(db, paths)
        db.commit()
    finally:
        db.close()
