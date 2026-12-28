"""Exact subgroup audits. Each cell uses the ordinary Kivrenza question evaluator."""
from fractions import Fraction as F
from kvz_budget import charge


def audit(report, partitions, dimensions, minimum, evaluate, fingerprint):
    a, b = report["target"], report["reference"]
    cells, signatures = {}, []
    covered = {a: 0, b: 0}
    charge("subgroups", len(partitions))
    for i, labels in enumerate(sorted(partitions)):
        freq = partitions[labels]
        charge("distribution_entries", sum(map(len, freq.values())))
        counts = {k: sum(freq[k].values()) for k in (a, b)}
        hashes = {k: fingerprint(sorted(freq[k].items())) for k in (a, b)}
        signatures.append((labels, hashes[a], hashes[b]))
        cell = dict(labels=dict(zip(dimensions, labels)), counts=counts,
                    group_sha256=hashes, status="insufficient rows")
        if min(counts.values()) >= minimum:
            cell.update(status="compared", answers=evaluate(freq, counts, hashes))
            for k in covered:
                covered[k] += counts[k]
        elif not min(counts.values()):
            cell["status"] = "missing group"
        cells[str(i)] = cell

    included = [c for c in cells.values() if "answers" in c]
    complete = len(included) == len(cells)
    summary = {}
    for stat, overall in report["answers"].items():
        def direction(answer):
            values = answer["values"]
            diff = F(values[a]) - F(values[b])
            return (diff > 0) - (diff < 0)

        sign = direction(overall)
        directions = [direction(c["answers"][stat]) for c in included]
        opposite = sum(x * sign < 0 for x in directions)
        summary[stat] = dict(opposite=opposite, ties=directions.count(0),
                             agree=sum(x * sign > 0 for x in directions),
                             full_reversal=complete and opposite == len(cells),
                             holds_in_all=all(c["answers"][stat]["holds"] for c in included)
                             if complete else None)
    contract = ["within-v1", report["field"], report["group"], a, report["operator"],
                b, list(report["answers"]), report["trial"], dimensions, minimum]
    result = dict(dimensions=", ".join(dimensions), min_each=minimum,
                  total=len(cells), compared=len(included), covered=covered,
                  cells=cells, summary=summary, evidence_sha256=fingerprint([contract, *signatures]))
    if complete and "mean" in summary:
        within = mix = F(0)
        for c in included:
            m = c["answers"]["mean"]["values"]
            x, y = F(m[a]), F(m[b])
            p, q = (F(c["counts"][k], report["counts"][k]) for k in (a, b))
            local = (p+q)*(x-y)/2
            share = (p-q)*(x+y)/2
            c["contribution"] = dict(within=str(local), mix=str(share))
            within += local
            mix += share
        overall = report["answers"]["mean"]["values"]
        delta = F(overall[a])-F(overall[b])
        if within + mix != delta:
            raise ArithmeticError("Subgroup contributions do not reconcile")
        result["mean_change"] = dict(total=str(delta), within=str(within), mix=str(mix))
    return result
