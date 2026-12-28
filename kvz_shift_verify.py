"""Replay an ordered workload audit and verify time-uniform cost alerts."""
import argparse
from fractions import Fraction as F
import json
from pathlib import Path

from kvz_adaptive_verify import reading_bounds
from kvz_capabilities import CapabilityDenied, canonical, sha256, _json, _read
from kvz_cost_verify import certify, replay, request
from kvz_integer_verify import OptimizationDenied, require, _exact, MAX_PLAN, MAX_PROOF
from kvz_regret_verify import derived, exact_text
from kvz_sequential_verify import Span


SCALE = 10**12
FREQUENCIES = ("second_after_x", "second_after_y", "both_need_second", "abstain")
CHANNELS = 2*len(FREQUENCIES)+3


def read_object(raw, limit):
    require(type(raw) is bytes and 0 < len(raw) <= limit, "invalid_shift_input_size")
    try:
        obj = _json(raw)
    except CapabilityDenied:
        raise OptimizationDenied("invalid_shift_json") from None
    require(isinstance(obj,dict), "invalid_shift_object")
    return obj


def read_history(raw, q, errors):
    obj = read_object(raw, MAX_PLAN)
    require(set(obj) == {"schema","runs"} and obj["schema"] == "kivrenza.measurement-log/1"
            and isinstance(obj["runs"],list) and obj["runs"], "invalid_measurement_log")
    spans = [Span(*reading_bounds(q,i,errors[i])) for i in (0,1)]
    runs = []
    for row in obj["runs"]:
        require(isinstance(row,dict) and set(row) == {"x","y","count"}
                and type(row["count"]) is int and row["count"] > 0, "invalid_shift_run")
        n = row["count"]
        # Charge the expanded length before looping over a compressed run.
        q.meter.charge(1 + n*CHANNELS)
        pair = tuple(_exact(row[k]) for k in "xy")
        require(all(s.contains(z) for s,z in zip(spans,pair)), "shift_report_outside_domain")
        if runs and runs[-1][0] == pair:
            runs[-1] = pair, runs[-1][1]+n
        else:
            runs.append((pair,n))
    return runs


def prefix(runs, n):
    result = []
    for pair,count in runs:
        if n <= 0:
            break
        result.append((pair,min(n,count)))
        n -= min(n,count)
    require(n == 0, "shift_prefix_too_long")
    return result


def signature(runs):
    return sha256(canonical([[exact_text(x),exact_text(y),n] for (x,y),n in runs]))


def metrics(row, share):
    x, y = (row["orders"][k] for k in "xy")
    cx, cy = F(x["mean_cost"]), F(y["mean_cost"])
    current = cy+share*(cx-cy)
    sx, sy = x["second_readings"], y["second_readings"]
    return dict(second_after_x=F(sx), second_after_y=F(sy), both_need_second=F(sx*sy),
                abstain=F(row["abstained"]), cost=current, save_x=current-cx, save_y=current-cy)


def channels(groups, features, costs, minimum):
    means = []
    for rows in groups.values():
        n = sum(rows.values())
        means.append({k:sum(features[p][k]*count for p,count in rows.items())/n
                      for k in next(iter(features.values()))})
    tests = {}
    for k in FREQUENCIES:
        tests[k+"_high"] = (k,1,max(row[k] for row in means),F(1))
        tests[k+"_low"] = (k,-1,min(row[k] for row in means),F(1))
    total = sum(costs)
    tests["cost_high"] = ("cost",1,max(r["cost"] for r in means),total or F(1))
    for k in ("save_x","save_y"):
        limit = max(minimum,max(r[k] for r in means))
        # Savings are the difference of two bills that share the same
        # prices. They can never fall below minus the price of that axis.
        price = costs[0 if k == "save_x" else 1]
        tests[k] = (k,1,limit,max(total,price+limit) or F(1))
    return tests


def prepare(approval, regions, workload, cost_proof, log, *, trusted_sha256, max_regret,
            mode="single", lower=("0","0"), upper=("1","1"), x_error=("0","0"),
            y_error=("0","0"), alpha="1/20", min_saving="0", cancel_event=None):
    risk, minimum = _exact(alpha), _exact(min_saving, nonnegative=True)
    require(0 < risk < 1, "invalid_shift_alpha")
    q, header, target, errors, costs, groups = request(
        approval,regions,workload,trusted_sha256,max_regret,mode,lower,upper,x_error,y_error,cancel_event)
    cap = q.meter.limits["max_proof_bytes"]
    cert = read_object(cost_proof,cap)
    require(isinstance(cert.get("result"),dict) and all(cert.get(k)==v for k,v in header.items()),
            "shift_cost_binding_mismatch")
    share = derived(cert["result"].get("x_share"))
    runs = read_history(log,q,errors)
    # Replay every distinct paired report exactly once. Integer keys for
    # unit groups cannot collide with the workload's string identifiers.
    pairs = dict.fromkeys(p for rows in groups.values() for p in rows)
    pairs.update(dict.fromkeys(pair for pair,_ in runs))
    units = {i:{pair:1} for i,pair in enumerate(pairs)}
    _,_,stats,lines = replay(q,target,errors,costs,{**groups,**units})
    features = {pair:metrics(stats[i],share) for i,pair in enumerate(pairs)}
    baseline = certify({k:stats[k] for k in groups},{k:lines[k] for k in groups},mode,share)
    require(cost_proof == canonical(dict(**header,result=baseline)), "shift_invalid_cost_proof")
    binding = dict(header, schema="kivrenza.workload-shift/1", cost_sha256=sha256(cost_proof),
                   alpha=exact_text(risk),min_saving=exact_text(minimum))
    return q, binding, runs, features, channels(groups,features,costs,minimum), F(CHANNELS)/risk


