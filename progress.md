# Mimir Project Progress

> [!IMPORTANT]
> **Agent Instructions:** 
> 1. Always pull from the `main` branch before starting work.
> 2. Always maintain and update this `progress.md` file as you complete tasks.
> 3. Always ask for user approval before pushing.

## Current Status
- Phase 6 (Advanced Context & Memory) implemented successfully.
- Background offline summarization and entity extraction active.
- Core tools framework complete.
- **PDF Engine Integration**: Migrating to `reportlab`-based `PDFEngine` (`teal_corporate` default).
- **Cross-Platform & Storage**: Added `OLLAMA_MODELS` and `PIP_CACHE_DIR` storage override examples in `mimir.env.example` for macOS / External SSD deployment.
- **macOS Guide**: Created [`input_for_development/run_on_mac.md`](file:///d:/VS%20code/Mimir/input_for_development/run_on_mac.md) detailing external SSD setup steps.
- **Interactive Auto-Install**: Updated [`run_platform.py`](file:///d:/VS%20code/Mimir/run_platform.py) to require explicit `[y/N]` user confirmation before downloading/installing Ollama, creating Python venvs, or running `npm install`.
- **Database Upgrade & System Fixes**:
  - Enabled SQLite `PRAGMA foreign_keys=ON`, `WAL` journal mode, `busy_timeout=5000`, and `synchronous=NORMAL` in `backend/app/db.py`.
  - Updated schema and `_migrate_schema` with `messages.workspace_id`, `messages.model_name`, `execution_history` foreign keys (`conversation_id`, `message_id`, `workspace_id`), missing indexes, and unique constraints on `memory(user_id, key)` and `entity_memory(user_id, entity_name)`.
  - Added `_repair_and_backfill_data` and updated `backend/update_db.py` to upgrade `backend/data/assistant.db` (backfilled `workspace_id`, synced `validation_status="passed"` on existing PDF artifact).
  - Wired `SQLiteEpisodicRepository` and `SQLiteEntityRepository` into `MemoryManager` in `pipeline_factory.py`, fixed background summarization/entity extraction model selection in `main.py`, added `EpisodicMemory` upsert by `(user_id, conversation_id)`, and synced `user_name` between `users` and `settings`.
  - Scoped `ManagedFile` lookup by `workspace_id`, honored `workspace.model` in `ReasoningAgent`, recorded `model_name`/`validation_status`/`execution_history` metadata in `DocumentWorkflow`, `ToolAgent`, and `PythonTool` (skipping hidden dotfiles), and removed test-specific prompt overrides from `ContextBuilder` and `ReasoningAgent`.
  - Fixed missing `onNewChat` and `onFocusChatSearch` props on project `ChatRow` in `frontend/src/components/Sidebar.tsx` so `tsc -b && vite build` succeeds.
  - Fixed `PluginLoader` caching request-scoped DB sessions across requests (`backend/runtime/plugin_loader.py`) and isolated `RuntimeCoordinator` `ModelService` bindings using `ContextVar` + explicit request-scoped injection (`backend/runtime/runtime_coordinator.py`, `backend/agents/reasoning_agent.py`, `backend/app/pipeline_factory.py`, `backend/app/api/platform.py`, `backend/app/main.py`).
  - Reduced false-positive `code_generation` routing in `LegacyIntentService` and `IntentAgent` so conversational prompts mentioning `"Python"` or `"programming"` do not force Python tool execution.
  - Documented installed Python packages/stdlib in `PythonTool.description()` (avoiding missing `soundfile` imports), added AST `unexpected indent` healing via `prepare_execution_code()` in `PythonTool`, prevented failed Python runs from registering partial artifacts, added 1-step LLM self-repair in `ToolAgent`, removed duplicate error SSE emission, and preserved streamed assistant content on tool errors in `frontend/src/App.tsx`.
    - Cleanup & optimization: removed broken/unused stubs (`memory_service.py`, `provider_service.py`, unused `extensions` stubs, `ModelsView.tsx`, starter template assets), removed unused `PromptBuilder` / `ExecutionEngine` allocations in `ContextBuilder` and `pipeline_factory.py`, deduplicated `backend/requirements.txt`, and ignored `._*` AppleDouble files in `.gitignore`.
- **Optimization & Architecture Upgrade**:
  - **Cross-Platform GPU Detection**: Updated `GPUService` (`backend/app/services/gpu_service.py`) and `ResourceMonitor` (`backend/runtime/resource_monitor.py`) to detect Apple Silicon Metal (`arm64` unified memory on macOS), Windows CIM/WMIC discrete/integrated GPUs, and Linux NVIDIA/ROCm GPUs alongside existing `nvidia-smi`.
  - **Smarter Lightweight Chat Routing**: Updated `ModelSelector` (`backend/app/services/model_selector.py`) so short, simple conversational queries favor fast lightweight models when installed instead of always picking heavy coding models.
  - **Semantic Memory & RAG**: Implemented `OllamaProvider.get_embeddings`, added `semantic_memory` table + `SQLiteSemanticRepository` in `backend/app/db.py` and `backend/app/repositories/sqlite_repositories.py`, wired vector/keyword retrieval through `MemoryManager` + `ContextBuilder`, and added automatic semantic indexing on file upload (`FileManagerService`) and conversation summarization (`main.py`).
  - **SQLite Workspace Sync & Controls**: Added `projects` table (string UUID PK) and `conversations.is_pinned` / `is_archived`, `/api/projects` CRUD, `/api/conversations/{id}/flags`, `/api/models/pull`, and `DELETE /api/models/{model_name}`; wired into `frontend/src/App.tsx`, `frontend/src/components/SettingsPanel.tsx` (thermal `ollama_keep_alive` timer and `background_memory_enabled` toggle), and `frontend/src/components/ModelDashboardView.tsx` (live pull, update, and delete).
  - **Hardening & Dependency Cleanup**: Integrated `ArtifactValidator` into `PythonTool`, tightened CORS in `backend/app/main.py` to local origins (`MIMIR_CORS_ORIGINS`), added `backend/requirements-dev.txt`, migrated `test_file_prompt_integration.py` off `fpdf` to `PDFEngine` (`reportlab`), removed `fpdf2` from `requirements.txt` / `python_env.py`, deleted dead legacy stubs (`execution_service.py`, `extensions/excel.py`, `extensions/filesystem.py`), migrated FastAPI startup/shutdown to `lifespan` + Pydantic `model_dump()`, added `PromptSection.SEMANTIC_MEMORY` to `prompt_builder.py`, and extracted non-component helpers (`outline.ts`, `attachments.ts`) + fixed `DownloadTray.tsx` for zero `oxlint` warnings.
  - **Live End-to-End Verification**: Verified `/api/system/status` (Apple M5 Metal GPU), `/api/settings` (`ollama_keep_alive`, `background_memory_enabled`), `/api/projects` & conversation pin sync, upload-to-semantic-RAG chat streaming against live Ollama `qwen2.5-coder:7b`, ReportLab PDF download, and Ollama `/api/ps` 100% GPU VRAM offload.


## Technical Debt
- Continue migrating the legacy `build_pipeline` / `orchestrator.py` chat loop tests (`test_chat_simulations.py`, `test_single_chat.py`) when retiring `orchestrator.py`.
