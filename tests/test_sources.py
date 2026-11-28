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

    def test_footnotes_preprints_bib_urls_and_mixed_contexts(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "refs.bib").write_text("@article{K2020, doi={}, url={https://doi.org/10.1234/fromurl}}")
            (root / "note.md").write_text(
                "Smith et al. report [see @K2020, p. 4]. Also PMID: 12345678.\n\n"
                "Preprint https://www.biorxiv.org/content/10.1101/2020.01.02.345678v2.full.pdf and [^fn].\n\n"
                "[^fn]: https://doi.org/10.1234/foot\n"
                "See arXiv:2401.00001v1."
            )
            found = [(p.line, p.doi, p.mixed, p.context) for p in passages(root)]
            self.assertIn((1, "10.1234/fromurl", True, "Smith et al. report [see @K2020, p. 4]."), found)
            self.assertIn((1, "pmid:12345678", True, "Also PMID: 12345678."), found)
            self.assertIn((3, "10.1101/2020.01.02.345678", True, "Preprint https://www.biorxiv.org/content/10.1101/2020.01.02.345678v2.full.pdf and [^fn]."), found)
            self.assertIn((3, "10.1234/foot", True, "Preprint https://www.biorxiv.org/content/10.1101/2020.01.02.345678v2.full.pdf and [^fn]."), found)
            self.assertIn((6, "arxiv:2401.00001", False, "See arXiv:2401.00001v1."), found)

    def test_arxiv_markdown_links_and_null_updates(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "links.md").write_text("See [preprint](https://arxiv.org/abs/2402.12345v2) and [pubmed](https://pubmed.ncbi.nlm.nih.gov/25504724/) for details.", encoding="utf-8")
            self.assertEqual([(p.line, p.doi) for p in passages(root)], [(1, "arxiv:2402.12345"), (1, "pmid:25504724")])
        source = Crossref()
        source.records = {"10.1234/none": {"DOI": "10.1234/none", "updated-by": None}}
        self.assertEqual(list(source.notices("10.1234/none")), [])