def reference(q, runs, features, tests, threshold):
    """Direct rational replay, one channel at a time, with downward rounding."""
    alarms = {}
    for name,(key,direction,limit,width) in tests.items():
        active = F(0)
        t = 0
        for pair,count in runs:
            gain = 1 + direction*(features[pair][key]-limit)/width
            require(gain >= 0, "negative_evidence_factor")
            for _ in range(count):
                t += 1
                if t % 128 == 1:
                    q.meter.deadline.check()
                # Weight of a new start = 1/t - 1/(t+1). Future starts
                # keep their initial value of one until their turn.
                value = (active + F(1,t)-F(1,t+1))*gain
                active = F((value.numerator*SCALE)//value.denominator,SCALE)
                evidence = active + F(1,t+1)
                if evidence >= threshold:
                    alarms[name] = (t,evidence)
                    break
            if name in alarms:
                break
    return alarms


def report(header, runs, features, tests, threshold, alarms):
    n = sum(count for _,count in runs)
    means = {k:exact_text(sum(features[p][k]*c for p,c in runs)/n)
             for k in next(iter(features.values()))}
    alerts = [dict(signal=k, at=t, evidence=exact_text(e)) for k,(t,e) in
              sorted(alarms.items(),key=lambda item:(item[1][0],item[0]))]
    orders = [k for k in "xy" if "save_"+k in alarms]
    action = "review_order" if orders else ("investigate" if alerts else "monitor")
    return dict(**header,history_sha256=signature(runs), observations=n,
                threshold=exact_text(threshold), limits={k:exact_text(v[2]) for k,v in tests.items()},
                means=means, alerts=alerts, action=action, review_orders=orders)


def check_previous(q, header, runs, features, tests, threshold, previous):
    if previous is None:
        return
    obj = read_object(previous,q.meter.limits["max_proof_bytes"])
    n = obj.get("observations")
    require(type(n) is int and 0 < n < sum(c for _,c in runs), "shift_not_an_extension")
    start = prefix(runs,n)
    require(signature(start) == obj.get("history_sha256"), "shift_history_changed")
    q.meter.charge(n*CHANNELS)
    alarms = reference(q,start,features,tests,threshold)
    require(canonical(report(header,start,features,tests,threshold,alarms)) == previous,
            "shift_invalid_previous")


def verify_shift(raw, approval, regions, workload, cost_proof, log, *, previous=None, **options):
    args = prepare(approval,regions,workload,cost_proof,log,**options)
    q, header, runs, features, tests, threshold = args
    require(type(raw) is bytes and 0 < len(raw) <= q.meter.limits["max_proof_bytes"],
            "shift_proof_limit")
    check_previous(*args,previous)
    alarms = reference(q,runs,features,tests,threshold)
    result = report(header,runs,features,tests,threshold,alarms)
    require(raw == canonical(result), "shift_proof_mismatch")
    q.meter.deadline.check()
    return dict(verified=True,certificate_sha256=sha256(raw),prefix_checked=previous is not None,**result)


def parser(description, checking):
    p = argparse.ArgumentParser(description=description)
    for field in ("approval","regions","workload","cost_proof","log"):
        p.add_argument(field,type=Path)
    if checking:
        p.add_argument("certificate",type=Path)
    else:
        p.add_argument("--out",required=True,type=Path)
    p.add_argument("--previous",type=Path)
    p.add_argument("--trust-sha256",required=True)
    p.add_argument("--max-regret",required=True)
    p.add_argument("--mode",choices=("single","mixed"),default="single")
    p.add_argument("--alpha",default="1/20")
    p.add_argument("--min-saving",default="0")
    p.add_argument("--lower",nargs=2,default=("0","0"),metavar=("X","Y"))
    p.add_argument("--upper",nargs=2,default=("1","1"),metavar=("X","Y"))
    for name in "xy":
        p.add_argument("--"+name+"-error",nargs=2,default=("0","0"),metavar=("UNDER","OVER"))
    return p


def inputs(args):
    return dict(approval=_read(args.approval,MAX_PLAN),regions=_read(args.regions,MAX_PROOF),
                workload=_read(args.workload,MAX_PLAN),cost_proof=_read(args.cost_proof,MAX_PROOF),
                log=_read(args.log,MAX_PLAN),previous=_read(args.previous,MAX_PROOF) if args.previous else None,
                trusted_sha256=args.trust_sha256,max_regret=args.max_regret,mode=args.mode,
                alpha=args.alpha,min_saving=args.min_saving,lower=args.lower,upper=args.upper,
                x_error=args.x_error,y_error=args.y_error)


def main():
    p = parser(__doc__,True)
    args = p.parse_args()
    try:
        print(json.dumps(verify_shift(_read(args.certificate,MAX_PROOF),**inputs(args)),indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
