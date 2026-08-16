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




## Technical Debt
- **`fpdf` library**: Kept for backward compatibility during the `reportlab` migration. Should be completely removed in the future.
