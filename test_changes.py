from pathlib import Path
import unittest

import kivrenza
from kvz_source import format_source

EXAMPLE = Path("changes.kvz").read_text()
HEADER = EXAMPLE.split("sales =")[0]


def outputs(code):
    return list(kivrenza.run_text(code)["outputs"].values())


class ChangeTests(unittest.TestCase):
    def test_reuse(self):
        items = outputs(EXAMPLE)
        self.assertEqual([x["mean"] for x in items], ["20","10","25","-10","15"])
        for entry, diff in zip(items, ("20","12","33")):
            inner, = entry["explanation"]["calls"]
            self.assertEqual(inner["function"], "difference")
            self.assertEqual(inner["result"]["mean"], diff)
        self.assertEqual(format_source(EXAMPLE), EXAMPLE)
        self.assertEqual(outputs(EXAMPLE.replace("explain result", "")), items[-2:])

    def test_multiple_levels(self):
        source = HEADER + """define total from a to b
    return growth(a,b) + difference(a,b)
show total from 120 to 132
"""
        explained, = outputs(source+"explain result")
        trace = explained.pop("explanation")
        self.assertEqual(outputs(source), [explained])
        first, second = trace["calls"]
        self.assertEqual(first["calls"][0]["result"], second["result"])
        self.assertEqual(first["result"]["mean"], "10")
        self.assertEqual(explained["mean"], "22")

    def test_exact(self):
        data = HEADER + "x = [0.1, 0.3]\ny = difference across x\nshow y"
        self.assertEqual(outputs(data)[0]["mean"], "1/5")
        data = HEADER + "v : uncertain = 10 +/- 3\nx = [v, v]\ny = difference across x\nshow y"
        self.assertEqual(outputs(data)[0]["sd"], 0)

    def test_errors(self):
        for extra, message in [
            ("x = [1,0,3]\ny = growth across x", "pair 2.*require previous"),
            ("x = [1,2]\ny = growth across x\nz = growth across y", "F106"),
            ("x = [1,2]\nx = growth across x", "duplicate"),
            ("y = growth across absent", "unknown name"),
            ("show x\nexplain result", "F102")]:
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, message):
                kivrenza.run_text(HEADER+extra)
