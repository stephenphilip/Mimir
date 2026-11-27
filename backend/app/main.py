from contextlib import asynccontextmanager
import os
import uuid
from typing import Optional, Generator

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse, HTMLResponse
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.orm import Session

from config.paths import get_paths
from config.settings import get_settings
from runtime.runtime_coordinator import get_runtime


def _load_mimir_env() -> None:
    import os
    from pathlib import Path

    root = get_paths().repo_root
    for name in ("mimir.env", ".env"):
        env_file = root / name
        if not env_file.is_file():
            continue
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
        break


_load_mimir_env()
get_settings.cache_clear()

from .db import SessionLocal, ensure_db_ready
from .repositories.sqlite_repositories import (
    SQLiteConversationRepository,
    SQLiteMemoryRepository,
    SQLiteModelRepository,
    SQLiteSettingRepository,
    SQLiteModelCatalogRepository,
    SQLiteArtifactRepository,
)
from .services.model_service import ModelService
from .pipeline_factory import build_pipeline
from .api.platform import router as platform_router
from .creator.factory import build_creator_engine

# Architectural decision: do NOT init DB or contact Ollama at import time.
# Config is imported above (cheap); dirs/DB/plugins load in lifespan.


def startup_event():
    """
    Fast startup path:
    - configuration (already loaded via imports)
    - ensure directories
    - DB schema/seed only when needed for local metadata
    - installed model metadata from SQLite (no Ollama)
    - plugin manifest metadata (JSON / builtins, no code import)
    Never downloads or preloads models.
    """
    settings = get_settings()
    runtime = get_runtime()

    # Schema + seed so we can read local installed_models rows
    ensure_db_ready()

    db = SessionLocal()
    try:
        model_repo = SQLiteModelRepository(db)
        setting_repo = SQLiteSettingRepository(db)
        catalog_repo = SQLiteModelCatalogRepository(db)
        ms = ModelService(
            model_repo,
            setting_repo,
            catalog_repo=catalog_repo,
            ollama_url=settings.ollama_url,
        )
        runtime.bind_model_service(ms)

        # Optional legacy preload — disabled by default (feature flag)
        if settings.enable_startup_model_preload:
            ms.preload_first_run_models()
        if settings.enable_startup_ollama_sync:
            ms.sync_models_to_db()

        runtime.start()
    finally:
        db.close()
        # Drop request-scoped service; rebound per request that needs Ollama
        runtime.bind_model_service(None)


def shutdown_event():
    """Best-effort idle cleanup. Ollama unload only if a service can be bound."""
    settings = get_settings()
    if not settings.enable_idle_model_unload:
        return

    ensure_db_ready()
    db = SessionLocal()
    try:
        runtime = get_runtime()
        model_repo = SQLiteModelRepository(db)
        setting_repo = SQLiteSettingRepository(db)
        ms = ModelService(model_repo, setting_repo, ollama_url=settings.ollama_url)
        runtime.bind_model_service(ms)
        runtime.unload_other_models(None)
    except Exception:
        pass
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    startup_event()
    try:
        yield
    finally:
        shutdown_event()


app = FastAPI(title="AI-Native Personal Assistant Platform", lifespan=lifespan)
app.include_router(platform_router)

