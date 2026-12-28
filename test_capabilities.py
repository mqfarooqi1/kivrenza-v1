"""Capability approvals, transitive input dependencies and adversarial denials."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest
from unittest.mock import patch
import threading

from kivrenza import run, _execute
from kvz_capabilities import (
    grant, run_capability, verify_receipt, sha256, canonical, CapabilityDenied,
    _prepare, MAX_CSV, MAX_ASSETS, MANIFEST, RECEIPT
)


def fixture(program, *aliases):
    return Path(program).read_bytes(), {name:Path(name).read_bytes() for name in aliases}


class CapabilityTests(unittest.TestCase):
    def denied(self, code, operation):
        with self.assertRaises(CapabilityDenied) as failure:
            operation()
        self.assertEqual(failure.exception.code,code)

    def permitted(self, program, *aliases, **limits):
        source,files=fixture(program,*aliases)
        manifest=grant(source,files)
        result=run_capability(source,files,manifest,trusted_sha256=sha256(manifest),**limits)
        self.assertEqual(result["status"],"completed",result)
        self.assertEqual(result["report"],run(program,workers=1))
        self.assertTrue(verify_receipt(result["capability_receipt"],manifest,result["report"],sha256(manifest)))
        self.assertEqual({x["alias"] for x in result["capability_receipt"]["reads"]},set(aliases))
        return manifest,result

    def rejected(self, result, code):
        self.assertEqual((result["status"],result["reason"],result["denial"]),
                         ("rejected","capability_denied",code),result)
        self.assertNotIn("report",result)
        self.assertNotIn("capability_receipt",result)

    def test_deterministic_exact_grants(self):
        s,f=fixture("orders.kvz","orders.csv","customers.csv")
        m=grant(s,f)
        self.assertEqual(m,grant(s,dict(reversed(list(f.items())))))
        o=json.loads(m)
        self.assertEqual(o["schema"],MANIFEST)
        self.assertEqual(o["program"],dict(bytes=len(s),sha256=sha256(s)))
        self.assertEqual([g["alias"] for g in o["inputs"]],["customers.csv","orders.csv"])
        self.assertEqual(o["dependencies"],[
            dict(origin="$program",operation="read_csv",alias="customers.csv"),
            dict(origin="$program",operation="read_csv",alias="orders.csv")])
        self.permitted("orders.kvz","orders.csv","customers.csv")

    def test_comparison_and_guard_budget(self):
        manifest,result=self.permitted("ask.kvz","appointments.csv",max_work=1000)
        receipt=result["capability_receipt"]
        self.assertEqual(receipt["schema"],RECEIPT)
        self.assertEqual(receipt["reads"][0]["reads"],1)
        self.assertEqual(receipt["report_sha256"],sha256(canonical(result["report"])))
        s,f=fixture("ask.kvz","appointments.csv")
        stopped=run_capability(s,f,manifest,trusted_sha256=sha256(manifest),max_work=0)
        self.assertEqual((stopped["status"],stopped["reason"]),("interrupted","work_limit"))
        self.assertNotIn("report",stopped)
        self.assertNotIn("capability_receipt",stopped)

    def test_other_execution_families(self):
        for program,aliases in (("within.kvz",("clinics.csv",)),("explore.kvz",("service.csv",)),
                ("demo.kvz",("appointments.csv",)),("effect.kvz",("routing.csv",)),
                ("paired.kvz",("paired.csv",)),("reversal.kvz",("reversal.csv",)),
                ("rows.kvz",("appointments.csv",)),("worlds.kvz",()),
                ("growth.kvz",())):
            with self.subTest(program=program):
                self.permitted(program,*aliases)

    def test_transitive_module_and_purity(self):
        manifest,result=self.permitted("coverage.kvz","rates.kvz","ratios.kvz")
        graph=json.loads(manifest)["dependencies"]
        self.assertEqual(graph,[dict(origin="$program",operation="import_module",alias="rates.kvz"),
                                dict(origin="rates.kvz",operation="import_module",alias="ratios.kvz")])
        self.assertEqual({x["reads"] for x in result["capability_receipt"]["reads"]},{1})
        s,f=fixture("coverage.kvz","rates.kvz","ratios.kvz")
        self.denied("missing_grant",lambda:grant(s,{"rates.kvz":f["rates.kvz"]}))
        bad=dict(f, **{"rates.kvz":b'import "ratios.kvz"\nreveal "bad"\n'})
        self.denied("impure_module",lambda:grant(s,bad))
        cycle={"rates.kvz":b'import "ratios.kvz"\n',"ratios.kvz":b'import "rates.kvz"\n'}
        self.denied("module_cycle",lambda:grant(s,cycle))

    def test_shared_module_graph(self):
        s=b'import "left.kvz"\nimport "right.kvz"\nreveal left(1)+right(1)\n'
        f={"left.kvz":b'import "common.kvz"\ndefine left(x) {\nreturn twice(x)\n}\n',
           "right.kvz":b'import "common.kvz"\ndefine right(x) {\nreturn twice(x)+1\n}\n',
           "common.kvz":b'define twice(x) {\nreturn x*2\n}\n'}
        m=grant(s,f)
        o=run_capability(s,f,m,trusted_sha256=sha256(m))
        self.assertEqual(o["status"],"completed",o)
        self.assertEqual(len(json.loads(m)["dependencies"]),4)
        self.assertEqual({x["alias"]:x["reads"] for x in o["capability_receipt"]["reads"]},
                         {"common.kvz":1,"left.kvz":1,"right.kvz":1})

    def test_multiple_reads_same_snapshot(self):
        s,f=fixture("impact.kvz","typed.csv")
        manifest,result=self.permitted("impact.kvz","typed.csv")
        self.assertGreaterEqual(result["capability_receipt"]["reads"][0]["reads"],2)
        original,namespace=_prepare(s,f,manifest,sha256(manifest))
        f["typed.csv"]=b"modified"
        with patch("pathlib.Path.open",side_effect=AssertionError("ambient file access")):
            actual=_execute(original,namespace,1)
        self.assertEqual(actual,result["report"])
        self.denied("runtime_denied",lambda:(namespace/"not-granted.csv").read_bytes())
        self.denied("runtime_denied",lambda:namespace.read("../typed.csv"))

    def test_no_ambient_grants_and_unsafe_paths(self):
        s,f=fixture("ask.kvz","appointments.csv")
        self.denied("missing_grant",lambda:grant(s,{}))
        self.denied("unused_grant",lambda:grant(s,dict(f,**{"unrelated.csv":b"private"})))
        for name in ("../appointments.csv","C:/appointments.csv","C:appointments.csv",
                     "//server/share/x.csv","a\\b.csv","NUL.csv","COM1.log.csv",
                     "appointments.csv:stream","./appointments.csv","a .csv","\u212a.csv"):
            with self.subTest(name=name):
                altered=s.replace(b"appointments.csv",name.encode())
                self.denied("unsafe_alias",lambda:grant(altered,{}))
        self.denied("alias_collision",lambda:grant(s,dict(f,**{"Appointments.csv":b"x"})))
        parquet=s.replace(b"appointments.csv",b"appointments.parquet")
        self.denied("unsafe_alias",lambda:grant(parquet,{}))

    def test_bounds(self):
        s,f=fixture("ask.kvz","appointments.csv")
        self.denied("asset_size_limit",lambda:grant(s,{"appointments.csv":b"x"*(MAX_CSV+1)}))
        self.denied("asset_limit",lambda:grant(s,{f"file{i}.csv":b"x" for i in range(MAX_ASSETS+1)}))
        self.denied("source_limit",lambda:grant(b"",f))

    def test_approval_source_input_and_graph_tampering(self):
        s,f=fixture("ask.kvz","appointments.csv")
        m=grant(s,f)
        self.rejected(run_capability(s,f,m,trusted_sha256="0"*64),"approval_hash_mismatch")
        self.rejected(run_capability(s+b"\n# changed",f,m,trusted_sha256=sha256(m)),
                      "manifest_input_mismatch")
        modified=dict(f,**{"appointments.csv":f["appointments.csv"]+b"\n"})
        with patch("kvz_guard.subprocess.Popen") as spawn:
            self.rejected(run_capability(s,modified,m,trusted_sha256=sha256(m)),"manifest_input_mismatch")
            spawn.assert_not_called()
        self.rejected(run_capability(s,{},m,trusted_sha256=sha256(m)),"missing_grant")
        self.rejected(run_capability(s,dict(f,**{"private.csv":b"secret"}),m,trusted_sha256=sha256(m)),
                      "unused_grant")
        obj=json.loads(m);obj["dependencies"]=[]
        forged=canonical(obj)
        self.rejected(run_capability(s,f,forged,trusted_sha256=sha256(forged)),"invalid_manifest")
        # Well-shaped and reachable but false edge: only re-parsing exact
        # module bytes in the worker can expose the incorrect dependency.
        ms,mf=fixture("coverage.kvz","rates.kvz","ratios.kvz")
        altered=json.loads(grant(ms,mf))
        altered["dependencies"][1]["origin"]="$program"
        forged_graph=canonical(altered)
        self.rejected(run_capability(ms,mf,forged_graph,trusted_sha256=sha256(forged_graph)),
                      "manifest_input_mismatch")
        noncanonical=m+b"\n"
        self.rejected(run_capability(s,f,noncanonical,trusted_sha256=sha256(noncanonical)),
                      "noncanonical_manifest")
        duplicate=m.replace(b'"schema":',b'"schema":"fake","schema":')
        self.rejected(run_capability(s,f,duplicate,trusted_sha256=sha256(duplicate)),"duplicate_json_key")

    def test_malformed_approved_manifest_rejected(self):
        s,f=fixture("ask.kvz","appointments.csv")
        obj=json.loads(grant(s,f))
        obj["inputs"][0]["bytes"]=True
        bad=canonical(obj)
        self.rejected(run_capability(s,f,bad,trusted_sha256=sha256(bad)),"invalid_manifest")

    def test_receipt_integrity_not_attestation(self):
        m,result=self.permitted("ask.kvz","appointments.csv")
        receipt,report=result["capability_receipt"],result["report"]
        self.denied("receipt_hash_mismatch",lambda:verify_receipt(receipt,m,dict(report,counts={}),sha256(m)))
        self.denied("invalid_receipt",lambda:verify_receipt(dict(receipt,manifest_sha256="0"*64),
                                                            m,report,sha256(m)))
        bad=dict(receipt,reads=[dict(receipt["reads"][0],reads=0)])
        self.denied("receipt_read_mismatch",lambda:verify_receipt(bad,m,report,sha256(m)))

    def test_cancel_and_report_limit_no_receipt(self):
        s,f=fixture("ask.kvz","appointments.csv")
        m=grant(s,f)
        event=threading.Event();event.set()
        for opts,reason in ((dict(cancel_event=event),"cancelled"),(dict(max_report_bytes=1),"report_limit")):
            out=run_capability(s,f,m,trusted_sha256=sha256(m),**opts)
            self.assertEqual((out["status"],out["reason"]),("interrupted",reason))
            self.assertNotIn("capability_receipt",out)
            self.assertNotIn("report",out)

    def test_cli_explicit_binding_and_exclusive_manifest(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            p=root/"program.kvz";s,f=fixture("ask.kvz","appointments.csv");p.write_bytes(s)
            # Alias is deliberately not the filesystem filename.
            data=root/"selected.csv";data.write_bytes(f["appointments.csv"])
            (root/"appointments.csv").write_bytes(b"ambient,not,used\n")
            mf=root/"approved.json"
            cmd=[sys.executable,"-B","kvz_capabilities.py"]
            bind=["--bind",f"appointments.csv={data}","--manifest",str(mf)]
            approved=subprocess.run(cmd+["grant",str(p)]+bind,capture_output=True,text=True)
            self.assertEqual(approved.returncode,0,approved.stderr)
            fingerprint=json.loads(approved.stdout)["manifest_sha256"]
            self.assertEqual(fingerprint,sha256(mf.read_bytes()))
            out=subprocess.run(cmd+["run",str(p)]+bind+["--trust-sha256",fingerprint],
                               capture_output=True,text=True)
            self.assertEqual(out.returncode,0,out.stderr)
            self.assertEqual(json.loads(out.stdout)["report"],run("ask.kvz"))
            omitted=subprocess.run(cmd+["run",str(p),"--manifest",str(mf),"--trust-sha256",fingerprint],
                                   capture_output=True,text=True)
            self.assertEqual(omitted.returncode,2)
            self.rejected(json.loads(omitted.stdout),"missing_grant")
            repeat=subprocess.run(cmd+["grant",str(p)]+bind,capture_output=True,text=True)
            self.assertEqual(repeat.returncode,2)
            self.assertEqual(fingerprint,sha256(mf.read_bytes()))


if __name__=="__main__":
    unittest.main()
