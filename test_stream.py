import hashlib
import random
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from kvz_pipeline import analyse


PROGRAM = """take "in.csv"
keep x is present
derive net = x * 0.1 - y
keep net > -5
summarise by team {
    total = sum(net)
    average = mean(net)
    low = min(x)
    high = max(x)
}
rank total descending
reveal"""


class StreamingTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=".")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.csv = self.base / "in.csv"

    def check_both(self, source=PROGRAM):
        result = analyse(source, self.base)
        self.assertEqual(result, analyse(source, self.base, stream=False))
        return result

    def test_random_parity(self):
        rng = random.Random(308)
        for size in range(40):
            rows = ["team,x,y"]
            for _ in range(size):
                label = rng.choice(["001", "1", "A", "b"])
                x = rng.choice(["", "-.25", "+10", "0.1", "10.", "99"])
                rows.append(f"{label},{x},{rng.randrange(10)}")
            self.csv.write_bytes("\n".join(rows).encode())
            self.check_both()
            self.check_both(PROGRAM.replace("by team", "by net"))

    def test_raw_digest_and_record_numbers(self):
        data = b'\xef\xbb\xbfteam,x,y\r\n"a\r\nb",1,0\r\nA,,3\r\n"a\r\nb",2,0'
        self.csv.write_bytes(data)
        result = self.check_both()
        self.assertEqual(result["csv_sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(result["pipeline"]["rows"]["1"]["source_rows"], "1, 3")

    def test_large_and_compact(self):
        self.csv.write_bytes(b"team,x,y\n" + b"A,1,0\n"*10001)
        with patch.object(Path, "read_bytes", side_effect=AssertionError):
            item = analyse(PROGRAM+" totals", self.base)["pipeline"]["rows"]["1"]
            self.assertEqual(item["source_count"], "10001")
            self.assertNotIn("source_rows", item)
            self.assertEqual(item["values"]["total"], "10001/10")
            self.assertTrue(analyse(PROGRAM, self.base)["pipeline"]["rows"]["1"]["source_rows"].endswith(", 10001"))
        with self.assertRaisesRegex(ValueError, "10000"):
            analyse(PROGRAM.replace("min(", "median("), self.base)

    def test_line_numbers(self):
        for tail, error in [(b"A,2", "line 1: row 2"), (b"B,wrong,0", "line 3: row 2"),
                            (b",4,0", "line 10: row 2"), (b'"A,3,1', "line 1:")]:
            self.csv.write_bytes(b"team,x,y\nA,1,0\n"+tail)
            with self.assertRaisesRegex(ValueError, error):
                analyse(PROGRAM, self.base)

    def test_fallback(self):
        self.csv.write_bytes(b"team,x,y\nA,1,0\nA,3,0")
        source = PROGRAM.replace("min(", "median(")
        self.check_both(source)
        with self.assertRaisesRegex(ValueError, "streaming summary"):
            analyse(source+" totals", self.base)

    def test_plan_without_csv(self):
        path = self.base / "demo.kvz"
        for source, strategy in [(PROGRAM, "Streaming"), (PROGRAM.replace("min(", "median("), "Buffered")]:
            path.write_text(source, encoding="utf-8")
            self.assertIn(strategy, subprocess.check_output(
                [sys.executable, "-B", "kivrenza.py", str(path), "--plan"], text=True))
