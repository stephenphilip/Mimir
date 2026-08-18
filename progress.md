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
- **PDF Engine Integration**: Migrating to `reportlab`-based `PDFEngine` (`teal_corporate` default). Branch checked out and successfully verified (including frontend and backend server verification).
- **Cross-Platform & Storage**: Added `OLLAMA_MODELS` and `PIP_CACHE_DIR` storage override examples in `mimir.env.example` for macOS / External SSD deployment.
- **macOS Guide**: Created [`input_for_development/run_on_mac.md`](file:///d:/VS%20code/Mimir/input_for_development/run_on_mac.md) detailing external SSD setup steps.
- **Streamlined Platform Startup**: Updated [`run_platform.py`](file:///c:/Users/steph/.gemini/antigravity-ide/scratch/Mimir/run_platform.py) so it boots directly into backend & frontend without CLI prompts. If Ollama is not installed, it opens the browser UI directly to the Onboarding Wizard. If Ollama is installed but not running, it starts the background daemon and launches directly to the Home dashboard.
- **Interactive Frontend Onboarding & Backend Setup**:
  - Implemented unified backend `auto-setup` pipeline (`SetupService.start_auto_setup()`) orchestrating Ollama detection/install, service daemon ignition, model pull (`llama3.2:1b`), and SQLite database synchronization in a single resilient background thread.
  - Fixed `/api/system/ollama-status` returning hardcoded mock dictionary to report live Ollama installation, port status, and model status dynamically.
  - Added robust streaming for Ollama model pulls with 600s socket timeouts and layer progress calculations to prevent midway stoppages.
  - Built interactive full-screen `OnboardingWizard` featuring Auto-Drive Setup, 3-step Manual Co-Pilot, and interactive companion games (Neon Snake, AI Trivia Challenge, and AI Facts Desk).
  - Integrated Onboarding Wizard re-launcher into Settings for on-demand inspection.




## Technical Debt
- **`fpdf` library**: Kept for backward compatibility during the `reportlab` migration. Should be completely removed in the future.
