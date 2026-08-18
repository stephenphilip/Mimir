import os
import sys
import subprocess
import time
import shutil
import urllib.request
import tempfile
import json
import threading
import socket
from pathlib import Path
from typing import Dict, Any, Optional

from config.paths import get_paths

OLLAMA_API_LATEST = "https://api.github.com/repos/ollama/ollama/releases/latest"
OLLAMA_DOWNLOAD = {
    "win32":  "https://github.com/ollama/ollama/releases/latest/download/OllamaSetup.exe",
    "darwin": "https://github.com/ollama/ollama/releases/latest/download/Ollama-darwin.zip",
    "linux":  None,
}

# Thread-safe global setup state
_SETUP_STATE = {
    "status": "idle", # idle, installing_ollama, starting_service, pulling_model, completed, failed
    "step": "idle",   # install, service, model, complete, error
    "message": "",
    "progress": 0.0,
    "error": None
}
_SETUP_LOCK = threading.Lock()

def reset_state():
    with _SETUP_LOCK:
        _SETUP_STATE["status"] = "idle"
        _SETUP_STATE["step"] = "idle"
        _SETUP_STATE["message"] = ""
        _SETUP_STATE["progress"] = 0.0
        _SETUP_STATE["error"] = None

def update_state(
    status: Optional[str] = None,
    progress: Optional[float] = None,
    step: Optional[str] = None,
    message: Optional[str] = None,
    error: Optional[str] = None,
    clear_error: bool = False
):
    with _SETUP_LOCK:
        if status is not None:
            _SETUP_STATE["status"] = status
        if progress is not None:
            _SETUP_STATE["progress"] = progress
        if step is not None:
            _SETUP_STATE["step"] = step
        if message is not None:
            _SETUP_STATE["message"] = message
        if clear_error:
            _SETUP_STATE["error"] = None
        elif error is not None:
            _SETUP_STATE["error"] = error


