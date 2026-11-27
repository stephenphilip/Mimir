import os
import sys
import uuid
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional, Union

from .base_tool import ITool
from app.interfaces.repositories import IArtifactRepository, ISettingRepository
from app.core.context import ExecutionContext

class PythonTool(ITool):
    """
    Python execution tool implementing ITool (Phase 5).
    Replaces the old PythonExecutor.
    """
    
    def __init__(
        self,
        artifact_repo: IArtifactRepository,
        setting_repo: ISettingRepository,
        workspace_dir: Optional[Union[str, Path]] = None,
    ):
        from config.paths import get_paths
        from config.settings import get_settings

        paths = get_paths()
        self.artifact_repo = artifact_repo
        self.setting_repo = setting_repo
        self.workspace_dir = str(workspace_dir or paths.workspace_dir)
        self.artifacts_dir = str(paths.artifacts_dir)
        self._exec_timeout_s = get_settings().python_execution_timeout_s
        os.makedirs(self.artifacts_dir, exist_ok=True)

    @classmethod
    def name(cls) -> str:
        return "python_execution"

    @classmethod
    def description(cls) -> str:
        return (
            "Execute arbitrary python code. Use this for data processing, math, audio/file generation, or any logic. "
            "AVAILABLE PACKAGES ONLY: Python standard library (including wave, struct, math, random, json, csv, sqlite3, pathlib) "
            "and pre-installed packages: numpy, pandas, matplotlib, seaborn, openpyxl, reportlab, python-docx, PIL (Pillow), pypdf. "
            "Do NOT import unavailable third-party packages such as soundfile, pyaudio, pydub, scipy, pygame, or cv2; "
            "use the standard library (for example, use built-in 'wave' + 'struct' or 'numpy' for audio/WAV files). "
            "IMPORTANT: If the user asks to create or generate a file (like Excel/spreadsheet, CSV, PDF, WAV, or image), your python script MUST write/save the file to the current directory "
            "(e.g. df.to_excel('filename.xlsx'), df.to_csv('filename.csv'), or wave.open('tone.wav', 'wb')). "
            "Do NOT just print the data or DataFrame; you MUST write/save the file to disk using Python."
        )

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string", 
                    "description": "The complete Python script to execute. Must be valid Python code."
                }
            },
            "required": ["code"]
        }

    def _resolve_python(self) -> str:
        """Resolve venv python from settings or project-relative config."""
        from config.paths import get_paths

        execution_env = self.setting_repo.get_by_key("execution_env")
        venv_dir = Path(execution_env) if execution_env else get_paths().venv_dir
        if sys.platform == "win32":
            candidate = venv_dir / "Scripts" / "python.exe"
        else:
            candidate = venv_dir / "bin" / "python"
        return str(candidate) if candidate.exists() else sys.executable

    def execute(self, params: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        code = params.get("code", "")
        if not code.strip():
            return {"success": True, "stdout": "", "stderr": "No code provided", "exit_code": 0, "artifacts": []}

        venv_python = self._resolve_python()

        # Snapshot existing files before execution so we only detect files created/modified by this run
        files_before: Dict[str, float] = {}
        for name in os.listdir(self.artifacts_dir):
            if name.startswith("."):
                continue
            fp = os.path.join(self.artifacts_dir, name)
            if os.path.isfile(fp):
                files_before[name] = os.path.getmtime(fp)

        # Write temporary script file inside workspace (normalized & indent-healed)
        from app.extensions.code_prepare import prepare_execution_code

        prepared_code = prepare_execution_code(code, self.artifacts_dir)
        temp_script_name = f"run_{uuid.uuid4().hex}.py"
        temp_script_path = os.path.join(self.workspace_dir, temp_script_name)

        with open(temp_script_path, "w", encoding="utf-8") as f:
            f.write(prepared_code)

        stdout_content = ""
        stderr_content = ""
        exit_code = 0

        # Execute
        try:
            process = subprocess.run(
                [venv_python, temp_script_path],
                cwd=self.artifacts_dir, # Run in artifacts dir so files save there directly
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=self._exec_timeout_s,
            )
            stdout_content = process.stdout
            stderr_content = process.stderr
            exit_code = process.returncode
        except subprocess.TimeoutExpired:
            stderr_content = f"Execution timed out (limit: {self._exec_timeout_s} seconds)."
            exit_code = -1
        except Exception as e:
            stderr_content = f"Execution error: {str(e)}"
            exit_code = -2
        finally:
            # Cleanup temp script
            if os.path.exists(temp_script_path):
                try:
                    os.remove(temp_script_path)
                except Exception:
                    pass

        # Scan folder after run to detect newly created or modified files
        new_files = []
        for file_name in os.listdir(self.artifacts_dir):
            if file_name.startswith("."):
                continue
            file_path = os.path.join(self.artifacts_dir, file_name)
            if not os.path.isfile(file_path):
                continue
            try:
                mtime = os.path.getmtime(file_path)
                if file_name not in files_before or mtime > files_before[file_name]:
                    new_files.append(file_name)
            except Exception:
                pass

        artifacts_records = []
        if exit_code != 0:
            # Remove newly created partial/corrupt files from failed runs
            for file_name in new_files:
                if file_name not in files_before:
                    try:
                        os.remove(os.path.join(self.artifacts_dir, file_name))
                    except Exception:
                        pass
            return {
                "success": False,
                "stdout": stdout_content,
                "stderr": stderr_content,
                "exit_code": exit_code,
                "artifacts": [],
            }

        assistant_message_id = context.execution_metadata.get("assistant_message_id")
        workspace_id = context.execution_metadata.get("workspace_id")

        from app.creator.artifact_validator import ArtifactValidator
        from app.creator.mime import mime_for_filename

        validator = ArtifactValidator(Path(self.artifacts_dir))
        validation_errors: list[str] = []

        for file_name in new_files:
            file_path = os.path.join(self.artifacts_dir, file_name)
            _, ext = os.path.splitext(file_name)
            file_type = ext.lower().replace(".", "")
            file_size = os.path.getsize(file_path)
            if file_size <= 0:
                continue

            validation = validator.validate(file_path, file_type)
            if not validation.valid:
                validation_errors.append(f"{file_name}: {'; '.join(validation.errors)}")
                continue

            # Create artifact using repository
            artifact = self.artifact_repo.create(
                message_id=assistant_message_id,
                file_name=file_name,
                file_path=f"/artifacts/{file_name}",  # Web accessible path
                file_type=file_type,
                file_size=file_size,
                artifact_uuid=str(uuid.uuid4()),
                mime_type=validation.mime_type or mime_for_filename(file_name),
                provider="python_execution",
                workspace_id=workspace_id,
                thumbnail_path=validation.thumbnail_path,
                model_name=context.selected_model,
                validation_status="passed",
            )

            artifact_dict = {
                "id": artifact.id,
                "artifact_id": getattr(artifact, "artifact_uuid", None) or artifact.id,
                "file_name": artifact.file_name,
                "file_path": artifact.file_path,
                "file_type": artifact.file_type,
                "file_size": artifact.file_size,
                "mime_type": getattr(artifact, "mime_type", None),
                "provider": getattr(artifact, "provider", None),
                "workspace_id": getattr(artifact, "workspace_id", None),
            }
            artifacts_records.append(artifact_dict)
            context.generated_artifacts.append(artifact_dict)

        if validation_errors:
            stderr_content = (stderr_content + "\n" + "\n".join(validation_errors)).strip()

        result = {
            "success": exit_code == 0 and not validation_errors,
            "stdout": stdout_content,
            "stderr": stderr_content,
            "exit_code": exit_code,
            "artifacts": artifacts_records
        }
        
        return result
