import argparse
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from marginmolt.agent import reading_copy, scan
from marginmolt.mcp import serve
from marginmolt.model import Reader
from marginmolt.operator import audit, mark, sidecars
from marginmolt.research import Investigation, editorial, indexed
from marginmolt.sources import Crossref, Passage


class ResearchAndOperatorTests(unittest.TestCase):
    def test_indexed_and_editorial_diagnosis(self):
        rows = indexed("10.1126/science.1256151")
        self.assertTrue(rows and rows[0][0] == "retraction")
        source = Crossref()
        source.records = {
            "10.1126/science.1256151": {
                "DOI": "10.1126/science.1256151",
                "title": ["When contact changes minds"],
                "updated-by": [{"type": "retraction", "DOI": "10.1126/science.aac6638"}],
            },
            "10.1126/science.aac6638": {
                "DOI": "10.1126/science.aac6638",
                "title": ["Editorial retraction"],
                "published": {"date-parts": [[2015, 6, 5]]},
            },
        }
        diag = editorial(source, "10.1126/science.1256151", "10.1126/science.aac6638", "dependent", "We rely on the data and effect estimate.")
        self.assertEqual(diag["risk"], "CRITICAL")
        self.assertEqual(diag["noticeType"], "retraction")

    def test_resolve_chains_and_replacements_with_fallback(self):
        source = Crossref()
        source.records = {
            "10.1126/science.aad9713": {
                "DOI": "10.1126/science.aad9713",
                "title": ["Durably reducing transphobia"],
                "reference": [{"DOI": "10.9999/broken"}, {"DOI": "10.1126/science.1256151"}],
            },
            "10.1126/science.1256151": {
                "DOI": "10.1126/science.1256151",
                "title": ["When contact changes minds: experiment on attitudes"],
                "updated-by": [{"type": "retraction", "DOI": "10.1126/science.aac6638"}],
            },
            "10.1126/science.aac6638": {
                "DOI": "10.1126/science.aac6638",
                "title": ["Editorial retraction"],
                "update-to": [{"type": "retraction", "DOI": "10.1126/science.1256151"}],
            },
            "10.9999/broken": {"DOI": "10.9999/broken"},
            "10.1000/good-followup": {"DOI": "10.1000/good-followup", "title": ["Valid follow-up"]},
        }
        # Bypass live records gate in Investigation.get by mocking get directly
        inv = Investigation(source, lambda: None)
        def fake_get(url, params=None):
            if "europepmc" in url:
                return {"resultList": {"result": [{"id": "99", "source": "MED", "doi": "10.1000/pmid-doi"}]}}
            if "datacite.org" in url:
                return {"data": {"attributes": {"relatedIdentifiers": [{"relationType": "IsPublishedIn", "relatedIdentifierType": "DOI", "relatedIdentifier": "10.1000/arxiv-pub"}]}}}
            if "semanticscholar.org" in url and "/references" in url:
                return {"data": [{"citedPaper": {"externalIds": {"DOI": "10.1126/science.1256151"}}, "contexts": ["We used their baseline estimate directly."]}]}
            if "openalex.org" in url:
                return {"results": []}
            if "semanticscholar.org" in url and "/paper/search" in url:
                return {"data": [
                    {"externalIds": {"DOI": "10.1126/science.1256151"}, "title": "When contact changes minds retracted", "year": 2014, "citationCount": 100},
                    {"externalIds": {"DOI": "10.1000/good-followup"}, "title": "Contact changes minds experiment replication", "year": 2018, "citationCount": 42},
                ]}
            return {}
        inv.get = fake_get
        self.assertEqual(inv.resolve("pmid:99"), ["10.1000/pmid-doi"])
        self.assertEqual(inv.resolve("arxiv:2401.00001"), ["10.48550/arxiv.2401.00001", "10.1000/arxiv-pub"])

        reader = Mock()
        reader.assess.return_value = ("dependent", {})
        p = Passage("note.md", 3, "Our claim builds on 10.1126/science.aad9713.", "10.1126/science.aad9713")
        chains = inv.chains(p, reader)
        self.assertEqual(len(chains), 1)
        self.assertEqual(chains[0]["verdict"], "chain_dependent")
        self.assertEqual([r["doi"] for r in chains[0]["replacements"]], ["10.1000/good-followup"])

    def test_operator_mark_audit_sidecars_and_mcp(self):
        snap = Path(__file__).resolve().parents[1] / "examples/crossref.json"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            notes, state, out = root / "notes", root / "state", root / "sidecars"
            notes.mkdir()
            (notes / "a.md").write_text("Our outreach relies on this finding. 10.1126/science.1256151", encoding="utf-8")
            reader = Mock()
            reader.assess.return_value = ("dependent", {})
            with redirect_stdout(io.StringIO()):
                scan(notes, state, snap, lambda: reader)
            data = audit(state)["workspace"]
            self.assertEqual(len(data["findings"]), 1)
            fid = data["findings"][0]["id"]
            mark(state, fid, True)
            self.assertIn("[x] Review (dependent)", reading_copy(state))
            sidecar_path = sidecars(state, notes, out)
            self.assertTrue(sidecar_path and sidecar_path.exists())
            self.assertIn("[!danger]", sidecar_path.read_text(encoding="utf-8"))

            reqs = "\n".join([
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_audit_trail", "arguments": {}}}),
            ]) + "\n"
            buf = io.BytesIO(reqs.encode("utf-8"))
            stdout_buf = io.StringIO()
            with patch("sys.stdin", new=Mock(buffer=buf)), redirect_stdout(stdout_buf):
                serve(argparse.Namespace(notebook=notes, state=state, snapshot=snap))
            replies = [json.loads(line) for line in stdout_buf.getvalue().splitlines()]
            self.assertEqual(replies[0]["result"]["serverInfo"]["name"], "MarginMolt")
            self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]}, {"scan_notebook","trace_citation_chain","suggest_replacements","check_passage","propose_safe_rewrite","get_audit_trail","audit_rag_chunks","verify_agent_plan"})
            self.assertEqual(len(json.loads(replies[2]["result"]["content"][0]["text"])["findings"]), 1)

    def test_negation_not_promoted_to_dependent(self):
        reader = Reader.__new__(Reader)
        reader.tokenizer = Mock()
        reader.tokenizer.encode.return_value = Mock(ids=[1, 2], attention_mask=[1, 1], type_ids=[0, 0])
        reader.session = Mock()
        reader.session.get_inputs.return_value = [Mock(name="input_ids"), Mock(name="attention_mask"), Mock(name="token_type_ids")]
        for item, name in zip(reader.session.get_inputs.return_value, ["input_ids", "attention_mask", "token_type_ids"]):
            item.name = name
        # Low-confidence dependent signal (~0.35), low historical (<0.05)
        import numpy as np
        reader.session.run.side_effect = [
            [np.array([[0.3, 0.9, 0.0]])],
            [np.array([[-3.0, 1.0, 0.0]])],
        ]
        label, _ = reader.assess("We do not rely on the study's result.")
        self.assertEqual(label, "ambiguous")

        # Never relied negation blocked, while borderline fieldwork reliance (>0.20) promoted
        reader.session.run.side_effect = [
            [np.array([[-0.25, 0.9, 0.0]])],
            [np.array([[-3.0, 1.0, 0.0]])],
        ]
        self.assertEqual(reader.assess("We never relied on the study.")[0], "ambiguous")

    def test_audit_before_scan_null_json_and_mcp_nondict(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            state, notes = root / "state", root / "notes"
            state.mkdir(); notes.mkdir()
            empty = audit(state)["workspace"]
            self.assertEqual(empty["status"], "idle")
            self.assertEqual(empty["findings"], [])

            buf = io.BytesIO(b"[]\n123\n")
            out = io.StringIO()
            with patch("sys.stdin", new=Mock(buffer=buf)), redirect_stdout(out):
                serve(argparse.Namespace(notebook=notes, state=state, snapshot=None))
            replies = [json.loads(line) for line in out.getvalue().splitlines()]
            self.assertEqual(len(replies), 2)
            self.assertIn("error", replies[0])
            self.assertIsNone(replies[0]["id"])

        source = Crossref()
        source.records = {
            "10.1234/p": {"DOI": "10.1234/p", "title": None, "updated-by": [{"type": "retraction", "DOI": "10.1234/n"}], "reference": None, "relation": None},
            "10.1234/n": {"DOI": "10.1234/n", "title": None, "published": None},
        }
        diag = editorial(source, "10.1234/p", "10.1234/n", "historical", "Retracted notice")
        self.assertEqual(diag["risk"], "HISTORICAL")
        inv = Investigation(source, lambda: None)
        inv.get = lambda url, params=None: {"resultList": None, "data": None, "results": None}
        self.assertEqual(inv.resolve("pmid:1"), [])
        self.assertEqual(inv.resolve("arxiv:2401.00001"), ["10.48550/arxiv.2401.00001"])
        self.assertEqual(inv.replacements("10.1234/p"), [])
        self.assertEqual(inv.chains(Passage("a.md", 1, "text", "10.1234/p"), Mock()), [])

        # Keenable fallback when OpenAlex and Semantic Scholar yield nothing
        source2 = Crossref()
        source2.records = {
            "10.1126/science.1256151": {"DOI": "10.1126/science.1256151", "title": ["When contact changes minds: an experiment on attitudes"]},
            "10.1000/keenable-rep": {"DOI": "10.1000/keenable-rep", "title": ["Contact changes minds experiment replication"]},
        }
        inv2 = Investigation(source2, lambda: None)
        inv2.get = lambda url, params=None: {}
        inv2.post_json = lambda url, payload, extra_headers=None: {"results": [{"title": "Contact changes minds experiment replication", "url": "https://doi.org/10.1000/keenable-rep", "snippet": "Replication study"}]} if "keenable.ai" in url else {}
        self.assertEqual([r["doi"] for r in inv2.replacements("10.1126/science.1256151")], ["10.1000/keenable-rep"])