cors_origins_env = os.environ.get("MIMIR_CORS_ORIGINS", "")
cors_origins = (
    [o.strip() for o in cors_origins_env.split(",") if o.strip()]
    if cors_origins_env
    else [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db():
    ensure_db_ready()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/", response_class=HTMLResponse)
def root():
    """
    Backend has no SPA at /. Point operators to the UI and API docs.
    The product UI is served by Vite on :5173.
    """
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Mimir API</title>
  <style>
    :root { color-scheme: dark; }
    body {
      margin: 0; min-height: 100vh; display: grid; place-items: center;
      font-family: "Segoe UI", system-ui, sans-serif;
      background: #0f1115; color: #e8eaed;
    }
    main {
      width: min(36rem, 92vw); padding: 2rem;
      border: 1px solid #2a2f3a; border-radius: 12px; background: #161a22;
    }
    h1 { margin: 0 0 0.35rem; font-size: 1.6rem; }
    p { margin: 0 0 1.25rem; color: #9aa3b2; line-height: 1.5; }
    a {
      display: inline-block; margin: 0.35rem 0.5rem 0.35rem 0;
      padding: 0.55rem 0.9rem; border-radius: 8px; text-decoration: none;
      background: #3b82f6; color: white; font-weight: 600;
    }
    a.secondary { background: #2a2f3a; color: #e8eaed; }
    code { color: #93c5fd; }
  </style>
</head>
<body>
  <main>
    <h1>Mimir API</h1>
    <p>
      This is the FastAPI backend. The chat UI is not served from port 8000.
      Start the frontend (<code>npm run dev</code> in <code>frontend/</code>)
      or use <code>python run_platform.py</code> from the repo root.
    </p>
    <a href="http://localhost:5173">Open Mimir UI</a>
    <a class="secondary" href="/docs">API Docs (Swagger)</a>
    <a class="secondary" href="/api/system/status">System Status</a>
  </main>
</body>
</html>"""


class ChatRequest(BaseModel):
    conversation_id: str
    prompt: str
    workspace_id: Optional[str] = None


class SettingsUpdate(BaseModel):
    user_name: Optional[str] = None
    personality: Optional[str] = None
    theme: Optional[str] = None
    ui_responsive_layout: Optional[str] = None
    prompt_studio_default: Optional[str] = None
    developer_tools_enabled: Optional[str] = None
    show_runtime_task_manager: Optional[str] = None
    ollama_keep_alive: Optional[str] = None
    background_memory_enabled: Optional[str] = None


def stream_with_cleanup(generator, db: Session, conv_id: str = None, runtime = None):
    try:
        for chunk in generator:
            yield chunk
    finally:
        if runtime is not None and hasattr(runtime, "bind_model_service"):
            try:
                runtime.bind_model_service(None)
            except Exception:
                pass
        db.close()
        if conv_id and runtime and hasattr(runtime, 'scheduler'):
            # Trigger background memory extraction tasks (Phase 6)
            def run_background_tasks(cid: str):
                from app.db import SessionLocal
                from agents.summarizer_agent import SummarizerAgent
                from agents.entity_extractor import EntityExtractorAgent
                from app.repositories.sqlite_repositories import (
                    SQLiteConversationRepository,
                    SQLiteEpisodicRepository,
                    SQLiteEntityRepository,
                    SQLiteModelRepository,
                    SQLiteSemanticRepository,
                    SQLiteSettingRepository,
                )
                from app.providers.ollama_provider import OllamaProvider

                bg_db = SessionLocal()
                try:
                    setting_repo = SQLiteSettingRepository(bg_db)
                    bg_enabled = (setting_repo.get_by_key("background_memory_enabled") or "true").strip().lower()
                    if bg_enabled in ("false", "0", "no", "off"):
                        return

                    conv_repo = SQLiteConversationRepository(bg_db)
                    episodic_repo = SQLiteEpisodicRepository(bg_db)
                    entity_repo = SQLiteEntityRepository(bg_db)
                    semantic_repo = SQLiteSemanticRepository(bg_db)
                    model_repo = SQLiteModelRepository(bg_db)
                    installed = [
                        m.name for m in model_repo.get_all_installed() if m.status == "installed"
                    ]
                    if not installed:
                        return
                    bg_model = "llama3.2:1b" if "llama3.2:1b" in installed else installed[0]
                    keep_alive = setting_repo.get_by_key("ollama_keep_alive") or "15m"
                    provider = OllamaProvider(keep_alive=keep_alive)

                    summarizer = SummarizerAgent(conv_repo, episodic_repo, provider, model=bg_model)
                    extractor = EntityExtractorAgent(conv_repo, entity_repo, provider, model=bg_model)

                    try:
                        ep = summarizer.summarize_conversation(cid)
                        summary_text = getattr(ep, "summary", None) or (ep if isinstance(ep, str) else None)
                        if summary_text and str(summary_text).strip():
                            conv_row = conv_repo.get_by_id(cid)
                            ws_id = getattr(conv_row, "workspace_id", None) if conv_row else None
                            source_id = f"conv:{cid}"
                            semantic_repo.delete_by_source(source_id)
                            emb = None
                            try:
                                emb = provider.get_embeddings(str(summary_text))
                            except Exception:
                                emb = None
                            semantic_repo.save(
                                user_id=1,
                                content=str(summary_text).strip(),
                                source_id=source_id,
                                workspace_id=ws_id,
                                embedding=emb,
                            )
                    except Exception as exc:
                        print(f"[Background] Summarizer failed for {cid}: {exc}")
                    try:
                        extractor.extract_entities(cid)
                    except Exception as exc:
                        print(f"[Background] Entity extractor failed for {cid}: {exc}")
                finally:
                    bg_db.close()
            
            runtime.scheduler.submit(f"post_processing_{conv_id}", run_background_tasks, conv_id)


def _build_runtime_for_request(db: Session):
    """
    Bind a request-scoped ModelService to the process-wide RuntimeCoordinator.

    Used by non-chat endpoints (e.g. /api/system/status) that need Ollama
    access but don't require the full inference pipeline.
    For the chat endpoint, use pipeline_factory.build_pipeline() directly.
    """
    settings = get_settings()
    runtime = get_runtime()
    model_repo = SQLiteModelRepository(db)
    setting_repo = SQLiteSettingRepository(db)
    catalog_repo = SQLiteModelCatalogRepository(db)
    ms = ModelService(model_repo, setting_repo, catalog_repo=catalog_repo, ollama_url=settings.ollama_url)
    runtime.bind_model_service(ms)
    return runtime, model_repo, setting_repo, catalog_repo


@app.post("/api/chat")
def chat(req: ChatRequest):
    """
    SSE endpoint — streams intent classification, model selection, LLM content,
    Python execution results, and download progress events.

    Pipeline is constructed by pipeline_factory.build_pipeline() to keep this
    endpoint thin. Phase 4 will swap build_pipeline() for build_agent_runtime().
    """
    ensure_db_ready()
    db = SessionLocal()
    paths = get_paths()
    runtime = get_runtime()

    # Full pipeline construction delegated to factory
    orchestrator = build_pipeline(db, paths, runtime)

    # Ensure conversation record exists before streaming starts
    conv_repo = SQLiteConversationRepository(db)

    if not conv_repo.get_by_id(req.conversation_id):
        conv_repo.create(req.conversation_id, "New Chat", 1, workspace_id=req.workspace_id)

    def _stream():
        for chunk in orchestrator.process_prompt(
            req.conversation_id,
            req.prompt,
            workspace_id=req.workspace_id,
        ):
            yield chunk

    return StreamingResponse(
        stream_with_cleanup(
            _stream(),
            db,
            conv_id=req.conversation_id,
            runtime=runtime
        ),
        media_type="text/event-stream",
    )


@app.get("/api/conversations")
def get_conversations(db: Session = Depends(get_db)):
    conv_repo = SQLiteConversationRepository(db)
    convs = conv_repo.get_all()
    return [{
        "id": c.id,
        "title": c.title,
        "updated_at": c.updated_at,
        "project_id": c.project_id,
        "workspace_id": c.workspace_id,
        "is_pinned": bool(getattr(c, "is_pinned", False)),
        "is_archived": bool(getattr(c, "is_archived", False)),
    } for c in convs]


@app.post("/api/conversations")
def create_conversation(
    project_id: Optional[str] = None,
    workspace_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    if not project_id or project_id == "null":
        project_id = None
    if not workspace_id or workspace_id == "null":
        workspace_id = None
    conv_repo = SQLiteConversationRepository(db)
    conv_id = str(uuid.uuid4())
    conv = conv_repo.create(conv_id, "New Chat", 1, project_id, workspace_id=workspace_id)
    return {
        "id": conv.id,
        "title": conv.title,
        "project_id": conv.project_id,
        "workspace_id": conv.workspace_id,
        "is_pinned": bool(getattr(conv, "is_pinned", False)),
        "is_archived": bool(getattr(conv, "is_archived", False)),
    }


@app.post("/api/conversations/{conv_id}/project")
def update_conversation_project(conv_id: str, project_id: Optional[str] = None, db: Session = Depends(get_db)):
    if not project_id or project_id == "null":
        project_id = None
    conv_repo = SQLiteConversationRepository(db)
    conv_repo.update_project(conv_id, project_id)
    return {"status": "success"}


class ConversationFlagsUpdate(BaseModel):
    is_pinned: Optional[bool] = None
    is_archived: Optional[bool] = None
    title: Optional[str] = None


@app.post("/api/conversations/{conv_id}/flags")
def update_conversation_flags(conv_id: str, body: ConversationFlagsUpdate, db: Session = Depends(get_db)):
    conv_repo = SQLiteConversationRepository(db)
    row = conv_repo.get_by_id(conv_id)
    if not row:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conv_repo.update_flags(conv_id, is_pinned=body.is_pinned, is_archived=body.is_archived)
    if body.title is not None and body.title.strip():
        row.title = body.title.strip()
        db.commit()
    return {
        "status": "success",
        "is_pinned": bool(getattr(row, "is_pinned", False)),
        "is_archived": bool(getattr(row, "is_archived", False)),
        "title": row.title,
    }


@app.delete("/api/conversations/{conv_id}")
def delete_conversation(conv_id: str, db: Session = Depends(get_db)):
    conv_repo = SQLiteConversationRepository(db)
    deleted = conv_repo.delete(conv_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"status": "success"}


@app.get("/api/conversations/{conv_id}/messages")
def get_messages(conv_id: str, db: Session = Depends(get_db)):
    conv_repo = SQLiteConversationRepository(db)
    art_repo = SQLiteArtifactRepository(db)
    messages = conv_repo.get_messages(conv_id)

    result = []
    for msg in messages:
        artifacts = art_repo.get_by_message_id(msg.id)
        result.append({
            "id": msg.id,
            "sender": msg.sender,
            "content": msg.content,
            "created_at": msg.created_at,
            "artifacts": [{
                "id": a.id,
                "artifact_id": getattr(a, "artifact_uuid", None) or a.id,
                "file_name": a.file_name,
                "file_path": a.file_path,
                "file_type": a.file_type,
                "file_size": a.file_size,
                "mime_type": getattr(a, "mime_type", None),
                "provider": getattr(a, "provider", None),
                "workspace_id": getattr(a, "workspace_id", None),
                "status": getattr(a, "status", "ready"),
                "thumbnail": getattr(a, "thumbnail_path", None),
                "created_at": a.created_at.isoformat() if a.created_at else None,
            } for a in artifacts]
        })
    return result


@app.get("/api/settings")
def get_settings_api(db: Session = Depends(get_db)):
    setting_repo = SQLiteSettingRepository(db)
    return setting_repo.get_all()


@app.post("/api/settings")
def update_settings(settings: SettingsUpdate, db: Session = Depends(get_db)):
    setting_repo = SQLiteSettingRepository(db)
    for key, val in settings.model_dump().items():
        if val is None:
            continue
        setting_repo.save(key, str(val))

    mem_repo = SQLiteMemoryRepository(db)
    if settings.user_name is not None:
        mem_repo.save_user_name(1, settings.user_name)

    return {"status": "success"}


@app.get("/api/system/status")
def get_system_status(db: Session = Depends(get_db)):
    """Fetch hardware performance specifications, active download states, and active model lists."""
    runtime, model_repo, setting_repo, catalog_repo = _build_runtime_for_request(db)
    try:
        ms = runtime.model_service
        hw = ms.detect_hardware()
        ms.sync_models_to_db()

        models = model_repo.get_all_installed()
        downloads = model_repo.get_all_downloads()

        return {
            "hardware": hw,
            "installed_models": [{
                "name": m.name,
                "size": m.size,
                "status": m.status
            } for m in models],
            "downloads": [{
                "model_name": dl.model_name,
                "progress": dl.progress,
                "status": dl.status,
                "error": dl.error
            } for dl in downloads]
        }
    finally:
        runtime.bind_model_service(None)


@app.get("/artifacts/{filename}")
def get_artifact(filename: str):
    """Serve generated file downloads (Excel sheets, CSVs, charts)."""
    artifacts_dir = get_paths().artifacts_dir
    file_path = artifacts_dir / filename
    # Prevent path traversal
    try:
        file_path.resolve().relative_to(artifacts_dir.resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="File not found")
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(file_path), filename=filename)
