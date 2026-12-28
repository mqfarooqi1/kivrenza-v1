"""Finite comparisons for the protected optimiser and the holdout decision."""
from fractions import Fraction as F
import json
from math import comb
from pathlib import Path
from types import SimpleNamespace

from kvz_capabilities import canonical, sha256
from kvz_shift import solve_shift
from kvz_strategy import best_share, solve_strategy
from kvz_strategy_verify import (Trial, assessment, check_candidate, proposal_record,
                                 setup, verify_strategy)
from shift_audit import baseline


def example():
    root = Path(__file__).parent
    log,guard,full = [(root/(key+".example.json")).read_bytes()
                      for key in ("shift","guard","holdout")]
    base,opts = baseline()
    shift = solve_shift(*base,log,**opts)
    return (*base,log,shift,guard),opts,full


def compare_orders():
    # Integer slopes in [-3,3] and caps in tenths make every endpoint
    # a multiple of 1/60 on this grid. Test all feasible shares directly.
    grid = [F(i,60) for i in range(61)]
    q = SimpleNamespace(meter=SimpleNamespace(limits={"max_proof_bytes":100000}))
    checked = 0
    for s1 in range(-3,4):
        for s2 in range(-3,4):
            profiles = {"a":(F(3),F(s1)),"b":(F(3),F(s2))}
            for old in (F(0),F(2,5),F(1)):
                for mode in (("single","mixed") if old in (0,1) else ("mixed",)):
                    for cap in (0,1,3,10):
                        limits = {"a":F(cap,10),"b":F(1,10)}
                        shares = grid if mode == "mixed" else [F(0),F(1)]
                        feasible = [p for p in shares if (p-old)*s1 <= limits["a"]
                                    and (p-old)*s2 <= limits["b"]]
                        for slope in (-1,0,1):
                            t = Trial(q,{},old,F(slope),profiles,limits,["x","y"],mode,
                                      100,F(0),F(1,20),(),[],{})
                            expected = min(feasible,key=lambda x:(x*slope,abs(x-old)))
                            p = best_share(t)
                            if p != expected:
                                raise AssertionError((t,p,expected))
                            check_candidate(t,canonical(proposal_record(t,p)))
                            checked += 1
    return checked


def audit():
    args,opts,full = example()
    raw = solve_strategy(*args,**opts)
    proposal = verify_strategy(raw,*args,**opts)
    trial = (*args[:4],full,*args[5:])
    pin = dict(opts,proposal=raw,trusted_proposal_sha256=sha256(raw))
    final = verify_strategy(solve_strategy(*trial,**pin),*trial,**pin)
    t = setup(*trial,evaluating=True,**opts)
    # For these two possible outcomes savings are +3/5 and -2/5.
    # At success probability 1/2 the mean equals the required 1/10.
    approved = []
    for hits in range(101):
        gain = F(hits,100)-F(2,5)
        result = assessment(t,raw,F(2,5),F(19,5),F(19,5)-gain)
        if result["action"] == "request_approval":
            approved.append(hits)
    risk = F(sum(comb(100,k) for k in approved),2**100)
    if approved != list(range(66,101)) or not 0 < risk <= t.risk:
        raise AssertionError((approved,risk))
    return dict(strategy_cases=compare_orders(),holdout_counts=101,
                favourable_cases_required=min(approved),boundary_null_probability=str(risk),
                x_share=proposal["x_share"],holdout_saving=final["saving"],action=final["action"])


if __name__ == "__main__":
    print(json.dumps(audit(),indent=2,sort_keys=True))
