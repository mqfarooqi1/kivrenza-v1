"""Run synthetic p90 timing and peak process memory in an isolated interpreter."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
WORKER = """
import sys, json, time
import kivrenza
if sys.platform == 'win32':
    import psutil
else:
    import resource
start = time.perf_counter()
report = kivrenza.run(sys.argv[1])
elapsed = time.perf_counter()-start
if sys.platform == 'win32':
    peak = psutil.Process().memory_info().peak_wset
else:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform != 'darwin':
        peak *= 1024
print(json.dumps(dict(seconds=round(elapsed,3), peak_mib=round(peak/2**20,2),
                      minimum=report['minimum'], evidence=report['evidence_sha256'])))
"""


def bench(engine, blocks=1000):
    # Every block contains 500 observations per group and 100 distinct
    # integers in each. Generate once outside the timed child process.
    chunk = "".join(f"{2025+j%2},{(j//2)%100+10*(1-j%2)}\n" for j in range(1000))
    with tempfile.TemporaryDirectory() as tmp:
        program = Path(tmp)/"p90.kvz"
        program.write_text((ROOT/"p90.kvz").read_text().replace("10 records at 40","1000000 records at 150"))
        with (Path(tmp)/"appointments.csv").open("w",newline="") as f:
            f.write("year,days\n")
            for _ in range(blocks):
                f.write(chunk)
        return json.loads(subprocess.check_output([sys.executable,"-B","-c",WORKER,str(program)],cwd=engine))


if __name__ == "__main__":
    for engine in sys.argv[1:] or [ROOT]:
        print(bench(engine),flush=True)
