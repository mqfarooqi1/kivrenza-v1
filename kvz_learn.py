"""Reproducible binary classification with a separate evaluation sample."""
import ast
from datetime import date
from hashlib import sha256
from math import exp, isfinite, log, sqrt
from random import Random
import re

from kvz_language import ID, _unknown


def _parse(lines):
    def consume(text):
        if lines and lines[0][1] == text:
            lines.popleft()
            return True
        return False

    using = lines and re.fullmatch(rf"using\s+({ID}(?:\s*,\s*{ID})*)", lines.popleft()[1])
    if not using:
        raise ValueError("list numeric predictors with using")
    features = [s.strip() for s in using[1].split(",")]
    if len(features) > 12 or len(set(features)) != len(features):
        raise ValueError("use 1 to 12 distinct predictors")
    if not consume("compare models"):
        raise ValueError("expected compare models")
    if not lines:
        raise ValueError("expected validate automatically, validate by ID or validate over date")
    clause = lines.popleft()[1]
    match = re.fullmatch(rf"validate\s+(by|over)\s+({ID})", clause)
    if not match and clause != "validate automatically":
        raise ValueError("expected validate automatically, validate by ID or validate over date")
    mode, field = match.groups() if match else ("automatic", None)
    gap = 0
    if lines and lines[0][1].startswith("gap"):
        pause = re.fullmatch(r"gap\s+([0-9]+)\s+periods?", lines.popleft()[1])
        if mode != "over" or not pause:
            raise ValueError("use gap N periods only after validate over date")
        gap = int(pause[1])
    if not consume("}"):
        raise ValueError("expected } after validation")
    options = [consume(s) for s in ("explain predictions", "identify important features",
                                     "test reliability", "visualise performance")]
    consume("reveal")
    if lines:
        raise ValueError(f"line {lines[0][0]}: unexpected instruction after learn")
    return features, mode, field, gap, *options


def _partition(x):
    # No target, input order or process-specific hash in the split key.
    key = "|".join(float(v).hex() if v else "0" for v in x)
    bucket = int(sha256(key.encode()).hexdigest(), 16) % 100
    return "train" if bucket < 60 else "validation" if bucket < 80 else "test"


def _split(rows, mode, field, gap):
    """Assign whole units before looking at predictors or labels."""
    groups = {}
    precision = None
    for row, ids in rows:
        token = str(row[field]).strip()
        if not token:
            raise ValueError(f"row {ids[0]}: missing split key {field}")
        if mode == "over":
            try:
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?", token):
                    raise ValueError
                date.fromisoformat(token+"-01" if len(token)==7 else token)
            except ValueError:
                raise ValueError(f"row {ids[0]}: expected YYYY-MM or YYYY-MM-DD in {field}") from None
            if precision and precision != len(token):
                raise ValueError("use one date precision for all periods")
            precision = len(token)
        groups.setdefault(token, []).append(ids[0])

    if mode == "by":
        keys = sorted(groups, key=lambda k: sha256(k.encode("utf-8")).digest())
    else:
        keys = sorted(groups)
    n = len(keys)
    if n < 5:
        raise ValueError(f"need at least five distinct values in {field}")
    a, b = 3*n//5, 4*n//5
    if gap >= min(a,b-a):
        raise ValueError("gap leaves no training or validation periods")
    plan = {"train":keys[:a-gap], "validation":keys[a:b-gap], "test":keys[b:]}
    assignments, blocks = {}, {}
    for name, units in plan.items():
        block = dict(units=len(units))
        if mode == "over":
            block.update(first=units[0], last=units[-1])
        blocks[name] = block
        for unit in units:
            for index in groups[unit]:
                assignments[index] = name
    audit = dict(mode=mode, field=field, units=n, blocks=blocks,
                 gap=gap, excluded=len(rows)-len(assignments))
    if gap:
        audit["excluded_periods"] = ", ".join(keys[a-gap:a]+keys[b-gap:b])
    return assignments, audit


def _sigmoid(z):
    t = exp(-abs(z))
    return 1/(1+t) if z >= 0 else t/(1+t)


