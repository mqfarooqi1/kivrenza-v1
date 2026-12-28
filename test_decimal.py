from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest

from kvz_pipeline import analyse


class PrecisionTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=".")
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.source = Path("precision.kvz").read_text()

    def compare(self, records):
        (self.base / "precision.csv").write_text("account,amount\n" + records)
        actual = analyse(self.source, self.base)
        self.assertEqual(actual, analyse(self.source, self.base, stream=False))
        return actual["pipeline"]["rows"]

    def test_cancellation(self):
        rows = self.compare(Path("precision.csv").read_text().split("\n", 1)[1])
        self.assertEqual(rows["1"]["values"]["total"], "1/100")
        self.assertEqual(rows["1"]["values"]["average"], "1/200")
        self.assertEqual(rows["2"]["values"]["total"], "0")

    def test_mixed_scales(self):
        values = ["1", "-.4", "+.05", "-0.00", "9.", " 0.3 ", "2.0000000000000000001",
                  "-0.000000000000000001", "1"*70 + ".123", "3.2", "-10"]
        rng = random.Random(36)
        for _ in range(30):
            rng.shuffle(values)
            self.compare("".join(f"{rng.randrange(3)},{v}\n" for v in values))

    def test_multiple_columns(self):
        self.source = self.source.replace("summarise", "derive third = amount / 3\nsummarise")
        self.source = self.source.replace("low =", "other = sum(third)\n    low =")
        self.compare("A,1\nA,0.001\nB,-0.2\nA,-.1\n")

    def test_invalid(self):
        for token in ["1.2.3", ".", "1e2", "--1.0", "NaN"]:
            with self.assertRaisesRegex(ValueError, "row 2, column amount"):
                self.compare("A,1.00\nA," + token + "\n")
