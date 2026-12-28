"""Exploratory comparisons of separate partitions with exact sensitivity checks."""
from fractions import Fraction as F
from kvz_within import audit
from kvz_budget import charge


def deletion_range(freq, a, b, minimum):
    """Extremes suffice because deleting x changes one mean linearly in x."""
    charge("distribution_entries", sum(map(len, freq.values())))
    counts = {k: sum(freq[k].values()) for k in (a, b)}
    if min(counts.values()) <= minimum:
        return {"status": "coverage fragile"}
    totals = {k: sum(x*n for x, n in freq[k].items()) for k in (a, b)}
    means = {k: F(totals[k], counts[k]) for k in (a, b)}
    delta = means[a] - means[b]
    changes = []
    for k, sign in ((a, 1), (b, -1)):
        for x in (min(freq[k]), max(freq[k])):
            changes.append((delta + sign*(means[k]-x)/(counts[k]-1), k, x))
    lo, hi = min(changes), max(changes)
    def witness(row):
        return dict(difference=str(row[0]), group=row[1], removed=str(row[2]))
    return dict(status="checked", low=witness(lo), high=witness(hi),
                stable=lo[0]*delta > 0 and hi[0]*delta > 0)


def explore(report, partitions, minimum, evaluate, fingerprint, frequencies):
    a, b = report["target"], report["reference"]
    means = report["answers"]["mean"]["values"]
    gap = F(means[a])-F(means[b])
    candidates = {}
    ranked = []
    for name in sorted(partitions):
        groups = partitions[name]
        result = audit(report, groups, (name,), minimum, evaluate, fingerprint)
        candidates[name] = result
        if result["compared"] != result["total"]:
            result.update(status="incomplete coverage", rank=None)
            continue
        if result["total"] < 2:
            result.update(status="constant column", rank=None)
            continue
        change = result["mean_change"]
        score = abs(F(change["mix"]))
        ranked.append((score, name))
        result["status"] = "compared"
        for cell in result["cells"].values():
            key = (cell["labels"][name],)
            cell["delete_one"] = deletion_range(groups[key], a, b, minimum)
        if result["summary"]["mean"]["full_reversal"]:
            result["finding"] = "Every subgroup moves in the opposite direction."
        elif F(change["within"])*gap < 0:
            result["finding"] = "The weighted within-group change reverses the overall direction."
        elif not score:
            result["finding"] = "The change in group proportions contributes zero net change."
        else:
            result["finding"] = "The mix component " + (
                "reinforces" if F(change["mix"])*gap > 0 else "offsets" if gap else "balances"
            ) + (" the overall change." if gap else " the within-group change.")
    last = None
    order = {}
    for index, (score, name) in enumerate(sorted(ranked, key=lambda x: (-x[0], x[1])), 1):
        if score != last:
            rank = index
        last = score
        candidates[name]["rank"] = rank
        order[name] = candidates[name]
    order.update(candidates)
    return dict(difference=str(gap), delete_one=deletion_range(frequencies, a, b, 1),
                candidates=order, ranked=len(ranked), min_each=minimum,
                evidence_sha256=fingerprint(["explore-v1", *[(k,v["evidence_sha256"])
                                                            for k,v in candidates.items()]]),
                caution="Each split uses the same observations. Do not add contributions across splits or infer causes.")


def display(result):
    print("Mean difference (target minus reference):", result["difference"])
    check = result["delete_one"]
    if check["status"] == "checked":
        print(f"After one deletion: {check['low']['difference']} to {check['high']['difference']}")
    else:
        print("One deletion could empty a group.")
    for name, item in result["candidates"].items():
        if item["rank"] is None:
            print(f"  {name}: {item['status']} ({item['compared']}/{item['total']} strata)")
            continue
        d = item["mean_change"]
        print(f"  {item['rank']}. {name}: within {d['within']}, mix {d['mix']}. {item['finding']}")
        for cell in item["cells"].values():
            check = cell["delete_one"]
            if not check.get("stable"):
                note = "direction fragile" if check["status"]=="checked" else check["status"]
                print(f"     {cell['labels'][name]}: {note}")
    print(result["caution"])