def _logistic(train, names, rate):
    n = len(train)
    centers, scales = {}, {}
    for j,key in enumerate(names):
        col = [x[j] for x,_,_ in train]
        centers[key] = sum(col)/n
        scales[key] = sqrt(sum((v-centers[key])**2 for v in col)/n) or 1
    design = [([1.0]+[(v-centers[k])/scales[k] for k,v in zip(names,x)],y)
              for x,y,_ in train]
    weights = [log(rate/(1-rate))]+[0.0]*len(names)
    # Full-batch gradient descent with a fixed L2 penalty on slopes only.
    step = 1/(0.25*(len(names)+1)+0.01)
    for _ in range(80):
        grad = [0.0]*len(weights)
        for x,y in design:
            residual = _sigmoid(sum(v*w for v,w in zip(x,weights)))-y
            for j,v in enumerate(x):
                grad[j] += residual*v
        weights = [w-step*(g/n+(0.01*w if j else 0)) for j,(w,g) in enumerate(zip(weights,grad))]
    return dict(kind="logistic",center=centers,scale=scales,intercept=weights[0],
                weights=dict(zip(names,weights[1:])))


def _stump(train, names, rate):
    best = dict(kind="baseline",rate=rate)
    loss = len(train)*rate*(1-rate)
    n = len(train)
    events = sum(y for _,y,_ in train)
    for j,key in enumerate(names):
        pairs = sorted((x[j],y) for x,y,_ in train)
        left = 0
        for i,(value,y) in enumerate(pairs,1):
            left += y
            if i < 5 or n-i < 5 or pairs[i][0] == value:
                continue
            right = events-left
            score = left*(1-left/i)+right*(1-right/(n-i))
            if score < loss:
                loss = score
                best = dict(kind="stump",field=key,threshold=value,
                            low=(left+1)/(i+2),high=(right+1)/(n-i+2))
    return best


def predict(model, values):
    """Score a mapping of numeric feature names using the selected model."""
    if model["kind"] == "baseline":
        return model["rate"]
    if model["kind"] == "stump":
        return model["low" if values[model["field"]] <= model["threshold"] else "high"]
    return _sigmoid(model["intercept"]+sum(
        w*((values[k]-model["center"][k])/model["scale"][k]) for k,w in model["weights"].items()))


def _brier(model, records):
    return sum((predict(model,x)-y)**2 for x,y,_ in records)/len(records)


def _importance(model, records, names, score):
    result = {}
    rng = Random(27)
    for key in names:
        values = [x[key] for x,_,_ in records]
        changes = []
        for _ in range(5):
            rng.shuffle(values)
            shuffled = [(dict(x,**{key:v}),y,i) for (x,y,i),v in zip(records,values)]
            changes.append(_brier(model,shuffled)-score)
        result[key] = sum(changes)/len(changes)
    return result


