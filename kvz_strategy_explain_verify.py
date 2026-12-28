"""Replay which cost caps limit a strategy and what would reverse its holdout result."""
import argparse
from dataclasses import dataclass
from fractions import Fraction as F
import json
from pathlib import Path

from kvz_capabilities import CapabilityDenied, _read, canonical, sha256
from kvz_integer_verify import MAX_PROOF, OptimizationDenied, require
from kvz_shift_verify import read_object
from kvz_strategy_outcomes import extreme_gap
from kvz_strategy_verify import (check_candidate, check_evaluation, fmt, pin, setup,
                                 strategy_files, strategy_inputs, strategy_options, trial_reason)


def constraints(trial, share):
    direction = trial.direction
    endpoint = F(direction > 0) if direction else trial.old
    limited = {}
    for name, (_, slope) in sorted(trial.profiles.items()):
        cap = trial.limits[name]
        increase = (share-trial.old)*slope
        endpoint_increase = (endpoint-trial.old)*slope
        if direction*slope <= 0:
            continue
        if trial.mode == "single" and endpoint_increase <= cap:
            continue
        if trial.mode == "mixed" and increase != cap:
            continue
        limited[name] = dict(cap=fmt(cap), increase=fmt(increase),
                             preferred_endpoint_increase=fmt(endpoint_increase))
    if not direction:
        reason = "no_directional_signal"
    elif share == endpoint:
        reason = "share_endpoint"
    elif trial.mode == "single":
        reason = "switch_blocked_by_caps"
    else:
        reason = "share_limited_by_caps"
    return dict(preferred_order={-1: "y", 0: None, 1: "x"}[direction],
                preferred_x_share=fmt(endpoint), x_share=fmt(share),
                reason=reason, constraining_workloads=limited)


@dataclass(frozen=True)
class OutcomeRun:
    start: int
    count: int
    pair: tuple
    change: F


@dataclass(frozen=True)
class Reversal:
    horizon: int
    margin: F
    threshold: F
    saving: F
    direction: int
    replacement: tuple
    replacement_saving: F
    runs: tuple

    def reason(self, total_change):
        return trial_reason(self.horizon, self.margin,
                            self.saving+total_change/self.horizon, self.threshold)

    def flips(self, total_change):
        return (self.reason(total_change) == "passed") == (self.direction > 0)

    def ranked(self):
        return sorted(self.runs, key=lambda run: (-self.direction*run.change, run.start))


def explanation_inputs(args, proposal, evaluation, trusted_proposal_sha256, options):
    evaluating = evaluation is not None
    require(not evaluating or trusted_proposal_sha256 is not None, "strategy_pin_required")
    trial = setup(*args, evaluating=evaluating, **options)
    if evaluating:
        share = pin(trial, proposal, trusted_proposal_sha256)
        result = check_evaluation(trial, evaluation, proposal, share)
    else:
        require(trusted_proposal_sha256 is None or
                (type(proposal) is bytes and sha256(proposal) == trusted_proposal_sha256),
                "strategy_pin_mismatch")
        share = check_candidate(trial, proposal)
    record = dict(schema="kivrenza.strategy-explanation/1", proposal_sha256=sha256(proposal),
                  evaluation_sha256=sha256(evaluation) if evaluating else None,
                  proposal_action="keep_current" if share == trial.old else "collect_holdout",
                  repair=constraints(trial, share), reversal=None)
    if not evaluating:
        return trial, record, None

    direction = -1 if result["action"] == "request_approval" else 1
    coefficient = trial.old-share
    replacement, gap = extreme_gap(trial, coefficient*direction > 0, **options)
    replacement_saving = coefficient*gap
    runs, start = [], 1
    for pair, count in trial.suffix:
        trial.q.meter.charge()
        row = trial.features[pair]
        change = replacement_saving-coefficient*(row["save_y"]-row["save_x"])
        require(change*direction >= 0, "strategy_outcome_bound")
        runs.append(OutcomeRun(start, count, pair, change))
        start += count
    reversal = Reversal(trial.horizon, trial.margin, result["risk_exponent"]*F(result["range_width"])**2,
                        F(result["saving"]), direction, replacement, replacement_saving, tuple(runs))
    return trial, record, reversal


