import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import kivrenza
from kvz_frontend import expand_challenge, parse_source
from kvz_removal import lower, RemovalError


def source(name):
    return Path(name+".kvz").read_text()


class RemovalIR(unittest.TestCase):
    def test_round_trip(self):
        for name in ("retain", "people", "short"):
            text = source(name)
            short = lower(parse_source(text))
            self.assertEqual(short, lower(parse_source(expand_challenge(text))))
            self.assertEqual(short.mode, "fixed-reference")
            self.assertEqual(short.columns, parse_source(text).columns())
            self.assertEqual((short.start, short.end), ("2025", "2026"))

    def test_cli_without_data(self):
        with patch.object(sys, "argv", ["kivrenza", "paired.kvz", "--ir"]), \
                patch.object(kivrenza, "_csv_pairs", side_effect=AssertionError), \
                redirect_stdout(io.StringIO()) as out:
            kivrenza.main()
        plan = json.loads(out.getvalue())
        self.assertEqual(plan["schema"], "kivrenza.removal/1")
        self.assertEqual(plan["mode"], "paired")
        self.assertEqual(plan["floor"], 2)
        self.assertTrue(plan["show"])
        self.assertEqual(plan["columns"], ["year", "days", "patient_id"])

    def test_diagnostics(self):
        for name in ("people", "paired"):
            code = "# header\n" + source(name).replace("least 2 people", "least 2 records")
            with self.assertRaises(RemovalError) as caught:
                parse_source(code)
            self.assertEqual(caught.exception.line, len(code.splitlines()))
            self.assertEqual(caught.exception.code, "R103")
            self.assertIn("2 people", caught.exception.hint)
        with self.assertRaisesRegex(RemovalError, "Line 5: .*R102"):
            parse_source(source("people").replace("patient_id", "days"))
        with self.assertRaisesRegex(RemovalError, "R101"):
            parse_source(source("paired").split("challenge")[0])

    def test_whitespace_and_defaults(self):
        code = source("paired").split("retain")[0].replace("follow ", "follow\t")
        plan = lower(parse_source(code))
        self.assertEqual(plan.floor, 1)
        self.assertFalse(plan.explicit_floor)
        self.assertEqual(kivrenza.run_text(code)["minimum"], 2)
        with self.assertRaisesRegex(ValueError, "supports paired"):
            lower(parse_source("reveal 1"))

    def test_evidence(self):
        for name in ("paired", "people", "retain", "reversal"):
            self.assertEqual(kivrenza.export_evidence(name+".kvz", name == "people"),
                             Path(name+".evidence.json").read_bytes())
