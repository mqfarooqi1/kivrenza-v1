"""Reproducible synthetic contract audit; no ambient input discovery."""
import argparse
import json
from pathlib import Path
import platform

from kivrenza import run
from kvz_capabilities import grant,sha256
from kvz_execution_contract import seal_contract,compose,run_contract,verify_contract_receipt


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output",type=Path)
    args=ap.parse_args()
    root=Path(__file__).resolve().parent
    source=(root/"ask.kvz").read_bytes()
    files={"appointments.csv":(root/"appointments.csv").read_bytes()}
    m=grant(source,files)
    spec=json.loads((root/"execution_contract.example.json").read_text(encoding="utf-8-sig"))
    a=seal_contract(m,dict(spec,ensures=[]))
    b=seal_contract(m,dict(spec,requires=[],limits=dict(spec["limits"],max_work=100)))
    c=compose(m,[a,b])
    assert c==compose(m,[b,a,a])
    positive=run_contract(source,files,m,c,trusted_sha256=sha256(c))
    assert positive["status"]=="completed" and positive["report"]==run(root/"ask.kvz")
    assert verify_contract_receipt(positive["contract_receipt"],c,m,source,files,
                                  positive["report"],positive["capability_receipt"],sha256(c))
    results=dict(platform=platform.system(),python=platform.python_version(),
                 composed_contract_sha256=sha256(c),receipt=positive["contract_receipt"],
                 work=positive["work"],elapsed_ms=positive["elapsed_ms"],rejections={})
    tests={
        "row_floor":(dict(spec,requires=[dict(spec["requires"][0],min_rows=7)]),"rejected","contract_denied","row_count"),
        "duplicate_key":(dict(spec,requires=[dict(spec["requires"][0],unique=[["year"]])]),"rejected","contract_denied","unique_key"),
        "postcondition":(dict(spec,ensures=[dict(spec["ensures"][0],value=False)]),"rejected","contract_denied","postcondition_failed"),
        "budget":(dict(spec,limits=dict(spec["limits"],max_work=0)),"interrupted","work_limit",None),
    }
    for name,(policy,status,reason,denial) in tests.items():
        contract=seal_contract(m,policy)
        out=run_contract(source,files,m,contract,trusted_sha256=sha256(contract))
        assert (out["status"],out["reason"],out.get("denial"))==(status,reason,denial)
        assert not {"report","capability_receipt","contract_receipt"}.intersection(out)
        results["rejections"][name]={k:out[k] for k in ("status","reason","denial","contract_stage","rule") if k in out}
    text=json.dumps(results,indent=2)+"\n"
    if args.output:
        with args.output.open("x",encoding="utf8") as f:f.write(text)
    print(text)


if __name__=="__main__":
    main()
