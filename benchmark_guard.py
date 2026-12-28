"""Demonstrate deterministic budget boundaries and atomic guarded outcomes."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

from benchmark_quantiles import fixture, MEASURES, write_program
from kivrenza import run
from kvz_guard import guarded_run


def canonical(report):
    return json.dumps(report,sort_keys=True,separators=(",",":")).encode()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows",type=int,default=20000)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    if args.rows<2 or args.rows%2:
        parser.error("rows must be positive and even")
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        csv=root/"sample.csv"
        fixture(csv,args.rows,False)
        program=root/"guard.kvz"
        write_program(program, MEASURES, 1000000000000)
        expected=canonical(run(program))
        discovery=guarded_run(program,max_work=2**63-1)
        assert discovery["status"]=="completed" and canonical(discovery["report"])==expected
        units=discovery["work"]["used"]
        outcomes={}
        for name,options,status,reason in (
            ("exact_budget",dict(max_work=units),"completed","finished"),
            ("one_unit_short",dict(max_work=units-1),"interrupted","work_limit"),
            ("half_rows",dict(max_work=args.rows//2),"interrupted","work_limit"),
            ("tiny_report",dict(max_report_bytes=1),"interrupted","report_limit"),
            ("deadline",dict(timeout_ms=10),"interrupted","deadline")):
            out=guarded_run(program,**options)
            if (out["status"],out["reason"])!=(status,reason):
                raise RuntimeError(f"{name}: {out['status']}, {out['reason']}")
            if status=="completed":
                assert canonical(out.pop("report"))==expected
            else:
                assert "report" not in out
            outcomes[name]=out
        result=dict(python=platform.python_version(),platform=platform.system(),
                    rows=args.rows,measures=len(MEASURES),
                    data_sha256=hashlib.sha256(csv.read_bytes()).hexdigest(),
                    program_sha256=hashlib.sha256(program.read_bytes()).hexdigest(),
                    report_sha256=hashlib.sha256(expected).hexdigest(),
                    deterministic_work_units=units,outcomes=outcomes)
        text=json.dumps(result,indent=2)+"\n"
        if args.output:
            with args.output.open("x",encoding="utf-8") as f:
                f.write(text)
        print(text)


if __name__=="__main__":
    main()
