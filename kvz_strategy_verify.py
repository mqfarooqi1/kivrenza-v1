"""Check a proposed measurement strategy or its fixed-size paired evaluation."""
import argparse
from dataclasses import dataclass
from fractions import Fraction as F
import json
from pathlib import Path

from kvz_capabilities import CapabilityDenied, canonical, sha256, _read
from kvz_integer_verify import OptimizationDenied, require, _exact, MAX_PLAN, MAX_PROOF
from kvz_regret_verify import exact_text as fmt, derived
from kvz_shift_verify import (CHANNELS, check_previous, prepare, read_object, reference,
                              report, signature)


@dataclass
class Trial:
    q: object
    header: dict
    old: F
    slope: F
    profiles: dict
    limits: dict
    orders: list
    mode: str
    horizon: int
    margin: F
    risk: F
    prices: tuple
    suffix: list
    features: dict

    @property
    def cap(self):
        return self.q.meter.limits["max_proof_bytes"]

    @property
    def direction(self):
        if self.slope > 0 and "y" in self.orders:
            return -1
        if self.slope < 0 and "x" in self.orders:
            return 1
        return 0


def after(runs, skip):
    """Keep only the holdout, including the tail of a split run."""
    for pair,n in runs:
        start = min(skip,n)
        skip -= start
        if start < n:
            yield pair,n-start


def setup(approval, regions, workload, cost_proof, log, shift_proof, guard, *,
          evaluating=False, **options):
    args = prepare(approval,regions,workload,cost_proof,log,**options)
    q,header,runs,features,tests,threshold = args
    shift = read_object(shift_proof,q.meter.limits["max_proof_bytes"])
    if evaluating:
        check_previous(*args,shift_proof)
    else:
        hits = reference(q,runs,features,tests,threshold)
        require(shift_proof == canonical(report(header,runs,features,tests,threshold,hits)),
                "invalid_training_report")
    result = json.loads(cost_proof)["result"]
    profiles = {}
    for name,row in result["profiles"].items():
        x,y = [F(row["orders"][k]["mean_cost"]) for k in "xy"]
        profiles[name] = (y,x-y)
    policy = read_object(guard,MAX_PLAN)
    require(set(policy) == {"schema","caps","horizon","margin","risk"}
            and policy["schema"] == "kivrenza.strategy-guard/1", "invalid_strategy_guard")
    caps = policy["caps"]
    require(isinstance(caps,dict) and caps.keys() == profiles.keys(),"strategy_profile_mismatch")
    limits = {name:_exact(v,nonnegative=True) for name,v in caps.items()}
    risk = _exact(policy["risk"])
    margin = _exact(policy["margin"],nonnegative=True)
    horizon = policy["horizon"]
    require(0 < risk < 1 and type(horizon) is int and horizon > 0, "invalid_strategy_trial")
    n = shift["observations"]
    require((n*2+horizon)*CHANNELS <= q.meter.limits["max_nodes"], "strategy_horizon_limit")
    suffix = list(after(runs,n))
    if evaluating:
        require(sum(v for _,v in suffix) == horizon,"wrong_holdout_length")
    prices = json.loads(workload)["costs"]
    values = shift["means"]
    slope = F(values["save_y"])-F(values["save_x"])
    binding = dict(shift_sha256=sha256(shift_proof),guard_sha256=sha256(guard),
                   training_count=n,horizon=horizon,margin=fmt(margin),risk=fmt(risk))
    return Trial(q,binding,F(result["x_share"]),slope,profiles,limits,
                 shift["review_orders"],header["mode"],horizon,margin,risk,
                 tuple(_exact(prices[k]) for k in "xy"),suffix,features)


def proposal_record(t,p):
    rows = {}
    for name,(base,slope) in t.profiles.items():
        delta = slope*(p-t.old)
        rows[name] = dict(before=fmt(base+slope*t.old),after=fmt(base+slope*p),
                          increase=fmt(delta),cap=fmt(t.limits[name]))
    return dict(schema="kivrenza.strategy-proposal/1",**t.header,
                action="keep_current" if p == t.old else "collect_holdout",
                old_x_share=fmt(t.old),x_share=fmt(p),profiles=rows,
                training_saving=fmt((t.old-p)*t.slope))


def check_candidate(t,raw):
    """Prove optimality from a binding constraint or an infeasible discrete flip."""
    obj = read_object(raw,t.cap)
    p = derived(obj.get("x_share"))
    require(0 <= p <= 1 and (t.mode == "mixed" or p in (0,1)), "strategy_share_invalid")
    d = t.direction
    require((p == t.old) if not d else (p-t.old)*d >= 0, "strategy_direction_invalid")
    blocked = not d or p == F(d > 0)
    for name,(_,slope) in t.profiles.items():
        increase = (p-t.old)*slope
        cap = t.limits[name]
        require(increase <= cap, "strategy_profile_cap")
        if d*slope > 0:
            if t.mode == "single":
                blocked |= (F(d > 0)-t.old)*slope > cap
            else:
                blocked |= increase == cap
    require(blocked,"strategy_not_optimal")
    require(canonical(proposal_record(t,p)) == raw,"strategy_proposal_mismatch")
    return p


