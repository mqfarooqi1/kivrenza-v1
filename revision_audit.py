"""Reproduce verified revision differences and a fresh-process certificate check."""
import argparse
import copy
import json
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory

from kvz_capabilities import canonical,sha256
from kvz_workflow import seal_workflow,run_workflow
from kvz_revision import Revision,RevisionDenied,certify_revision,verify_revision


def make(spec,assets):
    plan=seal_workflow(spec,assets);h=sha256(plan)
    result=run_workflow(plan,assets,trusted_sha256=h)
    assert result["status"]=="completed",result
    return Revision(plan,assets,result["package"],h)


def summarise(raw):
    cert=json.loads(raw)
    return dict(certificate_sha256=sha256(raw),before=cert["before"],after=cert["after"],
       stages=[dict(id=s["id"],changed_sections=list(s["changes"]),evaluation_changes=s["evaluation_changes"],
                    reuse_eligible=s["reuse_eligible"],comparison=s["comparison"]) for s in cert["stages"]])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    root=Path(__file__).resolve().parent
    assets={k:(root/k).read_bytes() for k in
            ("ask.kvz","appointments.csv","workflow_totals.kvz","workflow_merge.kvz")}
    spec=json.loads((root/"workflow.example.json").read_text(encoding="utf8"))
    old=make(spec,assets)
    data=assets["appointments.csv"]
    cutoff=make(spec,dict(assets,**{"appointments.csv":data.replace(b"2025,18",b"2025,16").replace(b"2025,22",b"2025,24")}))
    cascade=make(spec,dict(assets,**{"appointments.csv":data.replace(b"2025,18",b"2025,20")}))
    cert=certify_revision(old,cutoff)
    propagated=certify_revision(old,cascade)
    stages={s["id"]:s for s in json.loads(cert)["stages"]}
    assert stages["original"]["comparison"]["values_changed"]==["p90"]
    assert all(stages[k]["reuse_eligible"] and list(stages[k]["changes"])==["lineage"]
               for k in ("group-totals","merge"))
    assert all(s["evaluation_changes"]==["input"] for s in json.loads(propagated)["stages"])
    assert verify_revision(propagated,old,cascade)["verified"]
    # Independent checker in a fresh process, with explicit bytes.
    with TemporaryDirectory() as d:
        folder=Path(d)
        for side,v in (("before",old),("after",cutoff)):
            (folder/(side+".plan")).write_bytes(v.plan)
            (folder/(side+".package")).write_bytes(v.package)
            for name,value in v.assets.items():
                (folder/(side+"-"+name)).write_bytes(value)
        (folder/"certificate.json").write_bytes(cert)
        code="""import sys,json
from pathlib import Path
from kvz_revision import Revision,verify_revision
from kvz_capabilities import sha256
root=Path(sys.argv[1]);names=json.loads(sys.argv[2])
def revision(side,trust):
    return Revision((root/(side+'.plan')).read_bytes(),{k:(root/(side+'-'+k)).read_bytes() for k in names},(root/(side+'.package')).read_bytes(),trust)
checked=verify_revision((root/'certificate.json').read_bytes(),revision('before',sys.argv[3]),revision('after',sys.argv[4]))
assert 'kivrenza' not in sys.modules
print(json.dumps(checked))
"""
        check=json.loads(subprocess.check_output([sys.executable,"-B","-c",code,str(folder),
             json.dumps(list(assets)),old.trusted_sha256,cutoff.trusted_sha256],cwd=root,text=True))
        assert check["verified"] and check["certificate_sha256"]==sha256(cert)
    forged=json.loads(cert)
    forged["stages"][0]["comparison"]["measures"][0]["values"]["2025"]["delta"]="99"
    try:
        verify_revision(canonical(forged),old,cutoff)
        raise AssertionError("forged certificate accepted")
    except RevisionDenied as exc:assert exc.code=="revision_certificate_mismatch"
    # A truth transition under the exact same query, with no release assertion.
    truth_spec=copy.deepcopy(spec);truth_spec["stages"]=truth_spec["stages"][:1]
    truth_spec["stages"][0]["contract"]["ensures"]=[]
    truth_assets={k:assets[k] for k in ("ask.kvz","appointments.csv")}
    truth_before=make(truth_spec,truth_assets)
    truth_after=make(truth_spec,dict(truth_assets,**{"appointments.csv":data.replace(b"2026,8",b"2026,80")}))
    truth=certify_revision(truth_before,truth_after)
    assert verify_revision(truth,truth_before,truth_after)["verified"]
    assert "mean" in json.loads(truth)["stages"][0]["comparison"]["holds_changed"]
    output=dict(platform=platform.system(),python=platform.python_version(),
        early_cutoff=summarise(cert),propagating_change=summarise(propagated),
        truth_transition=summarise(truth),fresh_process_without_interpreter=True,forged_change="rejected")
    rendered=json.dumps(output,indent=2)+"\n"
    if args.output:
        with args.output.open("x",encoding="utf8") as f:f.write(rendered)
    print(rendered)


if __name__=="__main__":
    main()
