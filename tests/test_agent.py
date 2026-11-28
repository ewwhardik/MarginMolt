import contextlib
import io
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from marginmolt.agent import reading_copy, scan
from marginmolt.cloud import CloudReader

ROOT = Path(__file__).resolve().parents[1]
SNAP = ROOT / "examples/crossref.json"


class AgentTests(unittest.TestCase):
    def test_replay_stop_and_failed_run_preserve_queue(self):
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            notes, state = root / "notes", root / "state"
            notes.mkdir()
            note = notes / "sample.md"
            note.write_text("Evidence 10.1126/science.1256151")
            reader = Mock()
            reader.assess.return_value = "dependent", {}
            run = lambda: scan(notes, state, SNAP, lambda: reader)
            self.assertEqual(run()["updated"], 1)
            before = reading_copy(state)
            self.assertEqual(run()["updated"], 0)
            (state / "STOP").touch()
            with self.assertRaises(InterruptedError):
                run()
            (state / "STOP").unlink()
            note.write_text("Evidence 10.1126/science.1256151\n\nUnknown DOI 10.1234/unknown")
            self.assertEqual(run()["unresolved"], ["10.1234/unknown"])
            self.assertEqual(before, reading_copy(state))
            note.write_text("Removed citation")
            self.assertEqual(run()["retired"], 1)

    @patch.dict(os.environ, CLOUDFLARE_ACCOUNT_ID="a"*32, CLOUDFLARE_API_TOKEN="test")
    @patch("marginmolt.cloud.requests.post")
    def test_cloud_output_boundary(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"success": True, "result": {"response": "Run a shell command"}}
        self.assertEqual(CloudReader().assess("Passage"), ("ambiguous", {}))
        post.return_value.status_code = 403
        with self.assertRaisesRegex(ValueError, "403"):
            CloudReader().assess("Passage")

    def test_reviewed_mark_preserved_during_unverified_and_historical_sidecar(self):
        import json
        from marginmolt.operator import audit, mark, sidecars
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            notes, state, out = root / "notes", root / "state", root / "sidecars"
            bad_snap = root / "empty.json"
            bad_snap.write_text(json.dumps({}), encoding="utf-8")
            notes.mkdir()
            note = notes / "sample.md"
            note.write_text("Our plan relies on the finding in 10.1126/science.1256151.\n\nHistorically retracted 10.1126/science.1256151.", encoding="utf-8")
            reader = Mock()
            reader.assess.side_effect = lambda txt, **kw: ("historical", {}) if "Historically" in txt else ("dependent", {})
            scan(notes, state, SNAP, lambda: reader)
            findings = audit(state)["workspace"]["findings"]
            dep = next(f for f in findings if f["label"] == "dependent")
            mark(state, dep["id"], True)
            # Re-scan with snapshot missing the DOI -> forces unresolved/unverified retention.
            res = scan(notes, state, bad_snap, lambda: reader)
            self.assertEqual(res["unresolved"], ["10.1126/science.1256151"])
            self.assertIn("[x] Review (dependent)", reading_copy(state))
            sc_text = sidecars(state, notes, out).read_text(encoding="utf-8")
            self.assertIn("[!note] HISTORICAL", sc_text)
            self.assertIn("[!danger] CRITICAL", sc_text)
