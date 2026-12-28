from fractions import Fraction
from random import Random
from statistics import mean, median
import unittest

from kivrenza_play import execute, GALLERY


def audit(data, op="sum", direction="descending"):
    source = f"""take "sample.csv"
summarise by team {{
    score = {op}(x)
}}
rank score {direction}
explain ranking
test stability
reveal"""
    content = "team,x\n" + "".join(f"{key},{value}\n" for key, value in data)
    return execute(dict(source=source, upload=dict(name="sample.csv", content=content)))["pipeline"]["ranking"]


class RankingTests(unittest.TestCase):
    def test_gallery(self):
        r = execute(dict(source=GALLERY["examples"]["ranking.kvz"]))["pipeline"]["ranking"]
        self.assertEqual(r["gap"], "100")
        self.assertEqual(r["single_change"]["delta"], "-100")
        self.assertEqual(r["stability"]["affected_rows"], "1, 4")
        self.assertEqual(r["stability"]["worst"]["margin"], "-600")

    def test_ties_and_disappearing_groups(self):
        tied = audit([("A", 2), ("B", 2)])
        self.assertEqual(tied["stability"], dict(status="tied", tested=0))
        counts = audit([("A", 2), ("B", 1)])["stability"]["counts"]
        self.assertEqual(counts["leader_removed"], 1)
        self.assertEqual(counts["no_rival"], 1)
        self.assertEqual(audit([("A", 2), ("A", 1), ("B", 2)])["stability"]["counts"]["tied"], 1)

    def test_smallest_mean_adjustment_can_be_third(self):
        r = audit([("A", 10)]*5+[("B", 9)]*5+[("C", 8)], "mean")
        self.assertEqual(r["single_change"]["group"], "C")
        self.assertEqual(r["single_change"]["delta"], "2")

    def test_reject_unranked_or_single_group(self):
        with self.assertRaisesRegex(ValueError, "two groups"):
            audit([("A", 1)])
        with self.assertRaises(ValueError):
            execute(dict(source='take "sales.csv"\nrank revenue descending\ntest stability\nreveal'))

    def test_against_full_recomputation(self):
        rng = Random(901)
        for op, aggregate in dict(sum=sum, mean=mean, min=min, max=max, median=median).items():
            for direction, sign in [("ascending", -1), ("descending", 1)]:
                for _ in range(25):
                    data = [(team, rng.randint(-9, 12)) for team in "ABCD"[:rng.randint(2, 4)]
                            for _ in range(rng.randint(1, 6))]
                    rng.shuffle(data)

                    def scores(records):
                        groups = {}
                        for team, value in records:
                            groups.setdefault(team, []).append(Fraction(value))
                        return {k: sign*aggregate(v) for k,v in groups.items()}

                    original = scores(data)
                    leader = max(original, key=original.get)
                    result = audit(data, op, direction)
                    actual = result["stability"]
                    if list(original.values()).count(original[leader]) > 1:
                        self.assertEqual(actual["status"], "tied")
                        continue
                    expected = dict(retained=0, tied=0, overtaken=0, leader_removed=0, no_rival=0)
                    margins = []
                    for i in range(len(data)):
                        revised = scores(data[:i]+data[i+1:])
                        if leader not in revised:
                            expected["leader_removed"] += 1
                        elif len(revised) == 1:
                            expected["no_rival"] += 1
                        else:
                            margin = revised.pop(leader) - max(revised.values())
                            margins.append((margin, i+1))
                            expected["retained" if margin > 0 else "tied" if margin == 0 else "overtaken"] += 1
                    self.assertEqual(actual["counts"], expected)
                    if margins:
                        worst = actual["worst"]
                        self.assertEqual((Fraction(worst["margin"]), worst["source_row"]), min(margins))
                    if "single_change" in result:
                        c = result["single_change"]
                        i = c["source_row"]-1
                        data[i] = (data[i][0], data[i][1]+Fraction(c["delta"]))
                        adjusted = scores(data)
                        self.assertGreaterEqual(list(adjusted.values()).count(max(adjusted.values())), 2)
