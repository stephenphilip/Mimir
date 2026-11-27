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




## Technical Debt
- **`fpdf` library**: Kept for backward compatibility during the `reportlab` migration. Should be completely removed in the future.
