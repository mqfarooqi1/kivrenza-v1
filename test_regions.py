"""Two-axis decision maps, including boundary-only and infeasible solutions."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
from threading import Event
import unittest

from kvz_capabilities import canonical, sha256
from kvz_integer_verify import OptimizationDenied
from kvz_region_geometry import member
from kvz_regions import solve_regions
from kvz_regions_verify import query_regions, seal_regions, verify_regions
from test_integer import reference, random_model
from test_sensitivity import scenario_pair


def family(model):
    slopes = {
        axis: dict(budget="0", scenarios={
            s["id"]: dict(baseline="0", floor="0") for s in model["scenarios"]
        }) for axis in ("x", "y")
    }
    return dict(model=model, slopes=slopes)


def materialize(spec, x, y):
    m = deepcopy(spec["model"])
    for axis, t in (("x", x), ("y", y)):
        slope = spec["slopes"][axis]
        m["budget"] = str(F(m["budget"]) + t * F(slope["budget"]))
        for s in m["scenarios"]:
            for key in ("baseline", "floor"):
                s[key] = str(F(s[key]) + t * F(slope["scenarios"][s["id"]][key]))
    return m


def run_map(spec):
    a = seal_regions(spec)
    trust = sha256(a)
    p = solve_regions(a, trusted_sha256=trust)
    result = verify_regions(p, a, trusted_sha256=trust, _cells=True)
    return a, p, result


def lookup(cells, x, y):
    matches = []
    for cell in cells:
        vertices = tuple(tuple(map(F, v)) for v in cell["vertices"])
        if member(vertices, (x, y)):
            matches.append(cell["winner"])
    if len(matches) != 1:
        raise AssertionError((x, y, len(matches)))
    return matches[0]


class RegionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads(Path(__file__).with_name("regions.example.json").read_bytes())
        cls.plan, cls.proof, cls.result = run_map(cls.spec)

    def test_large_example_and_equal_budget(self):
        stats = self.result["summary"]
        self.assertEqual(stats["assignments"], 2**25)
        self.assertEqual(stats["frontier_points"], 50)
        self.assertEqual(stats["distinct_winners"], 13)
        self.assertEqual(len(self.result["cells"]), 89)
        trust = sha256(self.plan)
        a = query_regions(self.proof, self.plan, "1/4", "0", trusted_sha256=trust)
        b = query_regions(self.proof, self.plan, "0", "1", trusted_sha256=trust)
        self.assertEqual((a["budget"], b["budget"]), ("9", "9"))
        self.assertEqual((a["winner"]["maximin"], b["winner"]["maximin"]), ("33/4", "6"))
        self.assertNotEqual(a["winner"]["values"], b["winner"]["values"])

    def test_enumerated_fixture_winners(self):
        # Independent enumeration of 66,834 assignments satisfying the
        # maximum budget and all 12 triangle constraints. Bits follow ID order.
        cases = [
            (1, 0, 4, "0000001111101010010000001", 33),
            (0, 1, 1, "0000001111101010100000001", 6),
            (1, 1, 1, "0000000000000000101010101", 1),
            (0, 0, 1, "0000111111101001000000001", 10),
            (1, 1, 2, "0000000000101010100101001", 11),
            (1, 2, 3, "0000000011101010100100001", 19),
            (2, 1, 3, "0000000000101010100101001", 19),
            (5, 11, 12, "0000000000101010101001001", 53),
            (1, 0, 1, "0000000000000101010010101", 6),
        ]
        for u, v, d, bits, scaled in cases:
            x, y = F(u, d), F(v, d)
            label = lookup(self.result["cells"], x, y)
            self.assertEqual("".join(str(q) for _, q in sorted(label["values"].items())), bits)
            line = label["maximin_affine"]
            self.assertEqual(F(line["intercept"]) + x*F(line["x"]) + y*F(line["y"]), F(scaled, d))

    def test_exact_area(self):
        area = F(0)
        for cell in self.result["cells"]:
            if cell["dimension"] != 2:
                continue
            vs = [tuple(map(F, p)) for p in cell["vertices"]]
            twice = sum(x*v-y*u for (x,y),(u,v) in zip(vs, vs[1:]+vs[:1]))
            self.assertGreater(twice, 0)
            area += twice/2
        self.assertEqual(area, 1)

    def test_isolated_point_and_strict_exclusion(self):
        m = scenario_pair(True)
        # With both quantities fixed, enforce x>=1/2 and x<=1/2
        # via scenario margins. Budget requires y>=1. Only (1/2,1) survives.
        m["budget"] = "0"
        f = family(m)
        f["slopes"]["x"]["scenarios"]["normal"]["baseline"] = "2"
        f["slopes"]["x"]["scenarios"]["stress"]["baseline"] = "-2"
        f["slopes"]["y"]["budget"] = "1"
        a, p, r = run_map(f)
        valid = [c for c in r["cells"] if c["winner"] is not None]
        self.assertEqual(len(valid), 1)
        self.assertEqual(valid[0]["vertices"], [["1/2", "1"]])
        self.assertEqual(query_regions(p, a, "1/2", "1", trusted_sha256=sha256(a))["status"], "optimal")
        m["scenarios"][0].update(baseline="-1", floor="0", require_positive=True)
        _, _, r = run_map(f)
        self.assertEqual(r["summary"]["distinct_winners"], 0)

    def test_exact_diagonal_tie_and_open_sides(self):
        m = scenario_pair()
        m["scenarios"][1]["baseline"] = "0"
        f = family(m)
        f["slopes"]["x"]["scenarios"]["normal"]["baseline"] = "1"
        f["slopes"]["y"]["scenarios"]["stress"]["baseline"] = "1"
        _, _, r = run_map(f)
        for x, y in ((F(1,2), F(1,2)), (F(1,2), F(500001,1000000)), (F(1,2), F(499999,1000000))):
            self.assertEqual(lookup(r["cells"], x, y)["values"], {"a": int(x < y), "b": int(x >= y)})

    def test_random_models_against_full_assignment_search(self):
        for seed in range(16):
            f = family(random_model(seed))
            sx, sy = f["slopes"]["x"], f["slopes"]["y"]
            sx["budget"] = "2"
            sx["scenarios"]["normal"].update(baseline="3/2", floor="-1")
            sy["scenarios"]["stress"].update(baseline="-1", floor="1/3")
            _, _, r = run_map(f)
            for x,y in product((F(0), F(1,3), F(1,2), F(1)), repeat=2):
                with self.subTest(seed=seed, x=x, y=y):
                    ref = max(((score, q) for q, _, score, ok in reference(materialize(f, x, y)) if ok), default=None)
                    label = lookup(r["cells"], x, y)
                    self.assertEqual(label is None, ref is None)
                    if ref:
                        self.assertEqual(tuple(label["values"].values()), ref[1])

    def test_reject_incomplete_or_forged_certificate(self):
        def reject(change):
            cert = json.loads(self.proof)
            change(cert)
            with self.assertRaises(OptimizationDenied):
                verify_regions(canonical(cert), self.plan, trusted_sha256=sha256(self.plan))

        def first_split(c):
            return next(node for tree in c["trees"] for node in tree if node["kind"] == "split")
        reject(lambda c: c["trees"].pop())
        reject(lambda c: c["trees"][-1].pop())
        reject(lambda c: c["trees"][0].append(dict(kind="leaf", winner=None)))
        reject(lambda c: c["trees"][0][0].update(winner=None))
        reject(lambda c: c["trees"][0][0]["winner"]["maximin_affine"].update(x="999"))
        reject(lambda c: first_split(c).update(line=["0", "1", "0"]))
        reject(lambda c: first_split(c).update(line=["0", "0", "0"]))
        reject(lambda c: c["junction"]["root_stages"][-1]["frontier"].pop())
        reject(lambda c: c["summary"].update(area_cells=0))
        reject(lambda c: c.update(family_sha256="0"*64))

    def test_invalid_model_limits_and_cancellation(self):
        f = family(scenario_pair())
        f["slopes"]["x"]["budget"] = "-1"
        f["slopes"]["y"]["budget"] = "-1"
        with self.assertRaises(OptimizationDenied):
            seal_regions(f)
        for k in ("max_nodes", "max_proof_bytes"):
            f = family(scenario_pair())
            f["model"]["limits"][k] = 1
            a = seal_regions(f)
            with self.assertRaises(OptimizationDenied):
                solve_regions(a, trusted_sha256=sha256(a))
        stop = Event()
        stop.set()
        with self.assertRaises(OptimizationDenied):
            verify_regions(self.proof, self.plan, trusted_sha256=sha256(self.plan), cancel_event=stop)
        with self.assertRaises(OptimizationDenied):
            query_regions(self.proof, self.plan, "0", "2", trusted_sha256=sha256(self.plan))
        with self.assertRaises(OptimizationDenied):
            verify_regions(self.proof, self.plan, trusted_sha256="0"*64)

    def test_checker_dependencies(self):
        subprocess.run([sys.executable, "-B", "-c",
                        "import sys,kvz_regions_verify; assert not {'kvz_regions','kvz_junction','kvz_sensitivity','kivrenza'} & sys.modules.keys()"], check=True)


if __name__ == "__main__":
    unittest.main()
