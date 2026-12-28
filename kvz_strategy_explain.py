"""Explain a verified strategy repair and find the minimum holdout reversal."""
from fractions import Fraction as F

from kvz_capabilities import canonical
from kvz_integer_verify import require
from kvz_strategy_explain_verify import cli, encode_pair, explanation_inputs, replay_reversal


def find_edits(reversal):
    edits, change = [], F(0)
    for run in reversal.ranked():
        if not run.change:
            break
        if reversal.flips(change + run.count*run.change):
            low, high = 1, run.count
            while low < high:
                mid = (low+high)//2
                if reversal.flips(change + mid*run.change):
                    high = mid
                else:
                    low = mid+1
            edits.append({"start": run.start, "count": low, "from": encode_pair(run.pair)})
            return sorted(edits, key=lambda edit: edit["start"])
        edits.append({"start": run.start, "count": run.count, "from": encode_pair(run.pair)})
        change += run.count*run.change
    return []


def explain_strategy(*args, proposal, evaluation=None, trusted_proposal_sha256=None, **options):
    trial, record, reversal = explanation_inputs(args, proposal, evaluation, trusted_proposal_sha256, options)
    if reversal is not None:
        record["reversal"] = replay_reversal(reversal, find_edits(reversal))
    raw = canonical(record)
    require(len(raw) <= trial.cap, "strategy_explanation_size_limit")
    trial.q.meter.deadline.check()
    return raw


def main(argv=None):
    cli(explain_strategy, argv)


if __name__ == "__main__":
    main()
