import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from marginmolt.sources import Crossref, passages


class SourceTests(unittest.TestCase):
    def test_paragraph_links_and_code(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "note.md").write_text("Claim [source](https://doi.org/10.1234/ABC).\n\n`10.1234/ignored`\n\n~~~\n10.1234/example\n~~~")
            self.assertEqual([(p.line, p.doi) for p in passages(root)], [(1, "10.1234/abc")])

    def test_bibtex_citations_and_publisher_links(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "library.bib").write_text("@article{Field2014, doi={10.1234/study}}")
            (root / "note.md").write_text("Claim [@Field2014].\n\nAnother [[Field2014]].\n\n[Source](https://publisher.example/doi/10.1234/paper)")
            self.assertEqual([(p.line, p.doi) for p in passages(root)],
                             [(1, "10.1234/study"), (3, "10.1234/study"), (5, "10.1234/paper")])

    def test_notice_needs_reverse_link(self):
        source = Crossref()
        source.records = {"10.1234/a": {"DOI": "10.1234/a", "updated-by": [{"type": "retraction", "DOI": "10.1234/b"}]}, "10.1234/b": {"DOI": "10.1234/b"}}
        with self.assertRaisesRegex(ValueError, "Unconfirmed"):
            list(source.notices("10.1234/a"))
