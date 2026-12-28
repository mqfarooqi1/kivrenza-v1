"""Exact regret, counterexamples and detached proof validation."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest

from kvz_capabilities import canonical, sha256
from kvz_integer_verify import OptimizationDenied
from kvz_regret import solve_regret
from kvz_regret_verify import verify_regret
from test_integer import reference
from test_regions import family, materialize, run_map
from test_sensitivity import scenario_pair


def alternatives():
    m = scenario_pair()
    m["constraints"] = [dict(id="one", coefficients=dict(a="1", b="1"), min="1", max="1")]
    return family(m)


def strict_edge():
    f = alternatives()
    m = f["model"]
    m["variables"][0]["effects"] = dict(normal="0", stress="1")
    m["variables"][1]["effects"] = dict(normal="4", stress="0")
    m["scenarios"][0].update(baseline="-2")
    m["scenarios"][1].update(baseline="0", require_positive=True)
    slopes = f["slopes"]["x"]["scenarios"]
    slopes["normal"]["baseline"] = "2"
    slopes["stress"]["baseline"] = "1"
    return f


def split_feasibility():
    f = alternatives()
    for s, base, slope in zip(f["model"]["scenarios"], ("0", "1"), ("1", "-1")):
        s.update(baseline=base, floor="1/2")
        f["slopes"]["x"]["scenarios"][s["id"]]["baseline"] = slope
    return f


def checked(f, **options):
    a, p, info = run_map(f)
    args = dict(trusted_sha256=sha256(a), **options)
    raw = solve_regret(a, p, **args)
    return verify_regret(raw, a, p, **args)["result"]


class RegretTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads(Path(__file__).with_name("regret.example.json").read_bytes())
        cls.a, cls.p, cls.info = run_map(cls.spec)
        cls.raw = solve_regret(cls.a, cls.p, trusted_sha256=sha256(cls.a))

    def verify(self, raw, **options):
        return verify_regret(raw, self.a, self.p, trusted_sha256=sha256(self.a), **options)

    def test_never_winning_compromise(self):
        r = self.verify(self.raw)["result"]
        self.assertEqual((r["status"], r["worst_regret"], r["values"]["c"]), ("maximum", "6", 1))
        self.assertEqual(self.info["summary"]["distinct_winners"], 2)
        self.assertTrue(all(c["winner"]["values"]["c"] == 0 for c in self.info["cells"]))
        self.assertEqual(self.raw, solve_regret(self.a, self.p, trusted_sha256=sha256(self.a)))

    def test_exhaustive_allocations(self):
        worst = {}
        for x, y in product(range(11), repeat=2):
            rows = list(reference(materialize(self.spec, F(x, 10), F(y, 10))))
            best = max(score[0] for _, _, score, ok in rows if ok)
            for v, _, score, ok in rows:
                if ok:
                    worst[v] = max(worst.get(v, 0), best-score[0])
        self.assertEqual(worst, {(1,0,0): 10, (0,1,0): 10, (0,0,1): 6})

    def test_open_supremum_and_boundary_only(self):
        f = strict_edge()
        r = checked(f, tolerance="1/1000000")
        self.assertEqual((r["status"], r["worst_regret"], r["limit"][0]), ("supremum", "2", "0"))
        self.assertGreater(F(r["witness"][0]), 0)
        self.assertTrue(0 < 2-F(r["witness_regret"]) <= F(1, 1000000))
        self.assertEqual(checked(f, upper=("0","1"))["worst_regret"], "0")
        self.assertEqual(checked(f, lower=("1/100","0"))["values"]["b"], 1)

    def test_interior_budget_jump(self):
        f = alternatives()
        m = f["model"]
        m["variables"][0].update(cost="2")
        m["scenarios"][0].update(baseline="-1")
        m["scenarios"][1].update(baseline="1")
        f["slopes"]["x"]["budget"] = "2"
        slopes = f["slopes"]["x"]["scenarios"]
        slopes["normal"]["baseline"] = "1"
        slopes["stress"]["baseline"] = "-1"
        r = checked(f)
        self.assertEqual((r["worst_regret"], r["witness"][0]), ("1","1/2"))

    def test_feasible_everywhere_without_common_decision(self):
        f = split_feasibility()
        self.assertEqual(run_map(f)[2]["summary"]["infeasible_cells"], 0)
        self.assertEqual(checked(f), {"status":"no_common_decision"})
        self.assertEqual(checked(f, upper=("1/2","1"))["values"]["a"], 1)

    def test_empty_frontier_and_infeasible_region(self):
        f = alternatives()
        f["model"]["budget"] = "0"
        self.assertEqual(checked(f)["status"], "no_common_decision")
        f["slopes"]["y"]["budget"] = "1"
        self.assertEqual(checked(f)["status"], "no_common_decision")
        self.assertEqual(checked(f, lower=("0","1"))["worst_regret"], "0")

    def test_point_tie_and_secondary_rank(self):
        f = alternatives()
        f["model"]["scenarios"][1]["baseline"] = "0"
        self.assertEqual(checked(f, lower=("1/3","0"), upper=("1/3","0"))["values"]["b"], 1)
        for s, w in zip(f["model"]["scenarios"], ("3/4","1/4")):
            s["weight"] = w
        self.assertEqual(checked(f)["values"]["a"], 1)

    def test_query_binding_and_cancellation(self):
        for kw in [dict(upper=("0","1")), dict(tolerance="1"), dict(lower=("2","0")),
                   dict(tolerance="0"), dict(lower=("1","0"), upper=("0","1"))]:
            with self.assertRaises(OptimizationDenied):
                self.verify(self.raw, **kw)
        stop = Event()
        stop.set()
        with self.assertRaises(OptimizationDenied):
            self.verify(self.raw, cancel_event=stop)
        with self.assertRaises(OptimizationDenied):
            solve_regret(self.a, self.p, trusted_sha256="0"*64)
        with self.assertRaises(OptimizationDenied):
            verify_regret(self.raw, self.a, self.p+b" ", trusted_sha256=sha256(self.a))

    def test_reject_corruption(self):
        for change in [
            lambda c: c.update(regions_sha256="0"*64),
            lambda c: c["result"].update(worst_regret="5"),
            lambda c: c["result"].update(candidate=False),
            lambda c: c["result"]["values"].update(c=True),
            lambda c: c["result"].update(status="supremum"),
            lambda c: c.update(result={"status":"no_common_decision"}),
            lambda c: c["result"].update(witness=["1/2","1/2"]),
            lambda c: c["evidence"].pop(),
            lambda c: c["evidence"][0].update(cell=True),
            lambda c: c["evidence"][0].update(limit=["0","0"]),
            lambda c: c["evidence"].__setitem__(0, dict(corner=0, requirement=0)),
        ]:
            c = json.loads(self.raw)
            change(c)
            with self.assertRaises(OptimizationDenied):
                self.verify(canonical(c))

    def test_checker_rejects_suboptimal_and_wrong_tie(self):
        # Forge a true upper bound and real witness for a losing choice.
        for f, bad, gap in [(self.spec, (1,0,0), "10"), (alternatives(), (1,0), "0")]:
            f = deepcopy(f)
            if len(bad) == 2:
                f["model"]["scenarios"][1]["baseline"] = "0"
            a, p, info = run_map(f)
            args = dict(trusted_sha256=sha256(a))
            cert = json.loads(solve_regret(a, p, **args))
            frontier = json.loads(p)["junction"]["root_stages"][-1]["frontier"]
            k = frontier.index(list(bad))
            item = cert["evidence"][k]
            cell = info["cells"][item["cell"]]
            cert["result"].update(candidate=k, values=dict(zip("abc",bad)), worst_regret=gap,
                                  cell=item["cell"], limit=item["limit"], witness=item["limit"],
                                  witness_optimum=cell["winner"]["values"], witness_regret=gap)
            with self.assertRaisesRegex(OptimizationDenied, "insufficient_regret_bound"):
                verify_regret(canonical(cert), a, p, **args)

    def test_cli_and_detached_checker(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            a, p, out = [base / name for name in ("a", "p", "out")]
            a.write_bytes(self.a)
            p.write_bytes(self.p)
            args = ["--trust-sha256", sha256(self.a)]
            cmd = [sys.executable,"-B","-m","kvz_regret",a,p,*args,"--out",out]
            subprocess.run(cmd, check=True, capture_output=True)
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(out.read_bytes(), self.raw)
            code = ("import kvz_regret_verify as v,sys; "
                    "assert 'kvz_regret' not in sys.modules and 'kvz_regions' not in sys.modules; v.main()")
            run = subprocess.run([sys.executable,"-B","-c",code,a,p,out,*args],
                                 capture_output=True, check=True)
            self.assertTrue(json.loads(run.stdout)["verified"])

    def test_continuous_exhaustive_audit(self):
        from regret_audit import audit
        expected = json.loads(Path(__file__).with_name("regret_audit_results.json").read_bytes())
        self.assertEqual(json.loads(json.dumps(audit())), expected)

    def test_open_bound_cannot_hide_larger_shortfall(self):
        a, p, _ = run_map(strict_edge())
        args = dict(trusted_sha256=sha256(a))
        cert = json.loads(solve_regret(a, p, **args))
        r = cert["result"]
        r.update(status="maximum", limit=r["witness"], worst_regret=r["witness_regret"])
        with self.assertRaisesRegex(OptimizationDenied, "regret_counterexample"):
            verify_regret(canonical(cert), a, p, **args)

    def test_work_budget_includes_map_verification(self):
        f = deepcopy(self.spec)
        # Allow map construction, but leave too little for the extra search.
        f["model"]["limits"]["max_nodes"] = 1300
        a, p, _ = run_map(f)
        with self.assertRaisesRegex(OptimizationDenied, "node_limit"):
            solve_regret(a, p, trusted_sha256=sha256(a))
