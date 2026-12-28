"""Parse Kivrenza questions without translating free-form text or guessing intent."""
import re
from kvz_source import statements

LABEL = r'("[^"\n]+"|[a-zA-Z_0-9]+)'
NAME = r'([a-zA-Z_]\w*)'


MEASURES = {
    "mean": "Mean adds the values and divides by their count.",
    "median": "Median gives the middle value, averaging the middle pair for an even count.",
    "min": "Min selects the smallest value.",
    "max": "Max selects the largest value.",
    "sum": "Sum adds all values.",
}
ALIASES = {"avg": "mean", "average": "mean", "avrage": "mean",
           "minimum": "min", "maximum": "max", "total": "sum"}


def near(word, name):
    """Single insertion, deletion, substitution or adjacent swap."""
    if abs(len(word)-len(name)) > 1:
        return False
    if len(word) < len(name):
        return near(name, word)
    if len(word) > len(name):
        return any(word[:i]+word[i+1:] == name for i in range(len(word)))
    diff = [i for i, char in enumerate(word) if char != name[i]]
    if len(diff) <= 1:
        return True
    i = diff[0]
    return diff == [i, i+1] and word[i:i+2] == name[i:i+2][::-1]


def suggestion(token):
    word = token.lower()
    if word in MEASURES:
        return word
    if word in ALIASES:
        return ALIASES[word]
    if not re.fullmatch("[a-z]{3,7}", word):
        return None
    choices = [name for name in MEASURES if near(word, name)]
    return choices[0] if len(choices) == 1 else None


def validate_measures(stats, field, group, line):
    for index, stat in enumerate(stats):
        if not stat:
            raise ValueError(f"Line {line} [AX103] missing measure. Put one measure between commas.")
        if stat in stats[:index]:
            raise ValueError(f"Line {line} [AX102] repeated measure {stat!r}. List each measure only once.")
        if stat in MEASURES or re.fullmatch(r"p[0-9]{1,2}|p100", stat):
            continue
        if re.fullmatch(r"[pP][+-]?[0-9.]+", stat):
            raise ValueError(f"Line {line} [AX104] invalid percentile {stat!r}. Use p0 through p100, for example p90.")
        message = f"Line {line} [AX101] unknown measure {stat!r}."
        candidate = suggestion(stat)
        if candidate and candidate not in stats:
            revised = stats.copy()
            revised[index] = candidate
            message += f"\nDid you mean: ask {', '.join(revised)} of {field} by {group}\n{MEASURES[candidate]}"
        else:
            message += " Choose a distinct measure from mean, median, min, max, sum or p0 through p100."
        raise ValueError(message)


def parse(text):
    return parse_lines(list(statements(text)))


def parse_lines(lines):

    def read(i, pattern, hint):
        if i >= len(lines):
            raise ValueError(f"Missing line. Try: {hint}")
        n, line = lines[i]
        match = re.fullmatch(pattern, line)
        if not match:
            raise ValueError(f"Line {n}: try {hint}")
        return match.groups()

    path, = read(0, r'from\s+"([^"\n]+)"', 'from "appointments.csv"')
    measures, field, group = read(1, rf"ask\s+(.+?)\s+of\s+{NAME}\s+by\s+{NAME}",
                                  "ask mean, median, p90 of days by year")
    stats = [s.strip() for s in measures.split(",")]
    validate_measures(stats, field, group, lines[1][0])
    left, direction, right = read(2, rf"is\s+{LABEL}\s+(below|above)\s+{LABEL}\s*\?",
                                  'is 2026 below 2025? Quote labels containing spaces.')
    dimensions, minimum, i = (), 1, 3
    explore = len(lines) > i and lines[i][1].split()[0] == "explore"
    if explore and "mean" not in stats:
        raise ValueError(f"Line {lines[i][0]}: include mean to compare mix contributions.")
    if explore or (len(lines) > i and lines[i][1].startswith("within")):
        names, threshold = read(i, r"(?:within|explore)\s+([a-zA-Z_]\w*(?:\s*,\s*[a-zA-Z_]\w*)*)(?:\s+at\s+least\s+(\d+)\s+each)?",
                                "within clinic, region at least 2 each")
        dimensions = tuple(x.strip() for x in names.split(","))
        minimum = int(threshold or 1)
        if minimum < 1 or len(set((field, group, *dimensions))) != 2+len(dimensions):
            raise ValueError(f"Line {lines[i][0]}: use distinct columns and a positive minimum.")
        i += 1
    if len(lines) > i+1:
        raise ValueError(f"Line {lines[i+1][0]}: only one question per file.")
    trial = read(i, r"try\s+up\s+to\s+(\d+)\s+more\s+at\s+([+-]?\d+(?:\.\d+)?)",
                 "try up to 10 more at 40") if len(lines) == i+1 else None
    return (path, group, field, stats, left.strip('"'), "<" if direction == "below" else ">",
            right.strip('"'), trial, dimensions, minimum, explore)


def display(report):
    a, b = report["target"], report["reference"]
    print(f"{report['field']} by {report['group']} | {a} {report['operator']} {b}")
    for key, item in report["answers"].items():
        verdict = "yes" if item["holds"] else "no"
        print(f"  {key}: {verdict} ({item['values'][a]} vs {item['values'][b]})")
        if report["trial"] and item["holds"]:
            k = item["minimum"]
            print(f"    First failure: {k} ({item['outcome']})" if k else "    Holds within budget")
    if "explore" in report:
        from kvz_explore import display as describe
        describe(report["explore"])
    if "within" in report:
        audit = report["within"]
        print(f"Within {audit['dimensions']}: {audit['compared']}/{audit['total']} strata compared")
        for cell in audit["cells"].values():
            print(f"  {cell['labels']} {cell['counts']} | {cell['status']}")
            for key, item in cell.get("answers", {}).items():
                v = item["values"]
                print(f"    {key}: {v[a]} vs {v[b]} | " + ("yes" if item["holds"] else "no"))
        for key, summary in audit["summary"].items():
            if summary["full_reversal"]:
                print(f"  {key}: direction reverses in every stratum.")
        if "mean_change" in audit:
            d = audit["mean_change"]
            print(f"Mean difference {d['total']} = within {d['within']} + mix ({d['mix']})")
        elif audit["compared"] != audit["total"]:
            print("Incomplete coverage. No all-strata conclusion.")
    if report["disagreement"]:
        print("The answer depends on the measure.")
