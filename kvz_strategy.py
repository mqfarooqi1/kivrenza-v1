"""Find the best protected measurement mix and evaluate it on a fixed holdout."""
from fractions import Fraction as F

from kvz_capabilities import canonical
from kvz_integer_verify import require
from kvz_strategy_verify import (assessment, check_candidate, cli, pin, proposal_record, setup)


def best_share(t):
    """Intersect all permitted intervals and minimise the training cost."""
    low,high = F(0),F(1)
    for name,(_,slope) in t.profiles.items():
        if slope > 0:
            high = min(high,t.old+t.limits[name]/slope)
        elif slope < 0:
            low = max(low,t.old+t.limits[name]/slope)
    candidate = {-1:low,0:t.old,1:high}[t.direction]
    if t.mode == "single" and candidate not in (0,1):
        return t.old
    return candidate


def solve_strategy(*args,proposal=None,trusted_proposal_sha256=None,**opts):
    require((proposal is None) == (trusted_proposal_sha256 is None),"strategy_pin_required")
    t = setup(*args,evaluating=proposal is not None,**opts)
    if proposal is None:
        p = best_share(t)
        raw = canonical(proposal_record(t,p))
        check_candidate(t,raw)
    else:
        p = pin(t,proposal,trusted_proposal_sha256)
        total = gain = F(0)
        for pair,n in t.suffix:
            row = t.features[pair]
            total += n*row["cost"]
            gain += n*(t.old-p)*(row["save_y"]-row["save_x"])
        raw = canonical(assessment(t,proposal,p,total/t.horizon,(total-gain)/t.horizon))
    require(len(raw) <= t.cap,"strategy_size_limit")
    t.q.meter.deadline.check()
    return raw


def main():
    cli(solve_strategy)


if __name__ == "__main__":
    main()
