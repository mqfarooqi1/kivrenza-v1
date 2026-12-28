import hashlib
import io
import json
import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import kivrenza
from kivrenza_verify import verify, canonical, recompute


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.raw = Path("reversal.csv").read_bytes()
        self.blob = kivrenza.export_evidence("reversal.kvz")

    def test_detached(self):
        self.assertNotIn("csv_base64", json.loads(self.blob)["payload"])
        self.assertNotIn(b"reversal.csv", self.blob)
        self.assertEqual(self.blob, kivrenza.export_evidence("reversal.kvz"))
        with self.assertRaisesRegex(ValueError, "original CSV"):
            verify(self.blob)
        with self.assertRaisesRegex(ValueError, "CSV fingerprint"):
            verify(self.blob, self.raw + b"\n")
        self.assertEqual(verify(self.blob, self.raw)["removed"], [3])

    def test_embedded(self):
        blob = kivrenza.export_evidence("reversal.kvz", True)
        digest = hashlib.sha256(blob).hexdigest()
        self.assertEqual(verify(blob, expected_hash=digest), verify(self.blob, self.raw))
        with self.assertRaisesRegex(ValueError, "Package fingerprint"):
            verify(blob+b" ", expected_hash=digest)
        with self.assertRaisesRegex(ValueError, "differs"):
            verify(blob, b"stale")

    def test_rehashed_forgery(self):
        for key, value in [("minimum", True), ("removed", [4]), ("after", "11"), ("target_count", 4)]:
            package = json.loads(self.blob)
            package["payload"]["result"][key] = value
            package["sha256"] = hashlib.sha256(canonical(package["payload"])).hexdigest()
            with self.assertRaisesRegex(ValueError, "Independent replay"):
                verify(canonical(package), self.raw)

    def test_invalid(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            verify(b'{"payload":1,"payload":2}')
        with self.assertRaisesRegex(ValueError, "integrity"):
            verify(self.blob.replace(b"21/2", b"11"), self.raw)
        with self.assertRaisesRegex(ValueError, "removal-only"):
            kivrenza.export_evidence("challenge.kvz")

    def test_cli_no_overwrite(self):
        with TemporaryDirectory(dir=".") as folder:
            dest = Path(folder)/"proof.json"
            with patch.object(sys,"argv",["kivrenza","reversal.kvz","--evidence",str(dest)]), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                kivrenza.main()
                with self.assertRaises(SystemExit):
                    kivrenza.main()
                self.assertEqual(dest.read_bytes(), self.blob)

    def test_grid(self):
        base = Path("reversal.kvz").read_text()
        for values in product((-2, -1, 0, 1, 2), repeat=4):
            if not sum(values):
                continue
            op = "<" if sum(values) < 0 else ">"
            rows = [(2025, 0)] + [(2026, x) for x in values]
            raw = ("year,days\n"+"".join(f"{g},{x}\n" for g,x in rows)).encode()
            for limit in (0, 1, 3):
                spec = dict(group="year", field="days", operator=op, limit=limit,
                            target="2026", reference="2025")
                observed = recompute(spec, raw)
                source = base.replace("<", op).replace("2 records", f"{limit} records")
                result = kivrenza.run_rows(source, rows)
                self.assertEqual(observed["minimum"], result["minimum"])
                self.assertEqual(observed["first_tie"], result["first_tie"])
                self.assertEqual(observed["after"], result["current"])
                self.assertEqual(observed["removed"], [e["record"] for e in result["edits"].values()])
