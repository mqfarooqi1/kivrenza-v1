import unittest
from pathlib import Path
from kivrenza import run
from kvz_worlds import compare

demo = Path(__file__).with_name("worlds.kvz")
source = demo.read_text()


class WorldTests(unittest.TestCase):
    def test_parallel(self):
        self.assertEqual(run(demo, workers=1), run(demo, workers=3))

    def test_inheritance(self):
        rows = compare(source, 1)["worlds"]
        self.assertEqual(list(rows), ["baseline", "expanded", "busy_day"])
        self.assertEqual([r["spare"]["mean"] for r in rows.values()], ["10","20","-5"])
        self.assertEqual(rows["busy_day"]["spare"]["delta_mean"], "-15")
        self.assertAlmostEqual(rows["expanded"]["covered"]["delta_pp"], 13.5905122, places=5)

    def test_sibling(self):
        rows = compare(source.replace("extends expanded", "extends baseline"), 1)["worlds"]
        self.assertEqual(rows["busy_day"]["spare"]["mean"], "-15")
        self.assertEqual(rows["expanded"]["spare"]["mean"], "20")

    def test_recompute(self):
        src = source.replace("110", "demand + 10").replace("extends expanded","extends baseline")
        row = compare(src, 1)["worlds"]["busy_day"]
        self.assertEqual(row["spare"]["sd"], 0)
        self.assertEqual(row["covered"]["value"], 1)

    def test_errors(self):
        for broken in [source.replace("extends expanded","extends missing"),
                       source.replace("120","1/0"), source.replace("capacity : estimate = 120","typo : estimate = 1"),
                       source.replace("world expanded","world baseline"),source.strip()[:-1]]:
            with self.assertRaises(ValueError):
                compare(broken, 1)
