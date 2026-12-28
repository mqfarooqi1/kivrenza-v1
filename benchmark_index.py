"""Run a million-record exact duplicate check in memory and with automatic spill."""
from benchmark_validation import SOURCE, generate
from kvz_index import Indexes, index_budget
from kvz_pipeline import analyse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch


def measure(base, mib):
    start = perf_counter()
    with index_budget(mib), patch.object(Indexes, "spill", autospec=True,
                                         side_effect=Indexes.spill) as spill:
        result = analyse(SOURCE + " totals", base)
        print(mib, "MiB threshold", spill.call_count, "spills",
              round(perf_counter()-start, 3), "s", flush=True)
        assert spill.call_count == int(mib == 16)
    return result


if __name__ == "__main__":
    with TemporaryDirectory(dir=".") as directory:
        base = Path(directory)
        generate(base, 1000000)
        memory = measure(base, 256)
        adaptive = measure(base, 16)
        assert memory == adaptive
        audit = adaptive["pipeline"]["contract"]
        assert audit["accepted"] == 999998
        assert set(audit["rejected"]) == {"1", "1000000"}
        print("Full reports matched")
