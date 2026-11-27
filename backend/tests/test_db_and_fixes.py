"""Regression tests for database schema, pragmas, memory wiring, and workflow fixes."""

import os
import sys
import tempfile
import shutil
import unittest
from pathlib import Path
from unittest.mock import MagicMock

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Isolate DB in a temporary directory before importing app.db
_TMP_DIR = tempfile.mkdtemp(prefix="mimir_db_test_")
os.environ["MIMIR_DATA_DIR"] = _TMP_DIR

from sqlalchemy import text
from app.db import (
    SessionLocal,
    ensure_db_ready,
    get_engine,
    Conversation,
    Message,
    Memory,
    EntityMemory,
    EpisodicMemory,
    WorkingMemoryLog,
    Workspace,
    GeneratedArtifact,
    Setting,
    User,
)
from app.repositories.sqlite_repositories import (
    SQLiteConversationRepository,
    SQLiteMemoryRepository,
    SQLiteArtifactRepository,
    SQLiteSettingRepository,
    SQLiteModelRepository,
    SQLiteModelCatalogRepository,
    SQLiteEpisodicRepository,
    SQLiteEntityRepository,
    SQLiteWorkspaceRepository,
)
from app.pipeline_factory import build_pipeline
from app.core.context import ExecutionContext
from app.intelligence.document_workflow import DocumentWorkflow
from app.creator.factory import build_creator_engine
from config.paths import get_paths
from runtime.runtime_coordinator import get_runtime


class TestDatabaseAndFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_paths.cache_clear()
        ensure_db_ready()

    @classmethod
    def tearDownClass(cls):
        try:
            shutil.rmtree(_TMP_DIR)
        except Exception:
            pass

    def setUp(self):
        self.db = SessionLocal()

    def tearDown(self):
        self.db.close()

    def test_sqlite_pragmas_enabled(self):
        fk = self.db.execute(text("PRAGMA foreign_keys")).fetchone()[0]
        jm = self.db.execute(text("PRAGMA journal_mode")).fetchone()[0]
        bt = self.db.execute(text("PRAGMA busy_timeout")).fetchone()[0]
        self.assertEqual(fk, 1)
        self.assertEqual(jm.lower(), "wal")
        self.assertGreaterEqual(bt, 5000)

    def test_add_message_auto_creates_conversation_and_sets_workspace_and_model(self):
        repo = SQLiteConversationRepository(self.db)
        msg = repo.add_message(
            "auto_conv_1",
            "assistant",
            "Hello from Mimir!",
            model_name="qwen2.5-coder:7b",
        )
        self.assertGreater(msg.tokens_count, 0)
        self.assertEqual(msg.model_name, "qwen2.5-coder:7b")
        self.assertIsNotNone(msg.workspace_id)

        conv = repo.get_by_id("auto_conv_1")
        self.assertIsNotNone(conv)
        self.assertEqual(conv.workspace_id, msg.workspace_id)

    def test_delete_conversation_with_foreign_keys_and_dependents(self):
        conv_repo = SQLiteConversationRepository(self.db)
        ep_repo = SQLiteEpisodicRepository(self.db)
        art_repo = SQLiteArtifactRepository(self.db)

        conv = conv_repo.create("del_conv_1", "Delete Me", 1)
        msg = conv_repo.add_message(conv.id, "user", "Run test script")
        ep_repo.save(1, conv.id, "Summary of session", topics="test")
        art_repo.save_execution_history("python", "print(1)", "1", "", 0, conversation_id=conv.id, message_id=msg.id)
        self.db.add(WorkingMemoryLog(conversation_id=conv.id, session_id="s1", key="k", value="v"))
        self.db.commit()

        deleted = conv_repo.delete(conv.id)
        self.assertTrue(deleted)
        self.assertIsNone(conv_repo.get_by_id(conv.id))
        self.assertEqual(self.db.query(Message).filter(Message.conversation_id == conv.id).count(), 0)
        self.assertEqual(self.db.query(WorkingMemoryLog).filter(WorkingMemoryLog.conversation_id == conv.id).count(), 0)
        # Episodic summary should be retained with conversation_id nulled out
        ep = self.db.query(EpisodicMemory).filter(EpisodicMemory.summary == "Summary of session").first()
        self.assertIsNotNone(ep)
        self.assertIsNone(ep.conversation_id)

    def test_episodic_upsert_prevents_duplicates(self):
        ep_repo = SQLiteEpisodicRepository(self.db)
        conv_repo = SQLiteConversationRepository(self.db)
        conv_repo.create("ep_conv_1", "Episodic Chat", 1)

        ep_repo.save(1, "ep_conv_1", "First summary", topics="python")
        ep_repo.save(1, "ep_conv_1", "Updated summary", topics="python, sqlite")

        rows = self.db.query(EpisodicMemory).filter(EpisodicMemory.conversation_id == "ep_conv_1").all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].summary, "Updated summary")

    def test_user_name_sync_between_user_and_settings(self):
        mem_repo = SQLiteMemoryRepository(self.db)
        setting_repo = SQLiteSettingRepository(self.db)
        mem_repo.save_user_name(1, "Jerin")
        self.assertEqual(mem_repo.get_user_name(1), "Jerin")
        self.assertEqual(setting_repo.get_by_key("user_name"), "Jerin")

    def test_pipeline_wires_episodic_and_entity_memory(self):
        conv_repo = SQLiteConversationRepository(self.db)
        ep_repo = SQLiteEpisodicRepository(self.db)
        ent_repo = SQLiteEntityRepository(self.db)

        conv_repo.create("mem_conv_1", "Memory Chat", 1)
        ep_repo.save(1, "mem_conv_1", "User built a FastAPI backend for Mimir.", topics="fastapi, mimir")
        ent_repo.save(1, "Mimir", "project", description="Local AI personal assistant")

        runtime = get_runtime()
        agent_runtime = build_pipeline(self.db, get_paths(), runtime)

        memory_agent = next(a for a in agent_runtime.agents if a.agent_id == "memory_agent")
        ctx = ExecutionContext(prompt="Tell me about my project")
        ctx.conversation = {"id": "mem_conv_1", "title": "Memory Chat", "user_id": 1, "project_id": None}
        list(memory_agent.run(ctx))

        sys_prompt = ctx.execution_metadata.get("system_prompt", "")
        self.assertIn("User built a FastAPI backend for Mimir.", sys_prompt)
        self.assertIn("Mimir: Local AI personal assistant", sys_prompt)
        self.assertNotIn("NEET", sys_prompt)
        self.assertNotIn("tortoise", sys_prompt.lower())

    def test_document_workflow_sets_model_and_validation_status(self):
        art_repo = SQLiteArtifactRepository(self.db)
        conv_repo = SQLiteConversationRepository(self.db)
        ws_repo = SQLiteWorkspaceRepository(self.db)
        ws = ws_repo.get_default()

        conv_repo.create("doc_conv_1", "Doc Test", 1, workspace_id=ws.id)
        msg = conv_repo.add_message("doc_conv_1", "assistant", '{"title":"Test","summary":"S","sections":[]}', workspace_id=ws.id, model_name="qwen2.5-coder:7b")

        engine, _ = build_creator_engine(art_repo)
        wf = DocumentWorkflow(creator_engine=engine)
        res = wf.execute(
            llm_content='{"title":"Unit Test Doc","summary":"Summary","sections":[{"heading":"Sec 1","body":"Body text","bullets":["Item 1"]}]}',
            user_prompt="Create a PDF",
            artifact_type="pdf",
            workspace_id=ws.id,
            message_id=msg.id,
            model_name="qwen2.5-coder:7b",
        )
        self.assertTrue(res["success"])
        self.assertEqual(len(res["artifacts"]), 1)

        art_id = res["artifacts"][0]["artifact_id"]
        row = art_repo.get_by_uuid(art_id)
        self.assertIsNotNone(row)
        self.assertEqual(row.model_name, "qwen2.5-coder:7b")
        self.assertEqual(row.validation_status, "passed")
        self.assertEqual(row.workspace_id, ws.id)

        # Clean up generated PDF from artifacts dir
        pdf_path = get_paths().artifacts_dir / row.file_name
        if pdf_path.is_file():
            pdf_path.unlink()

    def test_unique_constraints_on_memory_and_entity_memory(self):
        from sqlalchemy.exc import IntegrityError
        self.db.add(Memory(user_id=1, key="favorite_lang", value="Python"))
        self.db.commit()
        self.db.add(Memory(user_id=1, key="favorite_lang", value="Rust"))
        with self.assertRaises(IntegrityError):
            self.db.commit()
        self.db.rollback()

        self.db.add(EntityMemory(user_id=1, entity_name="UniqueEntity", entity_type="concept"))
        self.db.commit()
        self.db.add(EntityMemory(user_id=1, entity_name="UniqueEntity", entity_type="concept"))
        with self.assertRaises(IntegrityError):
            self.db.commit()
        self.db.rollback()

    def test_plugin_loader_does_not_cache_closed_db_sessions(self):
        runtime = get_runtime()
        runtime.start()
        db1 = SessionLocal()
        art1 = SQLiteArtifactRepository(db1)
        set1 = SQLiteSettingRepository(db1)
        exec1 = runtime.get_executor("python_execution", art1, set1, str(get_paths().workspace_dir))
        db1.close()

        db2 = SessionLocal()
        art2 = SQLiteArtifactRepository(db2)
        set2 = SQLiteSettingRepository(db2)
        exec2 = runtime.get_executor("python_execution", art2, set2, str(get_paths().workspace_dir))
        self.assertIsNot(exec1, exec2)
        self.assertIs(exec2.artifact_repo, art2)
        self.assertIs(exec2.setting_repo, set2)
        manifests = runtime.list_plugin_manifests()
        py_manifest = next(m for m in manifests if m["id"] == "python")
        self.assertTrue(py_manifest["loaded"])
        db2.close()

    def test_runtime_coordinator_context_isolated_model_service(self):
        import contextvars
        from runtime.runtime_coordinator import RuntimeCoordinator

        coord = RuntimeCoordinator()
        sentinel_a = MagicMock()
        sentinel_b = MagicMock()

        def run_a():
            coord.bind_model_service(sentinel_a)
            return coord.model_service

        def run_b():
            coord.bind_model_service(sentinel_b)
            return coord.model_service

        res_a = contextvars.copy_context().run(run_a)
        res_b = contextvars.copy_context().run(run_b)
        self.assertIs(res_a, sentinel_a)
        self.assertIs(res_b, sentinel_b)
        self.assertIsNone(coord.model_service)

    def test_intent_avoids_false_positive_code_generation(self):
        from app.services.intent_service import LegacyIntentService
        svc = LegacyIntentService()

        # Conversational intro mentioning Python should not force high-confidence code_generation
        r1 = svc.classify("Hi Mimir, my name is Jerin and I am building an AI platform in Python.")
        self.assertNotEqual((r1["intent"], r1["confidence"]), ("code_generation", 0.95))

        # Recall question mentioning programming language should route to general_reasoning
        r2 = svc.classify("What is my name and what programming language am I using?")
        self.assertEqual(r2["intent"], "general_reasoning")

        # Explicit code generation request should still route to code_generation with high confidence
        r3 = svc.classify("Write a python script to calculate fibonacci")
        self.assertEqual(r3["intent"], "code_generation")
        self.assertGreaterEqual(r3["confidence"], 0.80)

    def test_code_prepare_heals_unexpected_json_indents(self):
        from app.extensions.code_prepare import prepare_execution_code
        broken = (
            "import math\n"
            "x = math.sin(1.0)\n"
            " y = x * 2\n"
            " z = y + 1\n"
            "print(z)"
        )
        fixed = prepare_execution_code(broken, "/tmp")
        compile(fixed, "<test>", "exec")
        self.assertIn("\ny = x * 2\nz = y + 1\n", fixed)

    def test_python_tool_skips_partial_artifacts_on_error_and_tool_agent_repairs(self):
        from tools.python_tool import PythonTool
        from tools.registry import ToolRegistry
        from agents.tool_agent import ToolAgent

        art_repo = SQLiteArtifactRepository(self.db)
        set_repo = SQLiteSettingRepository(self.db)
        tool = PythonTool(art_repo, set_repo, workspace_dir=get_paths().workspace_dir)
        ctx = ExecutionContext(prompt="create partial file and fail")
        ctx.selected_model = "qwen2.5-coder:7b"

        res = tool.execute(
            {"code": "open('broken_partial.txt', 'w').write('x')\nraise RuntimeError('boom')"},
            ctx,
        )
        self.assertFalse(res["success"])
        self.assertEqual(res["artifacts"], [])
        self.assertFalse((get_paths().artifacts_dir / "broken_partial.txt").exists())

        # Verify ToolAgent 1-step self-repair recovers from a code error
        mock_provider = MagicMock()
        mock_provider.generate.return_value = "```python\nprint('repaired_ok')\n```"
        runtime = get_runtime()
        runtime.start()
        registry = ToolRegistry(runtime.plugin_loader)
        agent = ToolAgent(
            tool_registry=registry,
            artifact_repo=art_repo,
            tool_factory=lambda cap: tool if cap == "python_execution" else None,
            provider=mock_provider,
        )
        ctx2 = ExecutionContext(prompt="print ok")
        ctx2.capabilities = ["python_execution"]
        ctx2.selected_model = "qwen2.5-coder:7b"
        ctx2.execution_metadata["assistant_response"] = '```json\n{"tool": "python_execution", "parameters": {"code": "raise ValueError(1)"}}\n```'
        list(agent.run(ctx2))
        self.assertEqual(ctx2.execution_status, "completed")
        mock_provider.generate.assert_called_once()

    def test_cross_platform_gpu_detection_and_resource_monitor(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import subprocess
        from app.services.gpu_service import GPUService
        from runtime.resource_monitor import ResourceMonitor

        svc = GPUService()
        vm_16 = SimpleNamespace(total=16 * 1024 ** 3, used=6 * 1024 ** 3)
        vm_32 = SimpleNamespace(total=32 * 1024 ** 3, used=8 * 1024 ** 3)
        no_nvidia = subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="")

        # Apple Silicon Metal detection
        with patch("app.services.gpu_service.sys.platform", "darwin"), \
             patch("app.services.gpu_service.platform.machine", return_value="arm64"), \
             patch("app.services.gpu_service.psutil.virtual_memory", return_value=vm_16), \
             patch("app.services.gpu_service.subprocess.run", return_value=no_nvidia), \
             patch("app.services.gpu_service.subprocess.check_output", return_value="Apple M5\n"):
            hw = svc.detect_hardware()
            self.assertTrue(hw["has_gpu"])
            self.assertIn("Apple M5", hw["gpu_name"])
            self.assertIn("Metal", hw["gpu_name"])
            self.assertGreater(hw["vram_mb"], 8000)

        # Windows PowerShell CIM GPU detection
        win_gpu = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout='{"Name": "NVIDIA GeForce RTX 4060 Laptop GPU", "AdapterRAM": 8589934592}',
            stderr="",
        )
        with patch("app.services.gpu_service.sys.platform", "win32"), \
             patch("app.services.gpu_service.psutil.virtual_memory", return_value=vm_32), \
             patch("app.services.gpu_service.subprocess.run", side_effect=[no_nvidia, win_gpu]):
            hw_win = svc.detect_hardware()
            self.assertTrue(hw_win["has_gpu"])
            self.assertIn("RTX 4060", hw_win["gpu_name"])
            self.assertEqual(hw_win["vram_mb"], 8192)

        # ResourceMonitor Apple Silicon unified memory sample
        mon = ResourceMonitor()
        with patch("runtime.resource_monitor.sys.platform", "darwin"), \
             patch("runtime.resource_monitor.platform.machine", return_value="arm64"), \
             patch("runtime.resource_monitor.psutil.virtual_memory", return_value=vm_16), \
             patch("runtime.resource_monitor.subprocess.run", side_effect=FileNotFoundError()), \
             patch("runtime.resource_monitor.subprocess.check_output", return_value="Apple M5\n"):
            gpu_sample = mon._sample_gpu()
            self.assertTrue(gpu_sample["available"])
            self.assertIn("Metal", gpu_sample["name"])
            self.assertGreater(gpu_sample["vram_total_mb"], 8000)

    def test_model_selector_prefers_fast_model_for_simple_chat(self):
        from app.services.model_selector import ModelSelector
        from app.repositories.sqlite_repositories import SQLiteModelCatalogRepository

        selector = ModelSelector(
            catalog_repo=SQLiteModelCatalogRepository(self.db),
        )
        installed = ["qwen2.5-coder:7b", "llama3.2:1b"]
        hw = {"ram_gb": 16.0, "has_gpu": True, "vram_mb": 12000, "category": "high"}

        simple_ctx = ExecutionContext(prompt="Hi, what is the capital of France?")
        chosen_simple = selector.select_best_model(simple_ctx, installed, ["chat"], hw)
        self.assertEqual(chosen_simple, "llama3.2:1b")

        code_ctx = ExecutionContext(prompt="Write a python script to parse a CSV and plot chart")
        chosen_code = selector.select_best_model(code_ctx, installed, ["coding", "python_execution"], hw)
        self.assertEqual(chosen_code, "qwen2.5-coder:7b")

    def test_semantic_memory_rag_and_upload_chunk_indexing(self):
        from app.repositories.sqlite_repositories import (
            SQLiteSemanticRepository,
            SQLiteFileRepository,
            SQLiteWorkspaceRepository,
        )
        from app.services.file_manager_service import FileManagerService
        from memory.manager import MemoryManager

        sem_repo = SQLiteSemanticRepository(self.db)
        ws_repo = SQLiteWorkspaceRepository(self.db)
        file_repo = SQLiteFileRepository(self.db)
        ws = ws_repo.get_default()

        # Upload a text file and ensure chunks get indexed into semantic_memory
        svc = FileManagerService(file_repo, ws_repo)
        uploaded = svc.save_upload(
            workspace_id=ws.id,
            filename="quarterly_metrics.txt",
            data=b"Q4 Solar Telemetry Report: Peak array efficiency reached 24.8% in Munich.",
        )
        saved_row = file_repo.get_by_id(uploaded["id"])
        self.assertIn("Solar Telemetry", saved_row.extracted_text or "")

        # Query through MemoryManager using keyword + embedding fallback
        mgr = MemoryManager(
            memory_repo=SQLiteMemoryRepository(self.db),
            conversation_repo=SQLiteConversationRepository(self.db),
            setting_repo=SQLiteSettingRepository(self.db),
            semantic_repo=sem_repo,
        )
        hits = mgr.get_semantic_memory(
            1,
            "What was the peak array efficiency in Munich?",
            workspace_id=ws.id,
            limit=3,
        )
        self.assertTrue(any("24.8%" in f for f in hits.facts))
        self.assertIn("24.8%", hits.format_for_prompt())

        # Verify ContextBuilder injects SEMANTIC_MEMORY section via PromptBuilder without AttributeError
        from app.services.context_builder import ContextBuilder
        cb = ContextBuilder(memory_service=mgr)
        rag_ctx = ExecutionContext(prompt="What was the peak array efficiency in Munich?")
        rag_ctx.capabilities = ["chat"]
        rag_ctx.execution_metadata["workspace_id"] = ws.id
        cb.build_context(rag_ctx)
        self.assertIn("RELEVANT SEMANTIC KNOWLEDGE", rag_ctx.execution_metadata["system_prompt"])
        self.assertIn("24.8%", rag_ctx.execution_metadata["system_prompt"])

        # Verify summary save & delete_by_source signature used by main.py background worker
        sem_repo.delete_by_source("conv:sem_test_1")
        sem_repo.save(
            user_id=1,
            content="Discussed Munich solar telemetry results.",
            source_id="conv:sem_test_1",
            workspace_id=ws.id,
            embedding=[0.5, 0.5],
        )
        self.assertEqual(sem_repo.delete_by_source("conv:sem_test_1"), 1)

    def test_projects_and_conversation_flags_persistence(self):
        from app.repositories.sqlite_repositories import SQLiteProjectRepository

        proj_repo = SQLiteProjectRepository(self.db)
        conv_repo = SQLiteConversationRepository(self.db)

        proj = proj_repo.create("proj_alpha", "Alpha Research")
        self.assertEqual(proj.name, "Alpha Research")
        proj_repo.rename("proj_alpha", "Alpha Renamed")
        self.assertEqual(proj_repo.get_by_id("proj_alpha").name, "Alpha Renamed")

        conv = conv_repo.create("flag_conv_1", "Pinned Chat", 1, project_id="proj_alpha")
        self.assertEqual(conv.project_id, "proj_alpha")
        conv_repo.update_flags("flag_conv_1", is_pinned=True, is_archived=False)
        refreshed = conv_repo.get_by_id("flag_conv_1")
        self.assertTrue(refreshed.is_pinned)
        self.assertFalse(refreshed.is_archived)

        self.assertTrue(proj_repo.delete("proj_alpha"))
        self.assertIsNone(proj_repo.get_by_id("proj_alpha"))

    def test_python_tool_rejects_corrupt_binary_artifacts(self):
        from tools.python_tool import PythonTool

        art_repo = SQLiteArtifactRepository(self.db)
        set_repo = SQLiteSettingRepository(self.db)
        tool = PythonTool(art_repo, set_repo, workspace_dir=get_paths().workspace_dir)
        ctx = ExecutionContext(prompt="create corrupt png")
        ctx.selected_model = "qwen2.5-coder:7b"

        res = tool.execute(
            {"code": "open('bad_image.png', 'wb').write(b'not a valid png')"},
            ctx,
        )
        # ArtifactValidator rejects invalid PNG so execution reports validation failure and skips registration
        self.assertFalse(res["success"])
        self.assertEqual(res["artifacts"], [])
        self.assertIn("bad_image.png", res["stderr"])
        bad_file = get_paths().artifacts_dir / "bad_image.png"
        if bad_file.exists():
            bad_file.unlink()

    def test_default_thermal_settings_present(self):
        set_repo = SQLiteSettingRepository(self.db)
        self.assertEqual(set_repo.get_by_key("ollama_keep_alive"), "15m")
        self.assertEqual(set_repo.get_by_key("background_memory_enabled"), "true")

    def test_api_handlers_projects_flags_settings_and_cors(self):
        from unittest.mock import patch, MagicMock
        from app.main import (
            app,
            SettingsUpdate,
            ConversationFlagsUpdate,
            update_settings,
            get_settings_api,
            create_conversation,
            get_conversations,
            update_conversation_flags,
        )
        from app.api.platform import (
            ProjectCreateRequest,
            ProjectRenameRequest,
            ModelPullRequest,
            create_project,
            list_projects,
            rename_project,
            delete_project,
            pull_model,
            delete_model,
        )

        # CORS is locked to explicit local origins instead of "*"
        cors_mw = next(m for m in app.user_middleware if m.cls.__name__ == "CORSMiddleware")
        origins = cors_mw.kwargs.get("allow_origins", [])
        self.assertNotIn("*", origins)
        self.assertIn("http://localhost:5173", origins)

        # Projects CRUD
        created = create_project(ProjectCreateRequest(name="Roadmap Q4"), db=self.db)
        self.assertEqual(created["name"], "Roadmap Q4")
        self.assertTrue(any(p["id"] == created["id"] for p in list_projects(db=self.db)))
        renamed = rename_project(created["id"], ProjectRenameRequest(name="Roadmap Q4 Final"), db=self.db)
        self.assertEqual(renamed["name"], "Roadmap Q4 Final")

        # Conversation flags + listing
        conv = create_conversation(project_id=created["id"], db=self.db)
        fl = update_conversation_flags(
            conv["id"],
            ConversationFlagsUpdate(is_pinned=True, is_archived=False, title="Renamed Conv"),
            db=self.db,
        )
        self.assertTrue(fl["is_pinned"])
        self.assertEqual(fl["title"], "Renamed Conv")
        listed = next(c for c in get_conversations(db=self.db) if c["id"] == conv["id"])
        self.assertTrue(listed["is_pinned"])

        # Settings thermal controls
        update_settings(SettingsUpdate(ollama_keep_alive="5m", background_memory_enabled="false"), db=self.db)
        all_settings = get_settings_api(db=self.db)
        self.assertEqual(all_settings["ollama_keep_alive"], "5m")
        self.assertEqual(all_settings["background_memory_enabled"], "false")

        # Restore defaults so test_default_thermal_settings_present remains order-independent
        update_settings(SettingsUpdate(ollama_keep_alive="15m", background_memory_enabled="true"), db=self.db)

        # Model pull / delete endpoints
        with patch("app.services.model_service.ModelService.trigger_background_download") as mock_pull:
            res_pull = pull_model(ModelPullRequest(model_name="llama3.2:1b"), db=self.db)
            self.assertEqual(res_pull["status"], "queued")
            mock_pull.assert_called_once_with("llama3.2:1b")

        mock_resp = MagicMock(status_code=200, text="ok")
        with patch("app.services.model_service.requests.delete", return_value=mock_resp) as mock_del:
            res_del = delete_model("llama3.2:1b", db=self.db)
            self.assertEqual(res_del["status"], "deleted")
            mock_del.assert_called_once()

        self.assertEqual(delete_project(created["id"], db=self.db)["status"], "deleted")


if __name__ == "__main__":
    unittest.main(verbosity=2)
