import unittest
from unittest.mock import patch, MagicMock
from app.services.setup_service import SetupService, _SETUP_STATE, reset_state


class TestSetupService(unittest.TestCase):
    def setUp(self):
        reset_state()
        self.svc = SetupService(ollama_url="http://127.0.0.1:11434")

    def test_initial_state(self):
        prog = self.svc.get_setup_progress()
        self.assertEqual(prog["status"], "idle")
        self.assertEqual(prog["progress"], 0.0)
        self.assertIsNone(prog["error"])

    @patch.object(SetupService, "_check_installed", return_value=True)
    @patch.object(SetupService, "_check_running", return_value=True)
    @patch.object(SetupService, "_check_default_model_installed", return_value=True)
    @patch.object(SetupService, "_get_version_string", return_value="ollama version is 0.5.4")
    def test_get_ollama_status_all_ready(self, mock_ver, mock_model, mock_run, mock_inst):
        status = self.svc.get_ollama_status()
        self.assertTrue(status["installed"])
        self.assertTrue(status["running"])
        self.assertTrue(status["default_model_installed"])
        self.assertEqual(status["version"], "ollama version is 0.5.4")

    @patch.object(SetupService, "_check_installed", return_value=False)
    @patch.object(SetupService, "_check_running", return_value=False)
    def test_get_ollama_status_not_installed(self, mock_run, mock_inst):
        status = self.svc.get_ollama_status()
        self.assertFalse(status["installed"])
        self.assertFalse(status["running"])
        self.assertFalse(status["default_model_installed"])
        self.assertIsNone(status["version"])

    @patch.object(SetupService, "_check_installed", return_value=True)
    @patch.object(SetupService, "_check_running", return_value=True)
    @patch.object(SetupService, "_check_default_model_installed", return_value=True)
    @patch.object(SetupService, "_sync_model_to_db")
    def test_auto_setup_already_installed_flow(self, mock_sync, mock_model, mock_run, mock_inst):
        self.svc._auto_setup_worker()
        prog = self.svc.get_setup_progress()
        self.assertEqual(prog["status"], "completed")
        self.assertEqual(prog["progress"], 100.0)
        self.assertEqual(prog["step"], "complete")
        self.assertIsNone(prog["error"])

    @patch.object(SetupService, "_check_installed", return_value=True)
    @patch.object(SetupService, "_check_running", return_value=False)
    @patch.object(SetupService, "_start_ollama_service", return_value=False)
    def test_auto_setup_service_start_failure(self, mock_start, mock_run, mock_inst):
        self.svc._auto_setup_worker()
        prog = self.svc.get_setup_progress()
        self.assertEqual(prog["status"], "failed")
        self.assertIsNotNone(prog["error"])


if __name__ == "__main__":
    unittest.main()
