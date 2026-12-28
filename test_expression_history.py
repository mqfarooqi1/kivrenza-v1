from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import unittest
import kivrenza
import kvz_language
from kivrenza_play import execute

CODE = Path("expression_history.kvz").read_text()

class ExpressionHistoryTests(unittest.TestCase):
    def test_selected_closure_and_exact_coefficients(self):
        r = kivrenza.run_text(CODE)
        self.assertEqual([(x["mean"], x["sd"]) for x in r["outputs"].values()], [("10", 0.0)])
        trace = r["history"]["changes[2]"]["expressions"]
        self.assertEqual(trace["method"], "syntactic-dependency-closure")
        self.assertEqual(trace["source_series"], "sales")
        self.assertEqual([x["position"] for x in trace["inputs"]], [2, 3])
        self.assertEqual([x["mean"] for x in trace["inputs"]], ["210", "220"])
        self.assertEqual([x["coefficients"] for x in trace["inputs"]], [{"base":"4"}, {"base":"4"}])
        self.assertEqual([x["name"] for x in trace["scalars"]], ["base", "multiplier", "adjusted"])
        self.assertEqual(trace["scalars"][-1]["dependencies"], ["base", "multiplier"])
        self.assertEqual([x["name"] for x in trace["functions"]], ["add", "adjust"])
        self.assertEqual(trace["functions"][-1]["calls"], ["add"])
        self.assertEqual(trace["output_coefficients"], [{"position": 2, "coefficients": {}}])
        raw = json.dumps(trace)
        for omitted in ("987654", "876543", "unrelated", "9000"):
            self.assertNotIn(omitted, raw)
        self.assertEqual(json.loads(json.dumps(r)), r)
        self.assertEqual(execute({"source": CODE})["history"], r["history"])

    def test_no_reevaluation_and_compatibility(self):
        old = CODE.replace("trace expressions\n", "")
        with patch.object(kvz_language, "expression", wraps=kvz_language.expression) as call:
            baseline = kivrenza.run_text(old)
            count = call.call_count
        with patch.object(kvz_language, "expression", wraps=kvz_language.expression) as call:
            traced = kivrenza.run_text(CODE)
            self.assertEqual(call.call_count, count)
        for field in ("outputs", "results", "functions"):
            self.assertEqual(baseline[field], traced[field])
        self.assertNotIn("history", baseline)
        self.assertNotIn("expressions", kivrenza.run_text(old+"explain origin")["history"]["changes[2]"])

    def test_literal_and_full_series(self):
        r = kivrenza.run_text("s = [0.1, 0.2]\nshow s\ntrace expressions")
        trace = r["history"]["s"]["expressions"]
        self.assertEqual([i["mean"] for i in trace["inputs"]], ["1/10", "1/5"])
        self.assertEqual(trace["scalars"], [])
        self.assertEqual(trace["functions"], [])
        self.assertEqual([x["position"] for x in trace["output_coefficients"]], [1, 2])

    def test_nested_module_with_guard(self):
        with TemporaryDirectory() as folder:
            (Path(folder)/"m.kvz").write_text("define ratio(a,b) {\nrequire b > 0\nreturn a / b\n}\n")
            code = 'import "m.kvz"\nlet numerator = 1\ns = [ratio(numerator,3),2]\nshow s at 1\ntrace expressions'
            trace = kivrenza.run_text(code, base_dir=folder)["history"]["s[1]"]["expressions"]
            self.assertEqual(trace["inputs"][0]["mean"], "1/3")
            self.assertEqual(trace["functions"][0]["source"], "m.kvz")
            self.assertEqual(trace["functions"][0]["requires"], ["b > 0"])
            self.assertEqual(trace["functions"][0]["return_line"], 3)

    def test_requests_compose_and_fail_in_wrong_context(self):
        r = kivrenza.run_text(CODE+"trace dependencies\nexplain origin")
        self.assertEqual(set(r["history"]["changes[2]"]), {"origin", "dependencies", "expressions"})
        with self.assertRaisesRegex(ValueError, "F108"):
            kivrenza.run_text(CODE+"trace expressions")
        with self.assertRaisesRegex(ValueError, "F107"):
            kivrenza.run_text("trace expressions")

    def test_cancelled_scalar_dependency_is_structural(self):
        r = kivrenza.run_text("x : uncertain = 10 +/- 0.5\nlet none = x-x\ns = [none,2]\nshow s at 1\ntrace expressions")
        trace = r["history"]["s[1]"]["expressions"]
        self.assertEqual([x["name"] for x in trace["scalars"]], ["x", "none"])
        self.assertEqual(trace["scalars"][0]["coefficients"], {"x":"1/2"})
        self.assertEqual(trace["scalars"][1]["coefficients"], {})
        self.assertEqual(trace["inputs"][0]["coefficients"], {})
