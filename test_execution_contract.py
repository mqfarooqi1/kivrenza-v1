import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from kivrenza import run
from kvz_capabilities import grant,sha256,canonical
from kvz_execution_contract import (seal_contract,compose,run_contract,
    verify_contract_receipt,approved_contract,check_postconditions,ContractDenied)

LIMITS=dict(timeout_ms=10000,max_work=1000,max_report_bytes=100000)


def fixture(program,*aliases):
    source=Path(program).read_bytes()
    files={name:Path(name).read_bytes() for name in aliases}
    return source,files,grant(source,files)


def csv_rule(alias="appointments.csv",columns=None,**options):
    return dict(id="schema",kind="csv",alias=alias,
                columns=columns or {"year":"integer","days":"decimal"},
                allow_extra=False,min_rows=6,max_rows=6,unique=[]) | options


def spec(pre=(),post=(),limits=None):
    return dict(limits=LIMITS.copy() if limits is None else limits,
                requires=list(pre),ensures=list(post))


def ensure(id,path,op,value=None):
    rule=dict(id=id,path=path,op=op)
    if op!="exists": rule["value"]=value
    return rule


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.source,self.files,self.manifest=fixture("ask.kvz","appointments.csv")
    def execute(self,specification):
        c=seal_contract(self.manifest,specification)
        return c,run_contract(self.source,self.files,self.manifest,c,trusted_sha256=sha256(c))
    def rejected(self,result,stage,code,rule):
        self.assertEqual((result["status"],result["reason"],result["contract_stage"],
                          result["denial"],result["rule"]),
                         ("rejected","contract_denied",stage,code,rule),result)
        for key in ("report","contract_receipt","capability_receipt"):
            self.assertNotIn(key,result)
    def test_exact_report_and_receipt(self):
        c,out=self.execute(spec([csv_rule()],[
            ensure("mean","/answers/mean/values/2026","eq","10"),
            ensure("fraction","/answers/p90/values/2026","gt","11"),
            ensure("boolean","/answers/mean/holds","eq",True),
            ensure("count","/counts/2026","ge","4"),
            ensure("size","/answers","size_le",3)]))
        self.assertEqual(out["status"],"completed",out)
        self.assertEqual(out["report"],run("ask.kvz"))
        self.assertTrue(verify_contract_receipt(out["contract_receipt"],c,self.manifest,
                        self.source,self.files,out["report"],out["capability_receipt"],sha256(c)))
        self.assertEqual(out["contract_receipt"]["preconditions"],["schema"])
        self.assertEqual(out["contract_receipt"]["postconditions"],["boolean","count","fraction","mean","size"])
    def test_preflight_fail_before_process(self):
        for rule,code in (
            (csv_rule(min_rows=7,max_rows=8),"row_count"),
            (csv_rule(columns={"year":"integer","days":"date"}),"column_type"),
            (csv_rule(unique=[["year"]]),"unique_key"),
            (csv_rule(columns={"year":"integer"}),"extra_columns"),
            (csv_rule(columns={"year":"integer","absent":"text"}),"required_column_missing")):
            with self.subTest(code=code),patch("kvz_guard.subprocess.Popen") as spawn:
                _,out=self.execute(spec([rule]))
                self.rejected(out,"preflight",code,"schema")
                spawn.assert_not_called()
    def test_postcondition_failure_no_report(self):
        for rule,code in (
            (ensure("no","/answers/mean/holds","eq",False),"postcondition_failed"),
            (ensure("no","/answers/mean/holds","eq",1),"postcondition_failed"),
            (ensure("no","/missing","exists"),"output_path_missing"),
            (ensure("no","/answers/mean/holds","ge",0),"nonexact_number"),
            (ensure("no","/answers/p90/values/2026","lt","57/5"),"postcondition_failed")):
            with self.subTest(code=code):
                _,out=self.execute(spec(post=[rule]))
                self.rejected(out,"postcondition",code,"no")
    def test_relational_contract(self):
        s,f,m=fixture("orders.kvz","orders.csv","customers.csv")
        pre=[csv_rule("orders.csv",{"customer_id":"nonempty","revenue":"decimal","cost":"decimal"},
                      id="orders",min_rows=4,max_rows=4),
             csv_rule("customers.csv",{"customer_id":"nonempty","country":"nonempty"},
                      id="dimension",min_rows=4,max_rows=4,unique=[["customer_id"]]),
             dict(id="reference",kind="foreign_key",source="orders.csv",source_columns=["customer_id"],
                  target="customers.csv",target_columns=["customer_id"])]
        policy=spec(pre,[ensure("total","/pipeline/rows/1/values/total","ge",180)],
                    dict(LIMITS,max_work=None))
        c=seal_contract(m,policy)
        result=run_contract(s,f,m,c,trusted_sha256=sha256(c))
        self.assertEqual(result["report"],run("orders.kvz"))
        # Explicitly approve changed data in a new manifest: the relationship,
        # not the stale hash, must reject the orphaned key.
        f=dict(f,**{"orders.csv":f["orders.csv"].replace(b"003,",b"999,")})
        m=grant(s,f);c=seal_contract(m,policy)
        self.rejected(run_contract(s,f,m,c,trusted_sha256=sha256(c)),"preflight","foreign_key","reference")
    def test_compose_associative_commutative_idempotent(self):
        a=seal_contract(self.manifest,spec([csv_rule()],limits=dict(LIMITS,max_work=None)))
        b=seal_contract(self.manifest,spec(post=[ensure("mean","/answers/mean/holds","eq",True)],
                                         limits=dict(LIMITS,timeout_ms=7000,max_work=100)))
        c=seal_contract(self.manifest,spec(post=[ensure("count","/counts/2026","ge",4)],
                                         limits=dict(LIMITS,max_report_bytes=20000)))
        ab=compose(self.manifest,[a,b])
        self.assertEqual(ab,compose(self.manifest,[b,a,a]))
        abc=compose(self.manifest,[a,b,c])
        self.assertEqual(abc,compose(self.manifest,[ab,c]))
        self.assertEqual(json.loads(abc)["limits"],dict(timeout_ms=7000,max_work=100,max_report_bytes=20000))
        result=run_contract(self.source,self.files,self.manifest,abc,trusted_sha256=sha256(abc))
        self.assertEqual(result["status"],"completed",result)
        conflict=seal_contract(self.manifest,spec(post=[ensure("mean","/answers/mean/holds","eq",False)]))
        with self.assertRaisesRegex(ContractDenied,"conflicting_rule_id"):
            compose(self.manifest,[b,conflict])
    def test_budget_and_cancel(self):
        c,out=self.execute(spec(limits=dict(LIMITS,max_work=0)))
        self.assertEqual((out["status"],out["reason"]),("interrupted","work_limit"))
        self.assertNotIn("report",out);self.assertNotIn("contract_receipt",out)
        c=seal_contract(self.manifest,spec([csv_rule()]))
        event=threading.Event();event.set()
        with patch("kvz_guard.subprocess.Popen") as spawn:
            out=run_contract(self.source,self.files,self.manifest,c,trusted_sha256=sha256(c),cancel_event=event)
            self.assertEqual((out["status"],out["reason"]),("interrupted","cancelled"))
            spawn.assert_not_called()
    def test_authority_and_unapproved_input(self):
        c=seal_contract(self.manifest,spec([csv_rule()]))
        with self.assertRaisesRegex(ContractDenied,"contract_hash_mismatch"):
            run_contract(self.source,self.files,self.manifest,c,trusted_sha256="0"*64)
        with self.assertRaisesRegex(ContractDenied,"ungranted_contract_input"):
            seal_contract(self.manifest,spec([csv_rule("private.csv")]))
        with self.assertRaisesRegex(ContractDenied,"noncanonical_contract"):
            approved_contract(c+b"\n",sha256(c+b"\n"),self.manifest)
        changed=dict(self.files,**{"appointments.csv":self.files["appointments.csv"]+b"x"})
        result=run_contract(self.source,changed,self.manifest,c,trusted_sha256=sha256(c))
        self.assertEqual((result["reason"],result["denial"]),("capability_denied","manifest_input_mismatch"))
        self.assertNotIn("report",result)
    def test_receipt_tamper_and_strict_pointer(self):
        c,out=self.execute(spec(post=[ensure("exact","/answers/p90/values/2026","eq","57/5")]))
        bad=dict(out["contract_receipt"],postconditions=[])
        with self.assertRaisesRegex(ContractDenied,"contract_receipt_mismatch"):
            verify_contract_receipt(bad,c,self.manifest,self.source,self.files,out["report"],
                                    out["capability_receipt"],sha256(c))
        self.assertEqual(check_postconditions({"ensures":[ensure("foo","/a~1b/~0/0","eq",None)]},
                                              {"a/b":{"~":[None]}}),["foo"])
        for ptr in ("/bad~2","not-pointer","/a~"):
            with self.assertRaises(ContractDenied):
                seal_contract(self.manifest,spec(post=[ensure("bad",ptr,"exists")]))
        with self.assertRaisesRegex(ContractDenied,"output_path_missing"):
            check_postconditions({"ensures":[ensure("bad","/x/00","exists")]},{"x":[1]})
    def test_malformed_contract_and_exact_numeric(self):
        for v in (True,1.5,"1/0","1e3","nan"):
            with self.assertRaises(ContractDenied):
                seal_contract(self.manifest,spec(post=[ensure("x","/counts/2026","ge",v)]))
        with self.assertRaises(ContractDenied):
            seal_contract(self.manifest,spec(limits=dict(LIMITS,timeout_ms=True)))
        with self.assertRaisesRegex(ContractDenied,"nonexact_number"):
            check_postconditions({"ensures":[ensure("x","/a","ge",1)]},{"a":1.5})
    def test_csv_and_composite_key_edge_cases(self):
        from kvz_execution_contract import check_preconditions
        joined=dict(id="fk",kind="foreign_key",source="orders.csv",source_columns=["a","b"],
                    target="customers.csv",target_columns=["x","y"])
        tables={"orders.csv":b"a,b\n01,AU\n02,NZ\n",
                "customers.csv":b"x,y\n01,AU\n02,NZ\n"}
        self.assertEqual(check_preconditions({"requires":[joined]},tables),["fk"])
        tables["customers.csv"]=b"x,y\n1,AU\n02,NZ\n"
        with self.assertRaisesRegex(ContractDenied,"foreign_key"):
            check_preconditions({"requires":[joined]},tables)
        rule=csv_rule(columns={"year":"integer","days":"date"},min_rows=1,max_rows=2)
        for bad,code in ((b"year,days\n2026,2026-02-30\n","column_type"),
                         (b"year,days\n2026,2026-01-01,extra\n","malformed_csv_row"),
                         (b"year,year\n2026,2026\n","invalid_csv_header")):
            with self.assertRaisesRegex(ContractDenied,code):
                check_preconditions({"requires":[rule]},{"appointments.csv":bad})
        self.assertEqual(check_preconditions({"requires":[rule]},
                         {"appointments.csv":b"year,days\n2026,2026-02-28\n"}),["schema"])

    def test_cli_seal_run_exclusive(self):
        with TemporaryDirectory() as t:
            root=Path(t);manifest=root/"manifest.json";manifest.write_bytes(self.manifest)
            contract=root/"contract.json";policy=root/"spec.json";policy.write_bytes(canonical(spec([csv_rule()])))
            cmd=[sys.executable,"-B","kvz_execution_contract.py"]
            flags=["seal",str(policy),"--manifest",str(manifest),"--out",str(contract)]
            out=subprocess.run(cmd+flags,capture_output=True,text=True)
            self.assertEqual(out.returncode,0,out.stderr)
            fingerprint=json.loads(out.stdout)["contract_sha256"]
            result=subprocess.run(cmd+["run","ask.kvz","--bind","appointments.csv=appointments.csv",
                                      "--manifest",str(manifest),"--contract",str(contract),
                                      "--trust-sha256",fingerprint],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"],"completed")
            self.assertEqual(subprocess.run(cmd+flags,capture_output=True).returncode,2)


if __name__=="__main__":
    unittest.main()
