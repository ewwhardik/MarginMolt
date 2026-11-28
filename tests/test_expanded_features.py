import argparse
import io
import json
import sqlite3
import sys
import unittest
import xml.etree.ElementTree as ET
import zlib
from contextlib import closing, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from marginmolt.agent import reading_copy, scan
from marginmolt.mcp import serve
from marginmolt.operator import (
    _validate_webhook_url,
    audit,
    compute_signals,
    format_webhook_payload,
    generate_patch,
    mark,
    propose_rewrite,
    status_summary,
)
from marginmolt.research import Investigation, build_atom_feed, editorial
from marginmolt.sources import Crossref, Passage, passages
from scripts.pr_audit import audit_diff


def _build_minimal_pdf(text_stream_bytes):
    compressed = zlib.compress(text_stream_bytes)
    header = b"%PDF-1.4\n"
    obj1 = b"1 0 obj\n<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(compressed) + compressed + b"\nendstream\nendobj\n"
    trailer = b"trailer\n<< /Size 2 >>\n%%EOF\n"
    return header + obj1 + trailer


class ExpandedFeaturesTests(unittest.TestCase):
    def test_line_shift_preserves_reviewed_mark_in_cli(self):
        snap = ROOT / "examples/crossref.json"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            notes, state = root / "notes", root / "state"
            notes.mkdir()
            note = notes / "draft.md"
            note.write_text("Our outreach relies on this finding. 10.1126/science.1256151", encoding="utf-8")
            reader = Mock()
            reader.assess.return_value = ("dependent", {})
            with redirect_stdout(io.StringIO()):
                scan(notes, state, snap, lambda: reader)
            fid = audit(state)["workspace"]["findings"][0]["id"]
            mark(state, fid, True)
            self.assertIn("[x] Review (dependent)", reading_copy(state))

            # Shift paragraph down 4 lines by adding new heading & prose above
            note.write_text(
                "# Added Header\n\nNew introductory paragraph above existing claims.\n\n"
                "Our outreach relies on this finding. 10.1126/science.1256151",
                encoding="utf-8",
            )
            with redirect_stdout(io.StringIO()):
                scan(notes, state, snap, lambda: reader)
            data = audit(state)["workspace"]
            self.assertEqual(data["findings"][0]["line"], 5)
            self.assertTrue(data["findings"][0]["done"])
            self.assertIn("[x] Review (dependent)", reading_copy(state))
            self.assertIn("reviewed", status_summary(state).lower())

    def test_latex_pdf_prose_and_zotero_sources(self):
        snap = ROOT / "examples/crossref.json"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            notes, state = root / "notes", root / "state"
            notes.mkdir()
            (notes / "refs.bib").write_text(
                "@article{lacour2014,\n  author={LaCour, Michael J and Green, Donald P},\n  year={2014},\n  doi={10.1126/science.1256151}\n}\n",
                encoding="utf-8",
            )
            (notes / "manuscript.tex").write_text(
                "% Ignored TeX comment 10.9999/ignored\n"
                "\\section{Methods}\n"
                "Our field experiment builds directly on \\citep[see][p.~4]{lacour2014} and \\href{https://doi.org/10.1126/science.aad9713}{follow-up}.\n"
                "\\begin{verbatim}\n10.9999/verbatim-ignored\n\\end{verbatim}\n",
                encoding="utf-8",
            )
            (notes / "prose.md").write_text(
                "Subsequent fieldwork built closely upon (LaCour & Green, 2014) while avoiding (Unknown, 2021).",
                encoding="utf-8",
            )
            pdf_bytes = _build_minimal_pdf(b"BT\n(Our analysis relies on the findings reported in 10.1126/science.1256151.) Tj\nET")
            (notes / "paper.pdf").write_bytes(pdf_bytes)

            extracted = list(passages(notes, resolve_prose=True))
            by_file = {(p.path, p.doi): p for p in extracted}
            self.assertIn(("manuscript.tex", "10.1126/science.1256151"), by_file)
            self.assertIn(("manuscript.tex", "10.1126/science.aad9713"), by_file)
            self.assertNotIn(("manuscript.tex", "10.9999/ignored"), by_file)
            self.assertNotIn(("manuscript.tex", "10.9999/verbatim-ignored"), by_file)
            self.assertIn(("prose.md", "10.1126/science.1256151"), by_file)
            self.assertEqual(by_file[("prose.md", "10.1126/science.1256151")].inferred_from, "(LaCour & Green, 2014)")
            self.assertIn(("paper.pdf", "10.1126/science.1256151"), by_file)

            # Zotero read-only SQLite test
            zdb = root / "zotero.sqlite"
            with closing(sqlite3.connect(zdb)) as conn, conn:
                conn.executescript(
                    "CREATE TABLE items (itemID INT PRIMARY KEY, key TEXT);"
                    "CREATE TABLE deletedItems (itemID INT PRIMARY KEY);"
                    "CREATE TABLE fields (fieldID INT PRIMARY KEY, fieldName TEXT);"
                    "CREATE TABLE itemDataValues (valueID INT PRIMARY KEY, value TEXT);"
                    "CREATE TABLE itemData (itemID INT, fieldID INT, valueID INT);"
                    "INSERT INTO items VALUES (1, 'ITEMKEEP'), (2, 'ITEMDEL');"
                    "INSERT INTO deletedItems VALUES (2);"
                    "INSERT INTO fields VALUES (1, 'DOI'), (2, 'title');"
                    "INSERT INTO itemDataValues VALUES (10, '10.1126/science.1256151'), (11, 'Contact changes minds'), (12, '10.9999/del');"
                    "INSERT INTO itemData VALUES (1,1,10),(1,2,11),(2,1,12);"
                )
            zitems = list(passages(zotero_db=zdb))
            self.assertEqual([(p.path, p.doi) for p in zitems], [("zotero://ITEMKEEP", "10.1126/science.1256151")])

            reader = Mock()
            reader.assess.return_value = ("dependent", {})
            with redirect_stdout(io.StringIO()):
                res = scan(None, state, snap, lambda: reader, zotero=zdb)
            self.assertEqual(res["tasks"], 1)

    def test_cites_graph_keenable_chain_signals_and_safe_patches(self):
        source = Crossref()
        source.records = {
            "10.1126/science.1256151": {
                "DOI": "10.1126/science.1256151",
                "title": ["When contact changes minds: An experiment on transmission of support for gay equality"],
                "author": [{"family": "LaCour"}],
                "updated-by": [{"type": "retraction", "DOI": "10.1126/science.aac6638"}],
            },
            "10.1126/science.aac6638": {
                "DOI": "10.1126/science.aac6638",
                "title": ["Retraction"],
                "update-to": [{"type": "retraction", "DOI": "10.1126/science.1256151"}],
            },
            "10.1126/science.aad9713": {
                "DOI": "10.1126/science.aad9713",
                "title": ["Durably reducing transphobia: A field experiment on door-to-door canvassing"],
                "published": {"date-parts": [[2016]]},
                "is-referenced-by-count": 936,
                "reference": [{"DOI": "10.1126/science.1256151"}],
            },
            "10.1000/corr": {
                "DOI": "10.1000/corr",
                "title": ["Corrected study"],
                "updated-by": [{"type": "correction", "DOI": "10.1000/erratum"}],
            },
            "10.1000/erratum": {"DOI": "10.1000/erratum", "title": ["Erratum"], "update-to": [{"type": "correction", "DOI": "10.1000/corr"}]},
        }
        diag = editorial(source, "10.1000/corr", "10.1000/erratum", "dependent", "We rely on this baseline.")
        self.assertEqual(diag["risk"], "CORRECTION_ON_RECORD")

        inv = Investigation(source, lambda: None)
        def fake_get(url, params=None):
            if "works/https://doi.org/" in url:
                return {"id": "https://openalex.org/W1983960628", "related_works": []}
            if "openalex.org/works" in url and "cites:W1983960628" in (params or {}).get("filter", ""):
                return {"results": [
                    {"doi": "https://doi.org/10.1126/science.aac6638", "display_name": "Retraction", "publication_year": 2015, "cited_by_count": 200, "is_retracted": False, "primary_location": {"source": {"type": "journal"}}},
                    {"doi": "https://doi.org/10.1126/science.aad9713", "display_name": "Durably reducing transphobia: A field experiment on door-to-door canvassing", "publication_year": 2016, "cited_by_count": 936, "is_retracted": False, "primary_location": {"source": {"type": "journal"}}, "abstract_inverted_index": {"canvassing": [1], "experiment": [2], "support": [3]}},
                ]}
            if "semanticscholar.org" in url and "/references" in url:
                return {"data": []}
            return {}
        def fake_post(url, payload, extra_headers=None):
            return {"results": [{"url": "https://example.org/news", "snippet": "Broockman and Kalla uncovered irregularities in retracted 2014 LaCour study 10.1126/science.1256151."}]}
        inv.get = fake_get
        inv.post_json = fake_post

        reps = inv.replacements("10.1126/science.1256151")
        self.assertEqual([r["doi"] for r in reps], ["10.1126/science.aad9713"])

        reader = Mock()
        reader.assess.side_effect = [("historical", {})]
        p = Passage("note.md", 4, "Compare 10.1126/science.aad9713.", "10.1126/science.aad9713")
        chains = inv.chains(p, reader)
        self.assertEqual(chains[0]["verdict"], "chain_contrasting_or_historical")
        self.assertEqual(chains[0]["contexts"][0]["source"], "keenable")

        finding = {
            "path": "draft.md", "line": 4, "doi": "10.1126/science.1256151", "notice": "10.1126/science.aac6638",
            "noticeType": "retraction", "quote": "We rely on 10.1126/science.1256151.", "label": "dependent",
            "replacements": reps, "inferredFrom": "(LaCour & Green, 2014)",
        }
        sigs = compute_signals(finding, source.records["10.1126/science.1256151"])
        self.assertIn("REPLICATION_AVAILABLE", sigs)
        self.assertIn("INFERRED_AUTHOR_YEAR", sigs)
        patch_obj = propose_rewrite(finding)
        self.assertEqual(patch_obj["kind"], "replace")
        self.assertIn("-We rely on 10.1126/science.1256151.", patch_obj["diff"])
        self.assertIn("Verified replacement for retracted 10.1126/science.1256151", patch_obj["diff"])
        self.assertIn("10.1126/science.aad9713", patch_obj["diff"])
        self.assertIn("@article{mm_", patch_obj["bibtex"])

    def test_topic_watch_atom_webhooks_mcp_v2_and_pr_bot(self):
        source = Crossref()
        source.records = {}
        inv = Investigation(source, lambda: None)
        inv.get = lambda url, params=None: {
            "results": [{"doi": "https://doi.org/10.1126/science.1256151", "display_name": "When contact <changes> & minds", "publication_year": 2014, "publication_date": "2014-12-12", "cited_by_count": 300, "primary_location": {"source": {"display_name": "Science"}}}]
        }
        items = inv.topic_watch("0000-0002-1825-0097")
        self.assertEqual(len(items), 1)
        atom_xml = build_atom_feed("Test <topic>", items)
        root_xml = ET.fromstring(atom_xml)
        self.assertTrue(root_xml.tag.endswith("feed"))

        with self.assertRaises(ValueError):
            _validate_webhook_url("http://hooks.slack.com/services/a/b/c")
        with self.assertRaises(ValueError):
            _validate_webhook_url("https://127.0.0.1/hook")
        slack = format_webhook_payload("hooks.slack.com", {"findings": [{"risk": "CRITICAL", "path": "a.md", "line": 3, "doi": "10.1/x", "label": "dependent", "done": False}]})
        self.assertIn("blocks", slack)

        # PR Audit Bot test
        diff_text = "+++ b/manuscript.md\n@@ -10,0 +11,1 @@\n+Our outreach relies on https://doi.org/10.1126/science.1256151.\n"
        reader = Mock()
        reader.assess.return_value = ("dependent", {})
        pr_res = audit_diff(diff_text, snapshot=ROOT / "examples/crossref.json", reader=reader)
        self.assertEqual(len(pr_res["comments"]), 1)
        self.assertIn("```suggestion", pr_res["comments"][0]["body"])

        # MCP v2 dynamic args test
        snap = ROOT / "examples/crossref.json"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            notes, state = root / "notes", root / "state"
            notes.mkdir(); state.mkdir()
            reqs = "\n".join([
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "check_passage", "arguments": {"text": "Our outreach relies on https://doi.org/10.1126/science.1256151."}}}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "propose_safe_rewrite", "arguments": {"text": "Our outreach relies on https://doi.org/10.1126/science.1256151."}}}),
            ]) + "\n"
            out = io.StringIO()
            with patch("sys.stdin", new=Mock(buffer=io.BytesIO(reqs.encode("utf-8")))), redirect_stdout(out):
                with patch("marginmolt.mcp.Reader", return_value=reader):
                    serve(argparse.Namespace(notebook=notes, state=state, snapshot=snap))
            replies = [json.loads(ln) for ln in out.getvalue().splitlines()]
            checked = json.loads(replies[0]["result"]["content"][0]["text"])
            patched = json.loads(replies[1]["result"]["content"][0]["text"])
            self.assertEqual(checked[0]["doi"], "10.1126/science.1256151")
            self.assertIn("-Our outreach relies", patched["diff"])


if __name__ == "__main__":
    unittest.main()
