"""Temporary projects, local CPU, no driver, model or active server required."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
import coding
from edit_preview import Editor, MAX_CHANGES
from project_context import Files
import glimmer
import runtime_check
import session


class Fake:
    def __init__(self, response, native=False, finish=None):
        self.profile = {"engine": "stock" if native else "gufo2"}
        self.response = response
        self.finish = finish or ("tool_calls" if native else "stop")
        self.calls = []

    def ask(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        if self.profile["engine"] == "stock":
            return {"finish": self.finish}, "", [{"name": "propose_edits", "args": self.response}]
        return {"finish": self.finish}, self.response, []


def proposal(n):
    return json.dumps({"changes": [dict(before=f"value_{i:02} = 0", after=f"value_{i:02} = 1")
                                   for i in range(n)]})


class Editing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "검증 폴더"
        self.root.mkdir()
        self.target = self.root / "target.py"
        self.src = "".join(f"value_{i:02} = 0\n" for i in range(15))
        self.target.write_text(self.src, encoding="utf-8")
        self.reference = self.root / "helper.py"
        self.reference.write_text("def limit():\n    return 8\n\nunselected = 9\n", encoding="utf-8")
        self.editor = Editor(Files(self.root))

    def test_no_change_and_limits_on_both_routes(self):
        schema = coding.SCHEMA["properties"]["changes"]
        self.assertEqual((schema["minItems"], schema["maxItems"], MAX_CHANGES), (0, 12, 12))
        for native in (True, False):
            for n in (0, 1, 12, 13):
                with self.subTest(native=native, n=n):
                    local = Fake(proposal(n), native)
                    if n == 13:
                        with self.assertRaises(ValueError):
                            coding.propose(local, self.editor, "target.py", "검사")
                        self.assertEqual(len(local.calls), 2)
                    else:
                        diff = coding.propose(local, self.editor, "target.py", "검사")
                        self.assertEqual(bool(diff), n > 0)
                        self.assertEqual(len(local.calls), 1)
                    if n in (0, 13):
                        with self.assertRaises(ValueError):
                            self.editor.apply()
                    self.assertEqual(self.target.read_text(), self.src)

    def test_cut_duplicate_and_hidden_changes_rejected(self):
        for native in (True, False):
            for response, finish in ((proposal(1), "length"), ('{"changes":[', None),
                                     ('{"changes":[1],"changes":[]}', None),
                                     ('{"changes":[],"extra":"x"}', None)):
                with self.assertRaises(ValueError):
                    coding.propose(Fake(response, native, finish), self.editor, "target.py", "검사")
                with self.assertRaises(ValueError):
                    self.editor.apply()

    def test_references_are_selected_only_and_approval_is_required(self):
        local = Fake(proposal(1))
        before = self.reference.read_bytes()
        coding.propose(local, self.editor, "target.py", "수정", references=["helper.py::limit"])
        self.assertIn("return 8", str(local.calls))
        self.assertNotIn("unselected", str(local.calls))
        self.assertEqual(self.target.read_text(), self.src)
        self.assertEqual(self.editor.apply(), "target.py")
        self.assertIn("value_00 = 1", self.target.read_text())
        self.assertEqual(before, self.reference.read_bytes())
        self.assertEqual(self.editor.undo(), "target.py")
        self.assertEqual(self.target.read_text(), self.src)

    def test_reference_change_blocks_apply_and_secrets_never_sent(self):
        local = Fake(proposal(1))
        coding.propose(local, self.editor, "target.py", "수정", references=["helper.py#1-2"])
        self.reference.write_text("def limit():\n    return 11\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "참고"):
            self.editor.apply()
        self.reference.write_text("password = 'fake_test_value_123456789'\n")
        with self.assertRaises(ValueError):
            coding.propose(local, self.editor, "target.py", "검사", references=["helper.py"])
        self.assertEqual(len(local.calls), 1)
        self.assertEqual(self.target.read_text(), self.src)


class Runtime(unittest.TestCase):
    def test_diagnostics_never_pause_any_running_instance(self):
        with patch.object(sys, "argv", ["session.py", "--check"]), patch.object(session, "live") as live, \
                patch.object(glimmer, "check_profiles", return_value=[]) as inspect:
            with self.assertRaises(SystemExit) as caught:
                session.start()
            self.assertEqual(caught.exception.code, 2)
            inspect.assert_called_once()
            live.assert_not_called()

    def test_missing_model_blocks_session_before_m5_request(self):
        with patch.object(sys, "argv", ["session.py"]), patch.object(session, "live", return_value=True), \
                patch.object(session, "status") as status, patch.object(glimmer, "command", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                session.start()
            status.assert_not_called()

    def test_device_data_moves_with_install_and_requires_both_libraries(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "한국어 경로"
            kit = base / "native/therock"
            for name in (".kpack/blas_lib_gfx1151.kpack", "bin/rocblas/library/gfx.dat",
                         "bin/hipblaslt/library/gfx.dat"):
                file = kit / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(b"fixture")
            self.assertEqual(runtime_check.rock(base, {}), kit)
            self.assertEqual(runtime_check.rock(base.parent, {"GLIMMER_THEROCK": str(kit)}), kit)
            file.unlink()
            with self.assertRaisesRegex(RuntimeError, "hipblaslt"):
                runtime_check.rock(base, {})

    def test_kit_accepts_nested_gfx1151_only_for_both_libraries(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder) / "장치별 설치"
            kit = base / "native/therock"
            (kit / ".kpack").mkdir(parents=True)
            (kit / ".kpack/blas_lib_gfx1151.kpack").write_bytes(b"fixture")
            for lib in ("rocblas", "hipblaslt"):
                directory = kit / "bin" / lib / "library/gfx1151"
                directory.mkdir(parents=True)
                (directory / "kernel.dat").write_bytes(b"fixture")
            self.assertEqual(runtime_check.rock(base, {}), kit)
            directory.rename(directory.parent / "gfx9999")
            with self.assertRaisesRegex(RuntimeError, "hipblaslt"):
                runtime_check.rock(base, {})

    def test_stock_preflight_does_not_require_hip_or_inactive_draft(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            weights = base / "bf16.gguf"
            weights.write_bytes(b"fixture")
            (base / "llama-server.exe").write_bytes(b"fixture")
            self.assertEqual(runtime_check.profile_issues(glimmer.config(depth=0), base, base,
                                                        {"bf16": weights}, {}), [])

    def test_custom_32k_and_long_runtime_are_different(self):
        p = glimmer.get_profile("fast")
        self.assertTrue(str(runtime_check.runtime_home(APP, glimmer.STOCK, p)).endswith(
                        str(Path("gufo2-long/runtime"))))
        p["ctx"] = 32768
        self.assertTrue(str(runtime_check.runtime_home(APP, glimmer.STOCK, p)).endswith(
                        str(Path("gufo2/runtime"))))
        self.assertEqual(glimmer.get_profile("Q4_H")["engine"], "gufo3")
        with self.assertRaisesRegex(ValueError, "long-context"):
            glimmer.command(dict(p, ctx=1048576, kv="q8_0"), 18263)

    def test_model_desk_noninteractive_long_request_counts_output_reserve(self):
        local = glimmer.Local(12, "test", glimmer.get_profile("fast"))
        with patch.object(local, "http", return_value={"input_tokens": 1048500}) as http:
            with self.assertRaisesRegex(ValueError, "공간"):
                local.ask([{"role": "user", "content": "질문"}], limit=128, show=False)
            self.assertEqual(http.call_args.args[0], "/v1/chat/completions/input_tokens")
            self.assertEqual(http.call_args.args[1]["max_tokens"], 128)
        with patch.object(local, "http", return_value={"input_tokens": True}):
            with self.assertRaisesRegex(RuntimeError, "계수"):
                local.ask([{"role": "user", "content": "문" * 20000}], show=False)
