"""Reproduce exact incremental cache decisions and cold-package parity."""
import argparse
import copy
import json
from pathlib import Path
import platform
from unittest.mock import patch

import kvz_workflow as workflow
from kvz_capabilities import sha256


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    root=Path(__file__).resolve().parent
    assets={k:(root/k).read_bytes() for k in
            ("ask.kvz","appointments.csv","workflow_totals.kvz","workflow_merge.kvz")}
    spec=json.loads((root/"workflow.example.json").read_text(encoding="utf8"))
    original=assets["appointments.csv"]
    cutoff=dict(assets,**{"appointments.csv":original.replace(b"2025,18",b"2025,16").replace(b"2025,22",b"2025,24")})
    cascade=dict(assets,**{"appointments.csv":original.replace(b"2025,18",b"2025,20")})
    session=workflow.IncrementalWorkflow()
    records=[]
    for label,data,count in (("cold",assets,3),("warm",assets,0),
                            ("early_cutoff",cutoff,1),("propagating_change",cascade,3)):
        plan=workflow.seal_workflow(spec,data);h=sha256(plan)
        with patch("kvz_workflow.run_contract",wraps=workflow.run_contract) as engine, \
             patch("kvz_workflow.comparison.recompute",wraps=workflow.comparison.recompute) as verifier:
            result=session.run(plan,data,trusted_sha256=h)
            assert result["status"]=="completed",result
            calls=(engine.call_count,verifier.call_count)
        assert calls==(count,count)
        package=result.pop("package")
        full=workflow.run_workflow(plan,data,trusted_sha256=h)
        assert full["status"]=="completed" and full["package"]==package
        check=workflow.verify_workflow(package,plan,data,trusted_sha256=h)
        assert check["verified"]
        records.append(dict(revision=label,engine_calls=calls[0],
                            independent_computation_calls=calls[1],full_package_parity=True,
                            independently_verified=True,full_run_elapsed_ms=full["elapsed_ms"],**result))
    denied=copy.deepcopy(spec)
    denied["stages"][-1]["contract"]["limits"]["max_work"]=0
    refused_plan=workflow.seal_workflow(denied,cascade)
    refusal=session.run(refused_plan,cascade,trusted_sha256=sha256(refused_plan))
    assert refusal["status"]=="interrupted" and "package" not in refusal
    retry=session.run(plan,cascade,trusted_sha256=h)
    assert retry["generation"]==5 and retry["reused"]==3
    assert retry["package_sha256"]==records[-1]["package_sha256"]
    result=dict(platform=platform.system(),python=platform.python_version(),revisions=records,
                failed_revision_status=refusal["status"],failed_revision_reason=refusal["reason"],
                rollback_verified=True,retry_generation=retry["generation"],retry_reused=retry["reused"])
    rendered=json.dumps(result,indent=2)+"\n"
    if args.output:
        with args.output.open("x",encoding="utf8") as out:out.write(rendered)
    print(rendered)


if __name__=="__main__":
    main()
