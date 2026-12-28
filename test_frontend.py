import unittest
from unittest.mock import patch
from pathlib import Path

import kivrenza
from kvz_data import columns
from kvz_frontend import inspect_source
from kivrenza_play import GALLERY


class FrontendTests(unittest.TestCase):
    def test_gallery_without_inputs(self):
        with patch.object(Path, "read_bytes", side_effect=AssertionError), \
                patch.object(Path, "open", side_effect=AssertionError):
            forms = {inspect_source(text)["form"] for text in GALLERY["examples"].values()}
        self.assertEqual(forms, {"model", "pipeline", "worlds", "effect",
                                 "breakpoint", "challenge", "reversal", "question", "paired"})

    def test_adapter_comments(self):
        for name in ("ask.kvz", "explore.kvz", "within.kvz", "reversal.kvz",
                     "demo.kvz", "challenge.kvz", "paired.kvz", "people.kvz", "retain.kvz"):
            src = GALLERY["examples"][name]
            annotated = "\ufeff# heading\n" + "\n".join(
                line+" # inline" for line in src.splitlines())
            self.assertEqual(columns(annotated), columns(src))
            self.assertEqual(inspect_source(annotated)["columns"], columns(src))

    def test_quoted_braces(self):
        info = inspect_source('# title\nwhen 1 > 0 {\nreveal "# }"\n} # {')
        self.assertEqual((info["block_depth"], info["first_line"], info["code_lines"]), (1, 2, 3))

    def test_diagnostics(self):
        for src, msg in [('take "a.csv"\n}', "Line 2"), ('# comment', "No statements"),
                         ('tak "a.csv"', "unrecognised"), ('when true {', "missing closing"),
                         ('reveal "oops', "unterminated")]:
            with self.assertRaisesRegex(ValueError, msg):
                inspect_source(src)

    def test_evidence_consistency(self):
        self.assertTrue(inspect_source(GALLERY["examples"]["reversal.kvz"])["evidence"])
        self.assertFalse(inspect_source(GALLERY["examples"]["challenge.kvz"])["evidence"])
        self.assertEqual(kivrenza.export_evidence("reversal.kvz"), Path("reversal.evidence.json").read_bytes())
