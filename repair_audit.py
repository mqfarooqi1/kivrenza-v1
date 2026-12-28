"""Measure proof reuse separately from elapsed time on a synthetic chain."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter

from kvz_capabilities import sha256
from kvz_integer_verify import seal_integer
from kvz_junction import solve_junction
from kvz_junction_verify import verify_junction
from kvz_repair import repair_junction


def audit():
    model=json.loads(Path(__file__).with_name('junction.example.json').read_text(encoding='utf8'))
    old=seal_integer(model);start=perf_counter()
    base=solve_junction(old,trusted_sha256=sha256(old))
    base_seconds=perf_counter()-start
    variants={}
    m=deepcopy(model);m['scenarios'][0]['baseline']='2';variants['final_baseline']=m
    m=deepcopy(model);m['constraints'][0]['max']='11/10';variants['redundant_rational_bound']=m
    m=deepcopy(model);m['constraints'][0]['max']='0';variants['material_bound']=m
    m=deepcopy(model);m['budget']='6';variants['budget']=m
    results={}
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder);a=root/'old';b=root/'base';c=root/'new';d=root/'delta'
        a.write_bytes(old);b.write_bytes(base)
        for label,m in variants.items():
            new=seal_integer(m);args=dict(old_trusted_sha256=sha256(old),trusted_sha256=sha256(new))
            t=perf_counter();delta,full=repair_junction(old,base,new,**args);repair_seconds=perf_counter()-t
            c.write_bytes(new);d.write_bytes(delta)
            t=perf_counter()
            p=subprocess.run([sys.executable,'-B','-m','kvz_repair_verify',str(a),str(b),str(c),str(d),
                              '--old-trust-sha256',sha256(old),'--trust-sha256',sha256(new)],capture_output=True,text=True,check=True)
            check_seconds=perf_counter()-t
            checked=json.loads(p.stdout)
            assert checked['new_proof_sha256']==sha256(full)
            t=perf_counter();cold=solve_junction(new,trusted_sha256=sha256(new));cold_seconds=perf_counter()-t
            fresh=verify_junction(cold,new,trusted_sha256=sha256(new))
            assert (fresh['status'],fresh['winner'])==(checked['status'],checked['winner'])
            results[label]=dict(summary=checked['summary'],status=checked['status'],maximin=checked['winner']['maximin'] if checked['winner'] else None,
                                delta_bytes=len(delta),full_bytes=len(full),cold_bytes=len(cold),
                                repair_seconds=round(repair_seconds,6),independent_check_seconds=round(check_seconds,6),cold_solve_seconds=round(cold_seconds,6))
    return dict(synthetic=True,variables=len(model['variables']),base_bytes=len(base),base_solve_seconds=round(base_seconds,6),cases=results,
                note='Logical proof-work records are not CPU time. Repair checks old and new full proofs; cold solve time excludes a separate verifier process.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    result=json.dumps(audit(),indent=2)+'\n'
    a.output.write_text(result,encoding='utf8')
    print(result)
