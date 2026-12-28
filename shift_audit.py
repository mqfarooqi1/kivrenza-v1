"""Finite null-path enumeration and reproducible change scenarios."""
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
from types import SimpleNamespace

from kvz_capabilities import canonical, sha256
from kvz_cost import solve_cost
from kvz_shift import scan, solve_shift
from kvz_shift_verify import verify_shift
from test_regions import run_map


def binary_paths(n=12):
    """Check crossing values against a direct mixture of unrounded start accounts."""
    q = SimpleNamespace(meter=SimpleNamespace(deadline=SimpleNamespace(check=lambda: None)))
    channels = {"high":("hit",1,F(1,4),F(1))}
    features = {i:{"hit":F(i)} for i in (0,1)}
    threshold = F(220)
    probability, crossed = F(0), 0
    for path in product((0,1),repeat=n):
        hits = scan(q,[(v,1) for v in path],features,channels,threshold)
        if hits:
            crossed += 1
            probability += F(1,4)**sum(path)*F(3,4)**(n-sum(path))
            t, reported = hits["high"]
            direct = F(1,t+1)
            growth = F(1)
            for k in range(t,0,-1):
                growth *= 1+path[k-1]-F(1,4)
                direct += growth/F(k*(k+1))
            if not threshold <= reported <= direct:
                raise AssertionError((path,reported,direct))
    if not 0 < probability <= 1/threshold:
        raise AssertionError(probability)
    return dict(paths=2**n,observations=n,first_crossings=crossed,
                null_probability=str(probability),single_channel_limit=str(1/threshold))


def history(rows):
    return canonical(dict(schema="kivrenza.measurement-log/1",
                          runs=[dict(x=x,y=y,count=count) for x,y,count in rows]))


def baseline():
    f = json.loads(Path(__file__).with_name("cost.example.json").read_bytes())
    a,p,_ = run_map(f)
    w = Path(__file__).with_name("workload.example.json").read_bytes()
    opts = dict(trusted_sha256=sha256(a),max_regret="0",mode="mixed")
    proof = solve_cost(a,p,w,**opts)
    return (a,p,w,proof), opts


def scenarios():
    inputs, opts = baseline()
    prefix = [("1/4","1",5),("1","1/4",5)]*3
    examples = [
        ("balanced",prefix*8,"monitor"),
        ("brief_change",prefix+[("1","1",4)],"monitor"),
        ("both_costlier",prefix+[("1","1",40)],"investigate"),
        ("favor_y",prefix+[("1","1/4",240)],"review_order"),
        ("favor_x",prefix+[("1/4","1",240)],"review_order"),
        ("late_y",prefix*8+[("1","1/4",300)],"review_order"),
        ("both_cheaper",prefix+[("0","0",100)],"investigate"),
    ]
    results = []
    for name,rows,expected in examples:
        log = history(rows)
        proof = solve_shift(*inputs,log,**opts)
        r = verify_shift(proof,*inputs,log,**opts)
        if r["action"] != expected:
            raise AssertionError((name,r["action"],r["alerts"]))
        results.append(dict(case=name,action=r["action"],observations=r["observations"],
                            first_hits={e["signal"]:e["at"] for e in r["alerts"]}))
    return results


def audit():
    return dict(null_check=binary_paths(),scenarios=scenarios())


if __name__ == "__main__":
    print(json.dumps(audit(),indent=2,sort_keys=True))