def analyse(lines, target, rows, columns, expressions, number):
    names, mode, field, gap, explain, importance, reliability, visual = _parse(lines)
    for key in [target,*names]:
        if key not in columns:
            _unknown(key,columns)
    dependencies = {k:{k} for k in columns}
    for key,rhs in expressions:
        deps = {n.id for n in ast.walk(ast.parse(rhs,mode="eval")) if isinstance(n,ast.Name)}
        dependencies[key] = {key}.union(*(dependencies.get(d,set()) for d in deps))
    for key in names:
        if target in dependencies[key] or key in dependencies[target]:
            raise ValueError(f"target leakage: {key} and {target} depend on each other or are identical")
    if field:
        if field not in columns:
            _unknown(field,columns)
        if dependencies[field] & dependencies[target]:
            raise ValueError("target leakage: split key must be independent of the outcome definition")
        for key in names:
            if dependencies[field] & dependencies[key]:
                raise ValueError(f"split key {field} overlaps predictor {key} or its derivation")
        assignments, audit = _split(rows, mode, field, gap)
    parts = {"train":[], "validation":[], "test":[]}
    for row,ids in rows:
        i = ids[0]
        if field and i not in assignments:
            continue
        y = number(row,target,i)
        if y not in (0,1):
            raise ValueError(f"row {i}: expected binary 0 or 1 in {target}")
        x = [float(number(row,k,i)) for k in names]
        if any(not isfinite(v) or abs(v)>1e50 for v in x):
            raise ValueError(f"row {i}: predictor outside supported range")
        partition = assignments[i] if field else _partition(x)
        parts[partition].append((x,int(y),i))
    train = parts["train"]
    if len(train)<20 or min(len(parts["validation"]),len(parts["test"]))<5:
        raise ValueError("need at least 20 training, 5 validation and 5 test rows after partitioning")
    rate = sum(y for _,y,_ in train)/len(train)
    if rate in (0,1):
        raise ValueError("training rows must contain both outcomes")
    for j,key in enumerate(names):
        if all(x[j]==y for x,y,_ in train) or all(x[j]==1-y for x,y,_ in train):
            raise ValueError(f"possible target leakage: {key} copies or inverts the training outcome")
    models = {"baseline":dict(kind="baseline",rate=rate),
              "stump":_stump(train,names,rate),"logistic":_logistic(train,names,rate)}
    def mapped(part):
        return [(dict(zip(names,x)),y,i) for x,y,i in parts[part]]
    validation = mapped("validation")
    scores = {name:_brier(model,validation) for name,model in models.items()}
    winner = min(scores,key=scores.get)
    model = models[winner]
    test = mapped("test")
    brier = _brier(model,test)
    periods = {}
    if mode == "over":
        dates = {ids[0]:str(row[field]).strip() for row,ids in rows}
    matrix = dict(tp=0,tn=0,fp=0,fn=0)
    predictions = {}
    bins = {}
    for x,y,i in test:
        p = predict(model,x)
        positive = int(p>=0.5)
        matrix[("t" if positive==y else "f")+("p" if positive else "n")] += 1
        if mode == "over":
            block = periods.setdefault(dates[i],dict(count=0, observed=0, predicted=0.0, brier=0.0))
            block["count"] += 1
            block["observed"] += y
            block["predicted"] += p
            block["brier"] += (p-y)**2
        if explain:
            entry = dict(actual=y, probability=p)
            if winner == "logistic":
                entry["log_odds"] = {k:w*((x[k]-model["center"][k])/model["scale"][k])
                                     for k,w in model["weights"].items()}
            elif winner == "stump":
                entry["branch"] = "low" if x[model["field"]] <= model["threshold"] else "high"
            predictions[str(i)] = entry
        if reliability:
            key = str(min(4,int(p*5)))
            cell = bins.setdefault(key,dict(count=0,events=0,predicted=0.0))
            cell["count"] += 1
            cell["events"] += y
            cell["predicted"] += p
    for cell in bins.values():
        cell["predicted"] /= cell["count"]
        cell["observed"] = cell["events"]/cell["count"]
    report = dict(target=target,features=", ".join(names),model=model,selected=winner,
                  split={k:len(v) for k,v in parts.items()},validation_brier=scores,
                  test_brier=brier,baseline_brier=_brier(models["baseline"],test),
                  accuracy=(matrix["tp"]+matrix["tn"])/len(test),confusion=matrix,visual=visual,
                  warning="Check predictor timing, repeated subjects and proxy labels before relying on these scores.")
    if field:
        report["validation"] = audit
        if mode == "by":
            report["warning"] = "Each group is kept together. This split does not test future periods."
        else:
            for block in periods.values():
                for metric in ("observed","predicted","brier"):
                    block[metric] /= block["count"]
            audit["periods"] = dict(sorted(periods.items()))
            report["warning"] = "Periods are chronological. Check label delays, feature timing and repeated subjects."
    if explain:
        report["predictions"] = predictions
    if reliability:
        report["calibration"] = bins
    if importance:
        report["importance"] = _importance(model,test,names,brier)
    return report


def display(r):
    print(f"{r['target']} | selected {r['selected']} | split {r['split']}")
    if "validation" in r:
        audit = r["validation"]
        print(f"Validate {audit['mode']} {audit['field']} | {audit['excluded']} excluded rows")
        for key,block in audit["blocks"].items():
            span = f"{block['first']} to {block['last']}" if "first" in block else "groups"
            print(f"{key}: {block['units']} {span}")
        for period,stats in audit.get("periods",{}).items():
            print(f"{period}: n={stats['count']} predicted {stats['predicted']:.1%} "
                  f"observed {stats['observed']:.1%} Brier {stats['brier']:.5f}")
        if audit["gap"]:
            print("Excluded periods:",audit["excluded_periods"])
    for key,v in r["validation_brier"].items():
        print(f"Validation Brier {key}: {v:.5f}")
    print(f"Test Brier {r['test_brier']:.5f} | baseline {r['baseline_brier']:.5f}")
    print(f"Test accuracy {r['accuracy']:.2%} | {r['confusion']}")
    for key,v in r.get("importance",{}).items():
        print(f"Shuffle {key}: Brier change {v:+.5f}")
    for key,c in sorted(r.get("calibration",{}).items()):
        print(f"Band {key} | n={c['count']} | predicted {c['predicted']:.1%} | observed {c['observed']:.1%}")
    if "predictions" in r:
        print("Inspect individual predictions in the playground or JSON report.")
    print(r["warning"])