class SetupService:
    def __init__(self, ollama_url: str = "http://localhost:11434"):
        self.ollama_url = ollama_url.rstrip("/")

    def get_ollama_status(self) -> Dict[str, Any]:
        """Check if Ollama is installed, running, and if the default 1B model is present."""
        installed = self._check_installed()
        running = self._check_running()
        model_installed = False

        if running:
            model_installed = self._check_default_model_installed()

        return {
            "installed": installed,
            "running": running,
            "default_model_installed": model_installed,
            "version": self._get_version_string() if installed else None
        }

    def get_setup_progress(self) -> Dict[str, Any]:
        """Fetch current setup progress state."""
        with _SETUP_LOCK:
            return dict(_SETUP_STATE)

    def start_auto_setup(self):
        """Trigger end-to-end auto-setup in a resilient single background thread."""
        with _SETUP_LOCK:
            if _SETUP_STATE["status"] in ["installing_ollama", "starting_service", "pulling_model"]:
                return
        update_state(
            status="installing_ollama",
            step="install",
            message="Initializing automated environment setup...",
            progress=0.0,
            clear_error=True
        )
        threading.Thread(target=self._auto_setup_worker, daemon=True).start()

    def start_install_ollama(self):
        """Trigger Ollama installation in a background thread."""
        with _SETUP_LOCK:
            if _SETUP_STATE["status"] in ["installing_ollama", "starting_service", "pulling_model"]:
                return
        update_state(
            status="installing_ollama",
            step="install",
            message="Downloading Ollama installer...",
            progress=0.0,
            clear_error=True
        )
        threading.Thread(target=self._install_worker, daemon=True).start()

    def start_pull_model(self):
        """Trigger pulling of default model in a background thread."""
        with _SETUP_LOCK:
            if _SETUP_STATE["status"] in ["installing_ollama", "starting_service", "pulling_model"]:
                return
        update_state(
            status="pulling_model",
            step="model",
            message="Starting model download (llama3.2:1b)...",
            progress=0.0,
            clear_error=True
        )
        threading.Thread(target=self._pull_worker, daemon=True).start()

    def start_service(self) -> bool:
        """Attempt to boot the service synchronously."""
        update_state(
            status="starting_service",
            step="service",
            message="Starting Ollama background daemon...",
            progress=50.0,
            clear_error=True
        )
        ok = self._start_ollama_service()
        if ok and self._wait_for_ollama(30):
            update_state(
                status="completed",
                step="service",
                message="Ollama service is now active.",
                progress=100.0,
                clear_error=True
            )
            return True
        else:
            update_state(
                status="failed",
                step="error",
                message="Service failed to start.",
                progress=0.0,
                error="Ollama service failed to start or respond on port 11434."
            )
            return False

    # ── Internal workers ──────────────────────────────────────────────────────

    def _check_installed(self) -> bool:
        """Check if ollama binary is discoverable."""
        exe = shutil.which("ollama")
        if exe is not None:
            return True

        # Windows common locations
        if sys.platform == "win32":
            local_app = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
            if local_app.exists():
                return True
            prog_files = Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "Ollama" / "ollama.exe"
            if prog_files.exists():
                return True

        # macOS common locations
        elif sys.platform == "darwin":
            mac_paths = [
                Path("/usr/local/bin/ollama"),
                Path("/opt/homebrew/bin/ollama"),
                Path("/Applications/Ollama.app/Contents/Resources/ollama")
            ]
            for p in mac_paths:
                if p.exists():
                    return True

        # Linux common locations
        else:
            linux_paths = [Path("/usr/local/bin/ollama"), Path("/usr/bin/ollama")]
            for p in linux_paths:
                if p.exists():
                    return True

        return False

    def _check_running(self) -> bool:
        """Check if port 11434 is listening or if ollama endpoint responds."""
        try:
            with socket.create_connection(("127.0.0.1", 11434), timeout=1.0):
                return True
        except Exception:
            pass

        try:
            resp = urllib.request.urlopen(f"{self.ollama_url}/api/version", timeout=1.5)
            if resp.status == 200:
                return True
        except Exception:
            pass

        return False

    def _check_default_model_installed(self) -> bool:
        """Check if llama3.2:1b or any compatible model is already pulled."""
        try:
            resp = urllib.request.urlopen(f"{self.ollama_url}/api/tags", timeout=3)
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                models = data.get("models", []) or []
                for m in models:
                    name = (m.get("name") or "").lower()
                    if "llama3.2:1b" in name or "llama3.2" in name:
                        return True
        except Exception:
            pass
        return False

    def _get_version_string(self) -> str:
        exe = shutil.which("ollama")
        if exe is None and sys.platform == "win32":
            local_app = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
            if local_app.exists():
                exe = str(local_app)
        elif exe is None and sys.platform == "darwin":
            for p in ["/usr/local/bin/ollama", "/opt/homebrew/bin/ollama", "/Applications/Ollama.app/Contents/Resources/ollama"]:
                if Path(p).exists():
                    exe = p
                    break

        if not exe:
            return "Installed"
        try:
            res = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=3)
            return res.stdout.strip() or "Installed"
        except Exception:
            return "Installed"

    def _download_and_install_ollama(self, progress_base: float = 0.0, progress_scale: float = 35.0):
        """Download and install Ollama cross-platform."""
        update_state(
            status="installing_ollama",
            step="install",
            message="Downloading Ollama package...",
            progress=progress_base
        )
        url = OLLAMA_DOWNLOAD.get(sys.platform)
        if sys.platform == "linux":
            update_state(progress=progress_base + progress_scale * 0.3, message="Running Linux install script...")
            res = subprocess.run("curl -fsSL https://ollama.com/install.sh | sh", shell=True, timeout=300)
            if res.returncode != 0:
                raise Exception("Linux official installation script failed.")
        elif not url:
            raise Exception(f"Unsupported installation platform: {sys.platform}")
        else:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_dir = Path(tmp)
                dest_file = tmp_dir / ("OllamaSetup.exe" if sys.platform == "win32" else "Ollama-darwin.zip")

                def _reporthook(count, block_size, total):
                    if total > 0:
                        pct = min(count * block_size * 100.0 / total, 100.0)
                        scaled = progress_base + (pct * 0.85 * (progress_scale / 100.0))
                        update_state(
                            progress=round(scaled, 1),
                            message=f"Downloading Ollama package ({round(pct)}%)..."
                        )

                urllib.request.urlretrieve(url, str(dest_file), reporthook=_reporthook)
                update_state(
                    progress=progress_base + progress_scale * 0.85,
                    message="Running installer..."
                )

                if sys.platform == "win32":
                    res = subprocess.run(
                        [str(dest_file), "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"],
                        timeout=180
                    )
                    if res.returncode != 0:
                        raise Exception(f"Windows installer exited with code {res.returncode}")
                    local_app = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama"
                    os.environ["PATH"] = str(local_app) + os.pathsep + os.environ.get("PATH", "")
                else: # darwin
                    subprocess.run(["unzip", "-q", str(dest_file), "-d", str(tmp_dir)], check=True)
                    binary = tmp_dir / "Ollama.app" / "Contents" / "Resources" / "ollama"
                    if not binary.exists():
                        raise Exception("Could not find ollama binary inside downloaded zip.")
                    dest = Path("/usr/local/bin/ollama")
                    try:
                        shutil.copy2(str(binary), str(dest))
                        dest.chmod(0o755)
                    except PermissionError:
                        subprocess.run(["sudo", "cp", str(binary), str(dest)], check=True)
                        subprocess.run(["sudo", "chmod", "755", str(dest)], check=True)

        update_state(progress=progress_base + progress_scale, message="Ollama installation complete.")

    def _auto_setup_worker(self):
        """Unified background thread performing all setup steps end-to-end."""
        try:
            # ── 1. Install Phase ──
            if not self._check_installed():
                self._download_and_install_ollama(progress_base=0.0, progress_scale=35.0)
                time.sleep(1)
            else:
                update_state(progress=35.0, message="Ollama already installed.")

            # ── 2. Service Startup Phase ──
            if not self._check_running():
                update_state(
                    status="starting_service",
                    step="service",
                    message="Booting background Ollama daemon...",
                    progress=38.0
                )
                if not self._start_ollama_service():
                    raise Exception("Failed to invoke start background service command.")

                if not self._wait_for_ollama(45):
                    raise Exception("Ollama service started but timed out responding on port 11434.")
                update_state(progress=45.0, message="Ollama daemon is active.")
                time.sleep(0.5)
            else:
                update_state(progress=45.0, message="Ollama daemon is already active.")

            # ── 3. Model Pull Phase ──
            if not self._check_default_model_installed():
                update_state(
                    status="pulling_model",
                    step="model",
                    message="Downloading default brain (Llama 3.2:1b - ~1.3 GB)...",
                    progress=45.0
                )
                self._execute_pull_stream(progress_base=45.0, progress_scale=50.0)
            else:
                update_state(progress=95.0, message="Llama 3.2:1b is already available.")

            # ── 4. DB Sync & Finish ──
            self._sync_model_to_db("llama3.2:1b")
            update_state(
                status="completed",
                step="complete",
                message="All systems online and ready! Welcome to Mimir.",
                progress=100.0,
                clear_error=True
            )

        except Exception as e:
            update_state(
                status="failed",
                step="error",
                message="Setup interrupted.",
                progress=0.0,
                error=str(e)
            )

    def _install_worker(self):
        """Manual step 1 worker: download & install, then boot daemon."""
        try:
            self._download_and_install_ollama(progress_base=0.0, progress_scale=80.0)
            time.sleep(1)
            update_state(
                status="starting_service",
                step="service",
                message="Starting daemon...",
                progress=85.0
            )
            self._start_ollama_service()
            self._wait_for_ollama(30)
            update_state(
                status="completed",
                step="install",
                message="Ollama installed successfully.",
                progress=100.0,
                clear_error=True
            )
        except Exception as e:
            update_state(
                status="failed",
                step="error",
                message="Installation failed.",
                progress=0.0,
                error=str(e)
            )

    def _pull_worker(self):
        """Manual step 3 worker: pull model."""
        try:
            update_state(
                status="pulling_model",
                step="model",
                message="Downloading Llama 3.2:1b (1.3 GB)...",
                progress=0.0,
                clear_error=True
            )
            self._execute_pull_stream(progress_base=0.0, progress_scale=95.0)
            self._sync_model_to_db("llama3.2:1b")
            update_state(
                status="completed",
                step="complete",
                message="Model llama3.2:1b installed successfully.",
                progress=100.0,
                clear_error=True
            )
        except Exception as e:
            update_state(
                status="failed",
                step="error",
                message="Failed to pull model.",
                progress=0.0,
                error=str(e)
            )

    def _execute_pull_stream(self, progress_base: float = 0.0, progress_scale: float = 100.0):
        """Stream Ollama pull API with robust socket timeout."""
        payload = {"name": "llama3.2:1b"}
        req = urllib.request.Request(
            f"{self.ollama_url}/api/pull",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )

        # 600 second socket timeout to allow large layer downloads
        with urllib.request.urlopen(req, timeout=600) as resp:
            completed_successfully = False
            for line in resp:
                if not line:
                    continue
                try:
                    data = json.loads(line.decode("utf-8"))
                except Exception:
                    continue

                if "error" in data:
                    raise Exception(data["error"])

                status = data.get("status", "")
                if status == "success":
                    completed_successfully = True
                    update_state(progress=progress_base + progress_scale)
                    break

                total = data.get("total", 0)
                completed = data.get("completed", 0)
                if total > 0:
                    fraction = min(completed / total, 1.0)
                    prog = progress_base + (fraction * progress_scale)
                    update_state(
                        progress=round(prog, 1),
                        message=f"Downloading model layers ({round(fraction * 100)}%)..."
                    )
                elif status:
                    update_state(message=f"Model: {status}")

            if not completed_successfully and not self._check_default_model_installed():
                raise Exception("Pull stream closed before model was successfully loaded.")

    def _start_ollama_service(self) -> bool:
        if self._check_running():
            return True
        ollama_exe = shutil.which("ollama")
        if not ollama_exe and sys.platform == "win32":
            local_app = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
            if local_app.exists():
                ollama_exe = str(local_app)
        elif not ollama_exe and sys.platform == "darwin":
            for p in ["/usr/local/bin/ollama", "/opt/homebrew/bin/ollama", "/Applications/Ollama.app/Contents/Resources/ollama"]:
                if Path(p).exists():
                    exe = p
                    break

        if not ollama_exe:
            ollama_exe = "ollama"

        try:
            if sys.platform == "win32":
                subprocess.Popen(
                    [ollama_exe, "serve"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                )
            else:
                subprocess.Popen(
                    [ollama_exe, "serve"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            return True
        except Exception:
            return False

    def _wait_for_ollama(self, timeout_s: int = 45) -> bool:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if self._check_running():
                return True
            time.sleep(1)
        return False

    def _sync_model_to_db(self, model_name: str):
        try:
            from ..db import SessionLocal
            from ..repositories.sqlite_repositories import SQLiteModelRepository
            db = SessionLocal()
            repo = SQLiteModelRepository(db)
            repo.save_installed(name=model_name, status="installed", size="1.3 GB")
            db.close()
        except Exception:
            pass
