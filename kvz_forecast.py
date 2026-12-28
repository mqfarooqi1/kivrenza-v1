"""Monthly forecasting with chronological model selection and calibration."""
from math import ceil, isfinite
from statistics import median
import re

from kvz_language import _unknown


def _month(i):
    year, month = divmod(i, 12)
    if not 1 <= year <= 9999:
        raise ValueError("forecast exceeds the supported calendar")
    return f"{year:04}-{month+1:02}"


def _fit(y, period, horizon):
    # A common trend and a separate intercept for each seasonal position.
    n = len(y)
    means = [sum(y[j::period])/len(y[j::period]) for j in range(period)]
    centers = [j+period*((n-1-j)//period)/2 for j in range(period)]
    dx = [i-centers[i%period] for i in range(n)]
    slope = sum(d*(v-means[i%period]) for i,(d,v) in enumerate(zip(dx,y)))/sum(d*d for d in dx)
    return slope, [means[i%period]+slope*(i-centers[i%period]) for i in range(n,n+horizon)]


def _models(y, h):
    return {"last": [y[-1]]*h, "trend": _fit(y,1,h)[1],
            "annual": [y[-12+i%12] for i in range(h)],
            "annual trend": _fit(y,12,h)[1]}


def _anomalies(y, start):
    # Compare each annual change to past changes only.
    flags = {}
    changes = [y[i]-y[i-12] for i in range(12,len(y))]
    for i in range(12,len(changes)):
        past = changes[max(0,i-24):i]
        center = median(past)
        mad = median(abs(x-center) for x in past)
        if abs(changes[i]-center) > 3.5*1.4826*mad:
            flags[_month(start+i+12)] = dict(actual=y[i+12], expected=y[i]+center)
    return flags


def analyse(lines, fields, rows, columns, number):
    value, time = fields
    for key in fields:
        if key not in columns:
            _unknown(key, columns)
    if value == time:
        raise ValueError("use separate value and month columns")

    def consume(text):
        if lines and lines[0][1] == text:
            lines.popleft()
            return True
        return False

    trend = consume("detect trend")
    seasonal = consume("detect seasonality")
    anomalies = consume("identify anomalies")
    header = lines and re.fullmatch(r"forecast next ([0-9]+) months?\s*\{", lines.popleft()[1])
    if not header or not 1 <= int(header[1]) <= 24:
        raise ValueError("use forecast next 1 to 24 months followed by an opening brace")
    h = int(header[1])
    level = lines and re.fullmatch(r"confidence ([0-9]+)%", lines.popleft()[1])
    if not level or not 50 <= int(level[1]) <= 99 or not consume("}"):
        raise ValueError("use confidence 50% to 99% and close the forecast block")
    confidence = int(level[1])
    explain = consume("explain forecast")
    visual = consume("visualise future")
    consume("reveal")
    if lines:
        raise ValueError(f"line {lines[0][0]}: expected explain forecast then visualise future")

    data = {}
    for row, ids in rows:
        label = str(row[time]).strip()
        if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])",label) or label.startswith("0000"):
            raise ValueError(f"row {ids[0]}: expected YYYY-MM in {time}")
        i = int(label[:4])*12+int(label[5:])-1
        if i in data:
            raise ValueError(f"duplicate month {label}")
        x = float(number(row,value,ids[0]))
        if not isfinite(x) or abs(x)>1e100:
            raise ValueError(f"row {ids[0]}: value outside forecast range")
        data[i] = x
    if not data:
        raise ValueError("no monthly observations")
    start = min(data)
    n = len(data)
    for i in range(start,start+n):
        if i not in data:
            raise ValueError(f"missing month {_month(i)}")
    y = [data[i] for i in range(start,start+n)]
    # Split by target dates. No selection target appears in calibration.
    minimum = 24+2*(h+11)
    if n < minimum:
        raise ValueError(f"need at least {minimum} consecutive months for horizon {h}")
    size = min(60,(n-24)//2)
    split = n-size
    errors = {}
    for origin in range(split-size,split-h+1):
        for name, estimates in _models(y[:origin],h).items():
            errors.setdefault(name,[]).extend(abs(y[origin+j]-v) for j,v in enumerate(estimates))
    scores = {k:sum(e)/len(e) for k,e in errors.items()}
    best = min(scores,key=scores.get)
    residuals = [[] for _ in range(h)]
    for origin in range(split,n-h+1):
        for j,v in enumerate(_models(y[:origin],h)[best]):
            residuals[j].append(abs(y[origin+j]-v))
    count = len(residuals[0])
    rank = ceil((count+1)*confidence/100)
    future = {}
    for j,v in enumerate(_models(y,h)[best]):
        width = sorted(residuals[j])[min(rank,count)-1]
        future[_month(start+n+j)] = dict(estimate=v, lower=v-width, upper=v+width)
    result = dict(value=value, time=time, observations=n, model=best, confidence=confidence,
                  horizon=h, scores=scores, origins=count, capped=rank>count,
                  selection_end=_month(start+split-1), calibration_start=_month(start+split),
                  history={_month(start+i):y[i] for i in range(max(0,n-36),n)},
                  future=future, explain=explain, visual=visual)
    if trend:
        result["monthly_slope"] = _fit(y,1,1)[0]
    if seasonal:
        result["annual_improves"] = min(scores["annual"],scores["annual trend"]) < min(scores["last"],scores["trend"])
    if anomalies:
        result["flags"] = _anomalies(y,start)
    return result


def display(r):
    print(f"{r['value']} | {r['model']} | {r['confidence']}% nominal empirical prediction bands")
    if r["explain"]:
        for name,score in r["scores"].items():
            print(f"{name}: validation MAE {score:.3f}")
        print(f"Calibration from {r['calibration_start']} | {r['origins']} origins per horizon")
    if "monthly_slope" in r:
        print(f"Linear trend per month: {r['monthly_slope']:+.3f}")
    if "annual_improves" in r:
        print("Annual model improves validation:",r["annual_improves"])
    if "flags" in r:
        print("Unusual annual changes:",", ".join(r["flags"]) or "none")
    if r["capped"]:
        print("Too few errors for requested rank. Using largest observed error.")
    for key,p in r["future"].items():
        print(f"{key}  {p['estimate']:.2f}  [{p['lower']:.2f}, {p['upper']:.2f}]")
