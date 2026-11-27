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


if __name__ == "__main__":
    unittest.main(verbosity=2)
