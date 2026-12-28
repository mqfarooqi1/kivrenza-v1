"""Independent intersection enumeration and report-by-report checks against 0.85."""
from fractions import Fraction as F
from itertools import combinations
import json
from pathlib import Path
from random import Random

from kvz_capabilities import canonical, sha256
from kvz_cost import solve_cost
from kvz_cost_verify import verify_cost
from kvz_sequential import solve_sequential
from kvz_sequential_verify import verify_sequential
from regret_audit import cases
from test_regions import run_map


def enumerate_costs(profiles):
    """Try both endpoints and every pairwise intersection, including dominated lines."""
    shares = {F(0),F(1)}
    for (a,b),(c,d) in combinations(profiles,2):
        delta = a-b-c+d
        if delta:
            p = (d-b)/delta
            if 0 < p < 1:
                shares.add(p)
    return min((max(p*x+(1-p)*y for x,y in profiles),p) for p in shares)


def analytic():
    rng = Random(86)
    spec = json.loads(Path(__file__).with_name("cost.example.json").read_bytes())
    a,m,_ = run_map(spec)
    opts = dict(trusted_sha256=sha256(a),max_regret="0",mode="mixed")
    results = []
    for i in range(36):
        cx, cy = F(rng.randint(1,9),2), F(rng.randint(1,9),3)
        groups, means = {}, []
        for j in range(2+i%6):
            rows = []
            for x,y in (("0","1"),("1","1/2"),("1/4","1/3"),("1","1")):
                rows.append(dict(x=x,y=y,count=rng.randint(1,25)))
            groups["group"+str(j)] = rows
            n = sum(r["count"] for r in rows)
            # In this family, a first reading <= 1/2 always permits A.
            # Larger reports require the other coordinate.
            mx = cx + cy*sum(r["count"] for r in rows if F(r["x"]) > F(1,2))/n
            my = cy + cx*sum(r["count"] for r in rows if F(r["y"]) > F(1,2))/n
            means.append((mx,my))
        data = canonical(dict(schema="kivrenza.measurement-workload/1",
                              costs=dict(x=str(cx),y=str(cy)),profiles=groups))
        proof = solve_cost(a,m,data,**opts)
        r = verify_cost(proof,a,m,data,**opts)["result"]
        cost,p = enumerate_costs(means)
        if (r["worst_mean_cost"],r["x_share"]) != (str(cost),str(p)):
            raise AssertionError((i,r,cost,p))
        results.append(dict(case=i,profiles=len(groups),x_share=str(p),cost=str(cost)))
    return results


def replay_cases():
    counts = dict(decide=0,abstain=0)
    for i,(spec,lower,upper) in enumerate(cases()):
        a,m,_ = run_map(spec)
        price = {"x":F(3,2), "y":F(5,3)}
        rows = [dict(x=lower[0],y=upper[1],count=3),dict(x=upper[0],y=lower[1],count=2)]
        data = canonical(dict(schema="kivrenza.measurement-workload/1",
                              costs={k:str(v) for k,v in price.items()},profiles={"test":rows}))
        args = dict(trusted_sha256=sha256(a),lower=lower,upper=upper,max_regret=str(F(i%3,2)),
                    x_error=("1/20","0"),y_error=("0","1/10"))
        cert = solve_cost(a,m,data,**args)
        summary = verify_cost(cert,a,m,data,**args)["result"]["profiles"]["test"]
        for axis in "xy":
            raw = solve_sequential(a,m,first=axis,**args)
            total, decisions = F(0), 0
            for row in rows:
                known = {}
                for _ in range(3):
                    step = verify_sequential(raw,a,m,first=axis,**args,**known)["step"]
                    if step["action"] != "observe":
                        break
                    k = step["axis"]
                    known[k] = row[k]
                    total += price[k]*row["count"]
                counts[step["action"]] += 1
                if step["action"] == "decide":
                    decisions += row["count"]
            if (str(total/5),decisions) != (summary["orders"][axis]["mean_cost"],summary["decided"]):
                raise AssertionError((i,axis,total,decisions,summary))
    return counts


def audit():
    return dict(enumeration=analytic(),replayed=replay_cases())


if __name__ == "__main__":
    print(json.dumps(audit(),indent=2,sort_keys=True))
