"""Local fixtures only. Never start or stop a model."""
from contextlib import ExitStack
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import session


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.record = self.root / "user-session.json"
        self.data = b'{"files":{"engine":"previous"}}'
        self.record.write_bytes(self.data)
        stack.enter_context(patch.object(sys, "argv", ["session.py"]))
        stack.enter_context(patch.object(session, "HOME", self.root))
        stack.enter_context(patch.object(session, "MARK", self.record))
        stack.enter_context(patch.object(session, "pins", return_value={"engine": "new"}))
        self.live = stack.enter_context(patch.object(session, "live", return_value=False))
        self.start = stack.enter_context(patch.object(session.glimmer, "main"))
        self.exclusive = stack.enter_context(patch.object(session.glimmer, "exclusive"))
        self.m5 = stack.enter_context(patch.object(session, "status"))
        self.process = stack.enter_context(patch.object(session.subprocess, "Popen"))

    def test_failed_restore_can_be_archived_without_touching_m5(self):
        with patch("builtins.input", side_effect=["Y", "n"]):
            with self.assertRaisesRegex(RuntimeError, "바뀌어"):
                session.start()
            self.assertEqual(self.record.read_bytes(), self.data)
            session.start()
        self.process.assert_not_called()
        self.m5.assert_not_called()
        self.start.assert_called_once()
        self.exclusive.assert_called_once()
        self.assertFalse(self.record.exists())
        saved, = self.root.glob("user-session-*.bak")
        self.assertEqual(saved.read_bytes(), self.data)

    def test_cancel_or_live_session_preserves_record(self):
        self.live.return_value = True
        with patch("builtins.input", side_effect=["", "n"]):
            session.start()
            with self.assertRaises(RuntimeError):
                session.start()
        self.assertEqual(self.record.read_bytes(), self.data)
        self.start.assert_not_called()
        self.m5.assert_not_called()

    def test_another_engine_or_new_session_blocks_normal_start(self):
        with patch("builtins.input", return_value="N"):
            self.exclusive.side_effect = RuntimeError("busy")
            with self.assertRaisesRegex(RuntimeError, "busy"):
                session.start()
            self.assertTrue(self.record.exists())
            self.exclusive.side_effect = None
            self.live.side_effect = [False, True]
            with self.assertRaises(RuntimeError):
                session.start()
        self.start.assert_not_called()

    def test_record_changed_while_deciding(self):
        def replace(_):
            self.record.write_bytes(b"new")
            return "N"
        with patch("builtins.input", side_effect=replace), self.assertRaises(RuntimeError):
            session.start()
        self.assertEqual(self.record.read_bytes(), b"new")
        self.start.assert_not_called()


class InstallerTests(unittest.TestCase):
    def test_installer_python_accepts_literal_paths_and_checks_size(self):
        script = (ROOT / "Install.ps1").read_text(encoding="utf-8-sig")
        cmd = re.search(r'& \$pyExe -I -B -c "([^"]+)" \$q4uWeights \$q4uMeta', script)
        self.assertIsNotNone(cmd)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "Kim's 로컬 모델"
            root.mkdir()
            weight = root / "model.gguf"
            meta = root / "Q4_U.json"
            stamp = 1797914672045806500
            weight.write_bytes(b"GGUF")
            for size in (5, 4):
                meta.write_text(json.dumps(dict(size=size, mtime=stamp)), encoding="utf-8-sig")
                result = subprocess.run([sys.executable, "-I", "-B", "-c", cmd[1], weight, meta],
                                        capture_output=True, timeout=10)
                if size != 4:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotEqual(weight.stat().st_mtime_ns, stamp)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(weight.stat().st_mtime_ns, stamp)