def pin(t,proposal,digest):
    require(type(proposal) is bytes and 0 < len(proposal) <= t.cap
            and sha256(proposal) == digest,"strategy_pin_mismatch")
    p = check_candidate(t,proposal)
    require(p != t.old,"no_strategy_change")
    return p


def assessment(t,proposal,p,old,new):
    saving = old-new
    width = abs(t.old-p)*sum(t.prices)
    require(width > 0,"zero_trial_range")
    # k is the least integer with 2**(-k) <= risk. Since exp(-k)
    # <= 2**(-k), the squared Hoeffding test needs no floating point.
    k = 1
    while t.risk*(1 << k) < 1:
        k += 1
    reason = trial_reason(t.horizon, t.margin, saving, k*width**2)
    return dict(schema="kivrenza.strategy-evaluation/1",**t.header,
                proposal_sha256=sha256(proposal),holdout_sha256=signature(t.suffix),
                old_x_share=fmt(t.old),x_share=fmt(p),before=fmt(old),after=fmt(new),
                saving=fmt(saving),range_width=fmt(width),risk_exponent=k,
                action="request_approval" if reason == "passed" else "keep_current",
                reason=reason)


def trial_reason(horizon, margin, saving, evidence_threshold):
    if saving <= margin:
        return "margin_not_met"
    if 2*horizon*(saving-margin)**2 < evidence_threshold:
        return "insufficient_evidence"
    return "passed"


def check_evaluation(t, raw, proposal, p):
    require(type(raw) is bytes and 0 < len(raw) <= t.cap, "strategy_size_limit")
    # Reconstruct each pure order bill and combine the two totals.
    x = y = F(0)
    for pair,n in t.suffix:
        row = t.features[pair]
        x += n*(row["cost"]-row["save_x"])
        y += n*(row["cost"]-row["save_y"])

    def bill(share):
        return (share*x+(1-share)*y)/t.horizon

    expected = assessment(t,proposal,p,bill(t.old),bill(p))
    require(canonical(expected) == raw,"strategy_evaluation_mismatch")
    return expected


def verify_strategy(raw,*args,proposal=None,trusted_proposal_sha256=None,**opts):
    require((proposal is None) == (trusted_proposal_sha256 is None),"strategy_pin_required")
    t = setup(*args,evaluating=proposal is not None,**opts)
    if proposal is None:
        check_candidate(t,raw)
    else:
        p = pin(t,proposal,trusted_proposal_sha256)
        check_evaluation(t, raw, proposal, p)
    t.q.meter.deadline.check()
    return dict(verified=True,certificate_sha256=sha256(raw),**json.loads(raw))


def strategy_files(p):
    for name in ("approval","regions","workload","cost_proof","log","shift_proof","guard"):
        p.add_argument(name,type=Path)


def strategy_options(p, *, require_proposal=False):
    p.add_argument("--proposal",type=Path,required=require_proposal)
    p.add_argument("--trust-proposal-sha256")
    p.add_argument("--trust-sha256",required=True)
    p.add_argument("--max-regret",required=True)
    p.add_argument("--mode",choices=("single","mixed"),default="single")
    p.add_argument("--alpha",default="1/20")
    p.add_argument("--min-saving",default="0")
    for name in ("lower","upper","x-error","y-error"):
        p.add_argument("--"+name,nargs=2,default=("1","1") if name=="upper" else ("0","0"))


def strategy_inputs(a):
    args = [_read(getattr(a,key),MAX_PROOF if key in ("regions","cost_proof","shift_proof")
                  else MAX_PLAN) for key in ("approval","regions","workload","cost_proof",
                                            "log","shift_proof","guard")]
    opts = dict(trusted_sha256=a.trust_sha256,max_regret=a.max_regret,mode=a.mode,
                lower=a.lower,upper=a.upper,x_error=a.x_error,y_error=a.y_error,
                alpha=a.alpha,min_saving=a.min_saving,
                proposal=_read(a.proposal,MAX_PROOF) if a.proposal else None,
                trusted_proposal_sha256=a.trust_proposal_sha256)
    return args, opts


def cli(solver=None):
    p = argparse.ArgumentParser(description=__doc__)
    strategy_files(p)
    if solver:
        p.add_argument("--out",required=True,type=Path)
    else:
        p.add_argument("certificate",type=Path)
    strategy_options(p)
    a = p.parse_args()
    try:
        args, opts = strategy_inputs(a)
        if solver:
            raw = solver(*args,**opts)
            with a.out.open("xb") as f:
                f.write(raw)
            result = dict(certificate_sha256=sha256(raw),**json.loads(raw))
        else:
            result = verify_strategy(_read(a.certificate,MAX_PROOF),*args,**opts)
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:
        p.error(str(exc))


def main():
    cli()


if __name__ == "__main__":
    main()
