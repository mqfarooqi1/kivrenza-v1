"""End-to-end replay and exhaustive small cases for strategy explanations."""
from fractions import Fraction as F
from itertools import combinations, product
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from kvz_adaptive_verify import error_pair, reading_bounds
from kvz_capabilities import canonical, sha256
from kvz_cost_verify import replay
from kvz_integer_verify import OptimizationDenied
from kvz_sequential_verify import problem
from kvz_strategy import solve_strategy
from kvz_strategy_explain import explain_strategy, find_edits
from kvz_strategy_explain_verify import OutcomeRun, Reversal, replay_reversal, verify_explanation
from kvz_strategy_outcomes import extreme_gap
from strategy_audit import example
from test_precision import fixture
from test_regions import run_map
from test_regret import split_feasibility


class StrategyExplanationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.training, cls.options, full = example()
        cls.proposal = solve_strategy(*cls.training, **cls.options)
        cls.pinned = dict(cls.options, proposal=cls.proposal, trusted_proposal_sha256=sha256(cls.proposal))
        cls.trial = (*cls.training[:4], full, *cls.training[5:])
        cls.evaluation = solve_strategy(*cls.trial, **cls.pinned)
        cls.proof = explain_strategy(*cls.trial, evaluation=cls.evaluation, **cls.pinned)

    def test_morning_cap_and_thirty_case_reversal(self):
        result = verify_explanation(self.proof, *self.trial, evaluation=self.evaluation, **self.pinned)
        self.assertTrue(result["verified"])
        self.assertEqual(result["repair"]["constraining_workloads"], {
            "morning": dict(cap="3/10", increase="3/10", preferred_endpoint_increase="9/10")})
        rev = result["reversal"]
        self.assertEqual(rev["edits"], [{"start": 1, "count": 30, "from": ["1", "1/4"]}])
        self.assertEqual(rev["replacement"]["pair"], ["1/4", "1"])
        self.assertEqual(rev["minimum_changes"], 30)
        self.assertEqual(rev["bound"], dict(case_budget=29, saving="13/50", kind="minimum"))
        self.assertEqual(rev["counterfactual"], dict(action="keep_current", reason="insufficient_evidence",
                                                     saving="1/4"))

    def test_one_case_to_request_approval(self):
        obj = json.loads(self.training[4])
        obj["runs"].extend([dict(x="1", y="1/4", count=65), dict(x="1/4", y="1", count=35)])
        trial = (*self.trial[:4], canonical(obj), *self.trial[5:])
        evaluation = solve_strategy(*trial, **self.pinned)
        proof = explain_strategy(*trial, evaluation=evaluation, **self.pinned)
        rev = verify_explanation(proof, *trial, evaluation=evaluation, **self.pinned)["reversal"]
        self.assertEqual(rev["edits"], [{"start": 66, "count": 1, "from": ["1/4", "1"]}])
        self.assertEqual(rev["replacement"]["pair"], ["1", "1/4"])
        self.assertEqual(rev["counterfactual"]["action"], "request_approval")

    def test_unreachable_with_frozen_margin(self):
        guard = canonical(dict(json.loads(self.training[-1]), margin="1"))
        training, trial = (*self.training[:-1], guard), (*self.trial[:-1], guard)
        proposal = solve_strategy(*training, **self.options)
        pinned = dict(self.pinned, proposal=proposal, trusted_proposal_sha256=sha256(proposal))
        evaluation = solve_strategy(*trial, **pinned)
        proof = explain_strategy(*trial, evaluation=evaluation, **pinned)
        rev = verify_explanation(proof, *trial, evaluation=evaluation, **pinned)["reversal"]
        self.assertEqual(rev["status"], "unreachable")
        self.assertIsNone(rev["minimum_changes"])
        self.assertEqual(rev["bound"], dict(case_budget=100, saving="3/5", kind="maximum"))

    def test_tied_caps_and_single_order_blockers(self):
        workload = json.loads(self.training[2])
        workload["profiles"]["weekend"] = workload["profiles"]["morning"]
        from kvz_cost import solve_cost
        from kvz_shift import solve_shift
        for mode, log in (("mixed", self.training[4]), ("single", swap_log(self.training[4]))):
            opts = dict(self.options, mode=mode)
            base = (*self.training[:2], canonical(workload))
            base = (*base, solve_cost(*base, **opts))
            shift = solve_shift(*base, log, **opts)
            guard = json.loads(self.training[-1])
            guard["caps"]["weekend"] = guard["caps"]["morning"]
            training = (*base, log, shift, canonical(guard))
            proposal = solve_strategy(*training, **opts)
            proof = explain_strategy(*training, proposal=proposal, **opts)
            report = verify_explanation(proof, *training, proposal=proposal, **opts)
            self.assertIsNone(report["reversal"])
            expected = {"morning", "weekend"} if mode == "mixed" else {"evening"}
            self.assertEqual(set(report["repair"]["constraining_workloads"]), expected)
            if mode == "single":
                self.assertEqual(report["repair"]["reason"], "switch_blocked_by_caps")

    def test_tampering_and_pin_rejected(self):
        for edit in (
            lambda obj: obj["repair"]["constraining_workloads"].clear(),
            lambda obj: obj["reversal"]["edits"][0].update(count=29),
            lambda obj: obj["reversal"]["edits"][0].update(count=31),
            lambda obj: obj["reversal"]["edits"][0].update(start=2),
            lambda obj: obj["reversal"]["edits"].clear(),
            lambda obj: obj["reversal"]["replacement"].update(pair=["0", "1"]),
            lambda obj: obj.update(evaluation_sha256="0"*64),
        ):
            obj = json.loads(self.proof)
            edit(obj)
            with self.assertRaises(OptimizationDenied):
                verify_explanation(canonical(obj), *self.trial, evaluation=self.evaluation, **self.pinned)
        with self.assertRaisesRegex(OptimizationDenied, "strategy_pin_required"):
            explain_strategy(*self.trial, proposal=self.proposal, evaluation=self.evaluation, **self.options)

    def test_cli_roundtrip(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            paths = [root/str(i) for i in range(len(self.trial))]
            for path, data in zip(paths, self.trial):
                path.write_bytes(data)
            proposal, evaluation, out = [root/name for name in ("proposal", "evaluation", "explanation")]
            proposal.write_bytes(self.proposal)
            evaluation.write_bytes(self.evaluation)
            options = ["--mode", "mixed", "--max-regret", "0", "--trust-sha256", self.options["trusted_sha256"],
                       "--proposal", str(proposal), "--evaluation", str(evaluation),
                       "--trust-proposal-sha256", sha256(self.proposal)]
            cmd = [sys.executable, "-B", "-m", "kivrenza", "strategy", "explain", *paths, *options, "--out", out]
            subprocess.run(cmd, capture_output=True, check=True)
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(out.read_bytes(), self.proof)
            code = ("import kivrenza,sys; kivrenza.main(); "
                    "assert not {'kvz_strategy_explain','kvz_strategy'}.intersection(sys.modules)")
            verify = [sys.executable, "-B", "-c", code, "strategy", "verify-explanation", *paths, out, *options]
            result = subprocess.run(verify, capture_output=True, check=True)
            self.assertTrue(json.loads(result.stdout)["verified"])


def swap_log(raw):
    obj = json.loads(raw)
    for row in obj["runs"]:
        row["x"], row["y"] = row["y"], row["x"]
    return canonical(obj)


class StrategyReversalTests(unittest.TestCase):
    def test_top_impacts_match_exhaustive_case_subsets(self):
        for direction, changes, distance in product((-1, 1), product(range(3), repeat=4), range(1, 8)):
            # With zero quadratic threshold the decision is strict at the margin.
            runs = tuple(OutcomeRun(i, 1, (F(i), F(0)), F(direction*change))
                         for i, change in enumerate(changes, 1))
            saving = F(-distance if direction > 0 else distance, len(runs))
            rev = Reversal(len(runs), F(0), F(0), saving, direction, (F(0), F(0)), F(0), runs)
            expected = next((n for n in range(1, len(runs)+1)
                             if any(rev.flips(F(direction*sum(c))) for c in combinations(changes, n))), None)
            self.assertEqual(replay_reversal(rev, find_edits(rev))["minimum_changes"], expected)

    def test_geometric_extrema_cover_unseen_and_noisy_pairs(self):
        zero = ("0", "0")
        cases = [(fixture("cost"), "0", zero, zero),
                 (fixture("adaptive"), "0", ("1/100", "1/100"), ("1/10", "1/10")),
                 (split_feasibility(), "1", ("1/10", "1/10"), zero)]
        for family, target_text, x_error, y_error in cases:
            approval, regions, _ = run_map(family)
            q, _, target, errors = problem(approval, regions, sha256(approval), target_text,
                                           zero, ("1", "1"), "auto", x_error, y_error, None)
            costs = F(3), F(2)
            trial = SimpleNamespace(q=q, prices=costs, features={})
            opts = dict(max_regret=target_text, x_error=x_error, y_error=y_error)
            low_pair, low = extreme_gap(trial, False, **opts)
            high_pair, high = extreme_gap(trial, True, **opts)
            axes = []
            for i, error in enumerate(map(error_pair, (x_error, y_error))):
                a, b = reading_bounds(q, i, error)
                axes.append([a+(b-a)*F(j, 8) for j in range(9)])
            pairs = list(dict.fromkeys([*product(*axes), low_pair, high_pair]))
            _, _, _, lines = replay(q, target, errors, costs, {pair: {pair: 1} for pair in pairs})
            self.assertEqual((lines[low_pair][1], lines[high_pair][1]), (low, high))
            self.assertEqual((min(m for _, m in lines.values()), max(m for _, m in lines.values())), (low, high))


if __name__ == "__main__":
    unittest.main()