def encode_pair(pair):
    return [fmt(z) for z in pair]


def best_change(reversal, budget):
    """Bound any set of at most budget edits by the highest-impact original cases."""
    change = F(0)
    for run in reversal.ranked():
        count = min(run.count, budget)
        change += run.change*count
        budget -= count
        if not budget:
            break
    return change


def replay_reversal(reversal, edits):
    require(isinstance(edits, list) and len(edits) <= len(reversal.runs), "invalid_strategy_edits")
    runs = {run.start: run for run in reversal.runs}
    cases, change, last = 0, F(0), 0
    for edit in edits:
        require(isinstance(edit, dict) and edit.keys() == {"start", "count", "from"},
                "invalid_strategy_edit")
        start, count = edit["start"], edit["count"]
        require(type(start) is int and start > last and start in runs and type(count) is int,
                "invalid_strategy_edit_index")
        run = runs[start]
        require(0 < count <= run.count and edit["from"] == encode_pair(run.pair) and run.change,
                "invalid_strategy_edit_outcome")
        cases += count
        change += count*run.change
        last = start

    budget = cases-1 if edits else reversal.horizon
    bound = best_change(reversal, budget)
    require(not reversal.flips(bound), "strategy_reversal_not_minimal" if edits else "strategy_reversal_exists")
    require(not edits or reversal.flips(change), "strategy_edits_do_not_reverse")
    action = "keep_current" if reversal.direction > 0 else "request_approval"
    return dict(status="minimal" if edits else "unreachable", original_action=action,
                original_reason=reversal.reason(F(0)), original_saving=fmt(reversal.saving),
                minimum_changes=cases if edits else None, edits=edits,
                replacement=dict(pair=encode_pair(reversal.replacement),
                                 saving=fmt(reversal.replacement_saving)),
                bound=dict(case_budget=budget, saving=fmt(reversal.saving+bound/reversal.horizon),
                           kind="maximum" if reversal.direction > 0 else "minimum"),
                counterfactual=dict(action="request_approval" if reversal.direction > 0 else "keep_current",
                                    reason=reversal.reason(change),
                                    saving=fmt(reversal.saving+change/reversal.horizon)) if edits else None)


def verify_explanation(raw, *args, proposal, evaluation=None, trusted_proposal_sha256=None, **options):
    trial, expected, reversal = explanation_inputs(args, proposal, evaluation, trusted_proposal_sha256, options)
    obj = read_object(raw, trial.cap)
    if reversal is not None:
        claim = obj.get("reversal")
        require(isinstance(claim, dict), "missing_strategy_reversal")
        expected["reversal"] = replay_reversal(reversal, claim.get("edits"))
    require(canonical(expected) == raw, "strategy_explanation_mismatch")
    trial.q.meter.deadline.check()
    return dict(verified=True, certificate_sha256=sha256(raw), **expected)


def cli(solver=None, argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    strategy_files(parser)
    if solver:
        parser.add_argument("--out", required=True, type=Path)
    else:
        parser.add_argument("certificate", type=Path)
    strategy_options(parser, require_proposal=True)
    parser.add_argument("--evaluation", type=Path)
    args = parser.parse_args(argv)
    try:
        files, options = strategy_inputs(args)
        options["evaluation"] = _read(args.evaluation, MAX_PROOF) if args.evaluation else None
        if solver:
            raw = solver(*files, **options)
            with args.out.open("xb") as file:
                file.write(raw)
            result = dict(certificate_sha256=sha256(raw), **json.loads(raw))
        else:
            result = verify_explanation(_read(args.certificate, MAX_PROOF), *files, **options)
        print(json.dumps(result, indent=2))
    except (CapabilityDenied, OptimizationDenied, ValueError, OSError) as exc:
        parser.error(str(exc))


def main(argv=None):
    cli(argv=argv)


if __name__ == "__main__":
    main()
