"""Release audit using explicit synthetic fixture grants, not ambient discovery."""
import argparse
import json
from pathlib import Path
import platform

from kivrenza import run
from kvz_capabilities import grant,run_capability,verify_receipt,sha256,canonical

# This is the trusted test operator's explicit fixture allowlist.
CASES={
    "ask.kvz":("appointments.csv",),"within.kvz":("clinics.csv",),
    "explore.kvz":("service.csv",),"demo.kvz":("appointments.csv",),
    "effect.kvz":("routing.csv",),"paired.kvz":("paired.csv",),
    "reversal.kvz":("reversal.csv",),"retain.kvz":("threshold.csv",),
    "people.kvz":("visits.csv",),"orders.kvz":("orders.csv","customers.csv"),
    "impact.kvz":("typed.csv",),"exchange.kvz":("exchange.csv",),
    "learn.kvz":("churn.csv",),"forecast.kvz":("monthly_sales.csv",),
    "rows.kvz":("appointments.csv",),"coverage.kvz":("rates.kvz","ratios.kvz"),
    "decisions.kvz":("metrics.kvz",),"worlds.kvz":(),"growth.kvz":(),
    "expression_history.kvz":(),"history_window.kvz":(),
}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output",type=Path)
    args=ap.parse_args()
    root=Path(__file__).resolve().parent
    checks={}
    for name,aliases in CASES.items():
        program=root/name
        source=program.read_bytes()
        files={alias:(root/alias).read_bytes() for alias in aliases}
        manifest=grant(source,files)
        approved=sha256(manifest)
        out=run_capability(source,files,manifest,trusted_sha256=approved)
        if out["status"]!="completed" or out["report"]!=run(program,workers=1):
            raise RuntimeError(f"{name}: parity failure {out.get('reason')}")
        receipt=out["capability_receipt"]
        assert verify_receipt(receipt,manifest,out["report"],approved)
        checks[name]=dict(manifest_sha256=approved,report_sha256=receipt["report_sha256"],
                          dependencies=json.loads(manifest)["dependencies"],
                          reads={item["alias"]:item["reads"] for item in receipt["reads"]})
    source=(root/"ask.kvz").read_bytes()
    files={"appointments.csv":(root/"appointments.csv").read_bytes()}
    manifest=grant(source,files)
    attacks={}
    for name,s,f,m,expected,code in (
        ("no_grant",source,{},manifest,sha256(manifest),"missing_grant"),
        ("extra_grant",source,dict(files,**{"private.csv":b"not approved"}),manifest,sha256(manifest),"unused_grant"),
        ("changed_program",source+b"\n# modified",files,manifest,sha256(manifest),"manifest_input_mismatch"),
        ("changed_data",source,dict(files,**{"appointments.csv":files["appointments.csv"]+b"x"}),manifest,sha256(manifest),"manifest_input_mismatch"),
        ("wrong_authority",source,files,manifest,"0"*64,"approval_hash_mismatch")):
        out=run_capability(s,f,m,trusted_sha256=expected)
        assert (out["status"],out["reason"],out["denial"])==("rejected","capability_denied",code)
        assert "report" not in out and "capability_receipt" not in out
        attacks[name]=out["denial"]
    results=dict(python=platform.python_version(),platform=platform.system(),
                 exact_report_parity=len(checks),cases=checks,denials=attacks)
    rendered=json.dumps(results,indent=2)+"\n"
    if args.output:
        with args.output.open("x",encoding="utf8") as file:
            file.write(rendered)
    print(f"{len(checks)} exact report/receipt checks; {len(attacks)} attack denials")


if __name__=="__main__":
    main()
