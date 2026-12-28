"""Reproducible three-stage certified workflow with a two-parent merge."""
import argparse
import json
from pathlib import Path
import platform
import sys
import subprocess
from tempfile import TemporaryDirectory

from kvz_capabilities import canonical,sha256
from kvz_workflow import seal_workflow,run_workflow,verify_workflow,WorkflowDenied

ASSETS=("ask.kvz","appointments.csv","workflow_totals.kvz","workflow_merge.kvz")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output",type=Path)
    ap.add_argument("--archived-inputs", action="store_true",
                    help="reconstruct the final line endings in the v0.65 archive")
    args=ap.parse_args()
    root=Path(__file__).resolve().parent
    assets={k:(root/k).read_bytes() for k in ASSETS}
    if args.archived_inputs:
        for name in ("workflow_totals.kvz", "workflow_merge.kvz"):
            assets[name] = assets[name].rstrip(b"\r\n")+b"\r\n"
    spec=json.loads((root/"workflow.example.json").read_text(encoding="utf8"))
    plan=seal_workflow(spec,assets);h=sha256(plan)
    one=run_workflow(plan,assets,trusted_sha256=h)
    assert one["status"]=="completed"
    package=one["package"]
    two=run_workflow(plan,assets,trusted_sha256=h)
    assert two["package"]==package
    checked=verify_workflow(package,plan,assets,trusted_sha256=h)
    with TemporaryDirectory() as d:
        p=Path(d)/"plan.json";p.write_bytes(plan)
        q=Path(d)/"package.json";q.write_bytes(package)
        code="""import sys,json
from pathlib import Path
from kvz_workflow import verify_workflow
assets={k:(Path(sys.argv[5])/k).read_bytes() for k in json.loads(sys.argv[4])}
out=verify_workflow(Path(sys.argv[2]).read_bytes(),Path(sys.argv[1]).read_bytes(),assets,trusted_sha256=sys.argv[3])
assert 'kivrenza' not in sys.modules
print(json.dumps(out))
"""
        asset_root = root
        if args.archived_inputs:
            asset_root = Path(d)
            for name, raw in assets.items():
                (asset_root/name).write_bytes(raw)
        isolated=subprocess.check_output([sys.executable,"-B","-c",code,str(p),str(q),h,
                                          json.dumps(ASSETS),str(asset_root)],cwd=root,text=True)
        assert json.loads(isolated)==checked
    forged=json.loads(package)
    forged["stages"][-1]["claim"]["result"]["counts"]["2025"]=99
    try:
        verify_workflow(canonical(forged),plan,assets,trusted_sha256=h)
        raise AssertionError("forged result accepted")
    except WorkflowDenied as exc:
        assert exc.code=="workflow_package_mismatch"
    reject_spec=json.loads(json.dumps(spec))
    reject_spec["stages"][-1]["contract"]["ensures"][0]["value"]=False
    rejected_plan=seal_workflow(reject_spec,assets)
    refused=run_workflow(rejected_plan,assets,trusted_sha256=sha256(rejected_plan))
    assert refused["status"]=="rejected" and "package" not in refused
    result=dict(platform=platform.system(),python=platform.python_version(),verified=checked,
                repeat_package_identical=True,independent_process_without_engine=True,
                stage_bindings=[dict(id=s["id"],input=s["input"],claim_sha256=sha256(canonical(s["claim"])))
                                for s in json.loads(package)["stages"]],
                elapsed_ms=[one["elapsed_ms"],two["elapsed_ms"]],
                forged_result="rejected",failed_final_condition=refused["reason"])
    rendered=json.dumps(result,indent=2)+"\n"
    if args.output:
        with args.output.open("x",encoding="utf8") as f:f.write(rendered)
    print(rendered)


if __name__=="__main__":
    main()
