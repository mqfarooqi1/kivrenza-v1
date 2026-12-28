"""Closed-form distances, independent enumeration and invalid certificates."""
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
from kvz_resilience import solve_resilience
from kvz_resilience_verify import verify_resilience
from test_regions import family, run_map, materialize
from test_integer import reference
from test_sensitivity import scenario_pair


def diagonal():
    m = scenario_pair()
    m["scenarios"][1]["baseline"] = "0"
    spec = family(m)
    spec["slopes"]["x"]["scenarios"]["normal"]["baseline"] = "1"
    spec["slopes"]["y"]["scenarios"]["stress"]["baseline"] = "1"
    return spec


def isolated():
    m = scenario_pair(True)
    m["budget"] = "0"
    spec = family(m)
    spec["slopes"]["x"]["scenarios"]["normal"]["baseline"] = "2"
    spec["slopes"]["x"]["scenarios"]["stress"]["baseline"] = "-2"
    spec["slopes"]["y"]["budget"] = "1"
    return spec


def exhaustive(spec, xy):
    model = materialize(spec, *map(F, xy))
    best = max(((score, x) for x, _, score, ok in reference(model) if ok), default=None)
    if best is None:
        return None
    return dict(zip(sorted(v["id"] for v in model["variables"]), best[1]))


class ResilienceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = diagonal()
        cls.a, cls.p, _ = run_map(cls.spec)

    def evaluate(self, origin, spec=None, **kwargs):
        if spec is None:
            spec, a, p = self.spec, self.a, self.p
        else:
            a, p, _ = run_map(spec)
        args = dict(origin=origin, trusted_sha256=sha256(a), **kwargs)
        raw = solve_resilience(a, p, **args)
        report = verify_resilience(raw, a, p, **args)
        self.assertEqual(report["origin_decision"], exhaustive(spec, origin))
        r = report["result"]
        if r["status"] != "unreachable":
            for k in ("limit", "witness"):
                self.assertEqual(r[k+"_decision"], exhaustive(spec, r[k]))
            self.assertNotEqual(r["witness_decision"], report["origin_decision"])
        return r

    def test_closed_and_open_tie(self):
        r = self.evaluate(("1/4", "3/4"), target="switch", metric="linf")
        self.assertEqual((r["status"], r["radius"], r["witness"]), ("minimum", "1/4", ["1/2","1/2"]))
        r = self.evaluate(("3/4", "1/4"), target="switch", metric="linf", tolerance="1/10000000")
        self.assertEqual((r["status"], r["radius"]), ("infimum", "1/4"))
        self.assertLessEqual(F(r["witness_distance"])-F(1,4), F(1,10000000))
        self.assertGreater(F(r["witness_distance"]), F(1,4))

    def test_zero_radius_and_unreachable(self):
        r = self.evaluate(("1/2", "1/2"))
        self.assertEqual((r["status"], r["radius"]), ("infimum","0"))
        self.assertEqual(self.evaluate(("0","1"), target="feasibility"), {"status":"unreachable"})
        self.assertEqual(self.evaluate(("0","0"), family(scenario_pair())), {"status":"unreachable"})

    def test_analytical_weighted_distances(self):
        # This family changes at x=y. Moving either axis costs min(wx,wy)
        # per unit gap under L1. Linf closes the gap by moving both axes.
        for x, y, w, metric in product((F(0), F(2,5), F(1)), (F(1,4), F(1)),
                                      (("1","1"), ("2","3"), ("5/3","1/7")), ("l1","linf")):
            with self.subTest(x=x, y=y, w=w, metric=metric):
                a, b = map(F,w)
                factor = min(a,b) if metric=="l1" else a*b/(a+b)
                r = self.evaluate((str(x),str(y)), weights=w, metric=metric)
                self.assertEqual(F(r["radius"]), abs(y-x)*factor)
                self.assertEqual(r["status"], "minimum" if x < y else "infimum")

    def test_isolated_feasible_point(self):
        r = self.evaluate(("0","0"), isolated(), target="feasibility")
        self.assertEqual((r["radius"], r["status"], r["witness"]), ("3/2","minimum",["1/2","1"]))
        r = self.evaluate(("1/2","1"), isolated(), target="feasibility")
        self.assertEqual((r["radius"],r["status"],r["witness_decision"]), ("0","infimum",None))
        with self.assertRaisesRegex(OptimizationDenied, "switch_requires_feasible_origin"):
            self.evaluate(("0","0"), isolated(), target="switch")

    def test_strict_feasibility(self):
        spec = family(scenario_pair(True))
        spec["model"]["scenarios"][0].update(baseline="-1",floor="0",require_positive=True)
        spec["slopes"]["x"]["scenarios"]["normal"]["baseline"] = "2"
        r = self.evaluate(("0","1/3"), spec, target="feasibility")
        self.assertEqual((r["status"], r["radius"]), ("infimum","1/2"))
        r = self.evaluate(("1","1/3"), spec, target="feasibility")
        self.assertEqual((r["status"], r["radius"]), ("minimum","1/2"))

    def test_counterexamples_and_bindings(self):
        args = dict(origin=("1/4","3/4"), metric="linf", trusted_sha256=sha256(self.a))
        raw = solve_resilience(self.a,self.p,**args)
        self.assertEqual(raw, solve_resilience(self.a,self.p,**args))
        def reject(fn):
            cert = json.loads(raw)
            fn(cert)
            with self.assertRaises(OptimizationDenied):
                verify_resilience(canonical(cert),self.a,self.p,**args)
        reject(lambda c:c.update(regions_sha256="0"*64))
        reject(lambda c:c.update(target_cells=0))
        reject(lambda c:c.update(result={"status":"unreachable"}))
        reject(lambda c:c["result"].update(witness_decision=None))
        reject(lambda c:c["result"].update(target_cell=True))
        reject(lambda c:c["result"].update(limit=["0","1"]))
        reject(lambda c:c["result"].update(radius="2/8"))
        # A real reversal farther along the same tie line is not the nearest.
        # Select the diagonal edge instead of relying on the solver's cell ID.
        _, _, result = run_map(self.spec)
        index = next(i for i,c in enumerate(result["cells"]) if c["dimension"]==1
                     and c["vertices"]==[["0","0"],["1","1"]])
        def farther(c):
            c["result"].update(limit=["3/8","3/8"], witness=["3/8","3/8"],
                               target_cell=index, radius="3/8", witness_distance="3/8")
        cert=json.loads(raw)
        farther(cert)
        with self.assertRaisesRegex(OptimizationDenied,"resilience_counterexample"):
            verify_resilience(canonical(cert),self.a,self.p,**args)
        for field,new in (("metric","l1"), ("origin",("0","0")), ("weights",("2","1")),
                          ("target","switch"), ("tolerance","1/7"), ("trusted_sha256","0"*64)):
            with self.assertRaises(OptimizationDenied):
                verify_resilience(raw,self.a,self.p,**dict(args,**{field:new}))
        with self.assertRaises(OptimizationDenied):
            verify_resilience(raw,self.a,self.p+b" ",**args)

    def test_limits_and_cancellation(self):
        args = dict(origin=("0","1"), trusted_sha256=sha256(self.a))
        for key, val in (("weights",("0","1")), ("tolerance","-1"), ("origin",("1","2")),
                         ("metric","unknown"), ("target","unknown")):
            with self.assertRaises(OptimizationDenied):
                solve_resilience(self.a,self.p,**dict(args,**{key:val}))
        event = Event()
        event.set()
        raw = solve_resilience(self.a,self.p,**args)
        for fn, params in ((solve_resilience,(self.a,self.p)), (verify_resilience,(raw,self.a,self.p))):
            with self.assertRaisesRegex(OptimizationDenied,"cancelled"):
                fn(*params, cancel_event=event, **args)
        with self.assertRaises(OptimizationDenied):
            verify_resilience(b"x"*1000001,self.a,self.p,**args)

    def test_independent_cli_and_exclusive_write(self):
        subprocess.run([sys.executable,"-B","-c",
                        "import sys,kvz_resilience_verify; assert not {'kvz_resilience','kvz_regions','kvz_junction','kivrenza'} & sys.modules.keys()"],check=True)
        with tempfile.TemporaryDirectory() as folder:
            a,p,c = [Path(folder)/n for n in ("approval","regions","certificate")]
            a.write_bytes(self.a)
            p.write_bytes(self.p)
            common = [str(a),str(p),"--at","1/4","3/4","--trust-sha256",sha256(self.a)]
            cmd = [sys.executable,"-B","-m","kvz_resilience",*common,"--out",str(c)]
            subprocess.run(cmd,capture_output=True,check=True)
            before=c.read_bytes()
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
            self.assertEqual(c.read_bytes(),before)
            checked=subprocess.run([sys.executable,"-B","-m","kvz_resilience_verify",*common,str(c)],
                                   capture_output=True,check=True,text=True)
            self.assertTrue(json.loads(checked.stdout)["verified"])


if __name__ == "__main__":
    unittest.main()
