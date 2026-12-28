import base64
import copy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import kivrenza
import kivrenza_audit as audit
import kivrenza_collection as collection
import kivrenza_comparison_verify as comparison

ROOT = Path(__file__).resolve().parent
QUESTION = 'from "data.csv"\nask mean, median, p90 of days by year\nis 2026 below 2025?\n'


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.csv = self.root/"data.csv"
        shutil.copyfile(ROOT/"reversal.csv",self.csv)
        self.question = self.root/"question.kvz"
        self.question.write_bytes(QUESTION.encode())
        self.series = self.root/"series.kvz"
        shutil.copyfile(ROOT/"expression_history.kvz",self.series)
        self.inputs = {"observations":self.csv, "question":self.question, "model":self.series}
        self.records = [
            dict(id="baseline", evidence=kivrenza.export_comparison_evidence(self.question),
                 bindings={"program":"question","csv":"observations"},depends_on=[]),
            dict(id="reversal", evidence=kivrenza.export_evidence(ROOT/"reversal.kvz"),
                 bindings={"csv":"observations"},depends_on=["baseline"]),
            dict(id="series", evidence=kivrenza.export_provenance(self.series),
                 bindings={"program":"model"},depends_on=["reversal"]),
        ]

    def pack(self, records=None, inputs=None):
        return collection.pack(self.records if records is None else records,
                               self.inputs if inputs is None else inputs)

    def verify(self, blob, inputs=None):
        return collection.verify_collection(blob,self.inputs if inputs is None else inputs)

    def test_mixed_collection_determinism_and_exact_coverage(self):
        blob = self.pack()
        self.assertEqual(blob,self.pack(list(reversed(self.records))))
        result = self.verify(blob)
        self.assertTrue(result["verified"])
        self.assertEqual(result["member_count"],3)
        self.assertEqual(result["claim_count"],5)
        self.assertFalse(result["program_verified"])
        self.assertEqual([r["id"] for r in result["members"]],["baseline","reversal","series"])
        self.assertEqual([r["audit"]["program_verified"] for r in result["members"]],[True,False,True])
        self.assertEqual(len(result["inputs"]["bindings"]),3)
        self.assertIn({"id":"observations","kind":"csv","sha256":collection.digest(self.csv.read_bytes())},
                      result["inputs"]["bindings"])
        envelope = json.loads(blob)
        self.assertEqual(len(envelope["inputs"]),3)
        for record in self.records:
            entry = next(x for x in envelope["members"] if x["id"]==record["id"])
            self.assertEqual(base64.b64decode(entry["evidence_base64"]),record["evidence"])
        # No machine paths, raw CSV, or full program are embedded.
        for token in (str(self.root).encode(),b"data.csv",self.csv.read_bytes(),self.question.read_bytes()):
            self.assertNotIn(token,blob)

    def test_dag_order_and_validation(self):
        records = copy.deepcopy(self.records)
        records[0]["id"]="z"
        records[1]["id"]="a"
        records[1]["depends_on"]=["z"]
        records[2]["id"]="b"
        records[2]["depends_on"]=["a"]
        results=self.verify(self.pack(records))["members"]
        self.assertEqual([x["id"] for x in results],["z","a","b"])
        for mutate in (
            lambda r:r[0].update(depends_on=["series"]),
            lambda r:r[0].update(depends_on=["missing"]),
            lambda r:r[0].update(depends_on=["baseline"]),
            lambda r:r[1].update(depends_on=["baseline","baseline"]),
            lambda r:r[1].update(id="baseline"),
            lambda r:r[1].update(id="../file"),
            lambda r:r[1].update(bindings={"csv":"question"}),
            lambda r:r[1].update(bindings={"csv":"../source"}),
            lambda r:r[1].update(bindings={"program":"question","csv":"observations"}),
        ):
            records=copy.deepcopy(self.records)
            mutate(records)
            with self.subTest(records=[r["id"] for r in records]),patch.object(audit,"audit",side_effect=AssertionError("no replay")):
                with self.assertRaises(ValueError):
                    self.pack(records)

    def test_exact_input_binding_and_no_embedded_csv(self):
        blob=self.pack()
        for bindings in ({}, dict(self.inputs,unused=self.csv),
                         {k:v for k,v in self.inputs.items() if k!="model"}):
            with patch.object(audit,"audit",side_effect=AssertionError("no replay")):
                with self.assertRaises(ValueError):
                    self.verify(blob,bindings)
        records=copy.deepcopy(self.records)
        records[1]["evidence"]=kivrenza.export_evidence(ROOT/"reversal.kvz",True)
        with self.assertRaisesRegex(ValueError,"embedded CSV"):
            self.pack(records)
        records[1]["evidence"]=blob
        with self.assertRaisesRegex(ValueError,"nested collections"):
            self.pack(records)

    def test_resealed_outer_metadata_and_inner_claims(self):
        blob=self.pack()

        def mutate(fn):
            payload=json.loads(blob)
            payload.pop("collection_sha256")
            fn(payload)
            return collection.seal(payload)

        for fn in (
            lambda p:p["inputs"][0].update(sha256="0"*64),
            lambda p:p["members"][0].update(format="unknown"),
            lambda p:p["members"][0].update(evidence_sha256="0"*64),
            lambda p:p["members"][0].update(evidence_base64="%%%"),
            lambda p:p["members"][0].update(depends_on=["series"]),
            lambda p:p["members"][0].update(extra=True),
            lambda p:p["inputs"].append(dict(p["inputs"][0])),
        ):
            with self.assertRaises(ValueError):
                self.verify(mutate(fn))

        def incorrect_claim(p):
            item=next(x for x in p["members"] if x["id"]=="baseline")
            payload=json.loads(base64.b64decode(item["evidence_base64"]))
            payload.pop("evidence_sha256")
            payload["result"]["answers"]["mean"]["values"]["2026"]="999"
            tampered=comparison.seal(payload)
            item["evidence_base64"]=base64.b64encode(tampered).decode()
            item["evidence_sha256"]=collection.digest(tampered)

        with self.assertRaisesRegex(ValueError,"member baseline failed"):
            self.verify(mutate(incorrect_claim))
        with self.assertRaisesRegex(ValueError,"canonical envelope"):
            self.verify(blob+b" ")
        with self.assertRaisesRegex(ValueError,"trusted collection"):
            collection.verify_collection(blob,self.inputs,"0"*64)

    def test_shared_input_changed_during_replay(self):
        first=self.records[0]
        before=self.csv.read_bytes()
        after=before+b"2026,100\n"
        self.csv.write_bytes(after)
        second=dict(first,id="second",evidence=kivrenza.export_comparison_evidence(self.question),
                    depends_on=["baseline"])
        self.csv.write_bytes(before)
        original=audit.audit
        calls=0

        def switch(*args,**kwargs):
            nonlocal calls
            result=original(*args,**kwargs)
            calls+=1
            if calls==1:
                self.csv.write_bytes(after)
            return result

        with patch.object(audit,"audit",side_effect=switch):
            with self.assertRaisesRegex(ValueError,"shared input fingerprint disagreement: observations"):
                self.pack([first,second],{k:self.inputs[k] for k in ("question","observations")})

    def test_shared_module_snapshot_changed_during_replay(self):
        program=self.root/"imported.kvz"
        mod=self.root/"math.kvz"
        program.write_text('import "math.kvz"\ns = [inc(1),inc(2)]\nshow s at 1\ntrace expressions\n',encoding="utf8")
        old="define inc(x) {\nreturn x + 1\n}\n"
        new=old.replace("+ 1","+ 2")
        mod.write_text(old,encoding="utf8")
        first=dict(id="a", evidence=kivrenza.export_provenance(program),
                   bindings={"program":"model"},depends_on=[])
        mod.write_text(new,encoding="utf8")
        second=dict(id="b", evidence=kivrenza.export_provenance(program),
                    bindings={"program":"model"},depends_on=["a"])
        mod.write_text(old,encoding="utf8")
        one=self.verify(self.pack([first],{"model":program}),{"model":program})
        self.assertEqual(one["inputs"]["bindings"][0]["module_sha256"],{"math.kvz":collection.digest(mod.read_bytes())})
        original=audit.audit
        calls=0

        def switch(*args,**kwargs):
            nonlocal calls
            result=original(*args,**kwargs)
            calls+=1
            if calls==1:
                mod.write_text(new,encoding="utf8")
            return result

        with patch.object(audit,"audit",side_effect=switch):
            with self.assertRaisesRegex(ValueError,"shared input fingerprint disagreement: model"):
                self.pack([first,second],{"model":program})

    def test_missing_stale_or_wrong_files_reject_whole_collection(self):
        blob=self.pack()
        self.question.write_bytes(self.question.read_bytes()+b"# changed\n")
        with self.assertRaisesRegex(ValueError,"member baseline failed"):
            self.verify(blob)
        self.question.write_bytes(QUESTION.encode())
        self.csv.write_bytes(self.csv.read_bytes()+b"2026,1\n")
        with self.assertRaisesRegex(ValueError,"member baseline failed"):
            self.verify(blob)
        shutil.copyfile(ROOT/"reversal.csv",self.csv)
        self.series.unlink()
        with self.assertRaisesRegex(ValueError,"member series failed"):
            self.verify(blob)

    def test_same_input_paths_relocated(self):
        blob=self.pack()
        other=self.root/"relocated"
        other.mkdir()
        new={}
        for id,path in self.inputs.items():
            dest=other/path.name
            shutil.copyfile(path,dest)
            new[id]=dest
        self.assertEqual(self.verify(blob),self.verify(blob,new))

    def test_bounded_and_strict_schema(self):
        with self.assertRaises(ValueError):
            self.pack([])
        with self.assertRaisesRegex(ValueError,"1 to 32"):
            self.pack(self.records*11)
        for blob in (b'{"format":"x","format":"x"}',b'[]',b'{"format":NaN}',b'{}'):
            with self.assertRaises(ValueError):
                self.verify(blob)
        with patch.object(collection,"MAX_MEMBER",15):
            with self.assertRaisesRegex(ValueError,"oversized member"):
                self.pack()
        with patch.object(collection,"MAX_MEMBER_TOTAL",100):
            with self.assertRaisesRegex(ValueError,"total member"):
                self.pack()
        with patch.object(collection,"MAX_COLLECTION",2):
            with self.assertRaisesRegex(ValueError,"size limit"):
                self.pack()

    def test_cli_pack_audit_isolation_and_exclusive_output(self):
        manifest={"members":[]}
        for record in self.records:
            filename=record["id"]+".json"
            (self.root/filename).write_bytes(record["evidence"])
            manifest["members"].append({k:v for k,v in record.items() if k!="evidence"}|{"file":filename})
        (self.root/"manifest.json").write_text(json.dumps(manifest),encoding="utf8")
        for name in ("kivrenza_audit.py","kivrenza_collection.py","kivrenza_verify.py",
                     "kivrenza_provenance_verify.py","kivrenza_comparison_verify.py"):
            shutil.copyfile(ROOT/name,self.root/name)
        bindings=[item for id,path in self.inputs.items() for item in ("--input",f"{id}={path}")]
        out=self.root/"collection.json"
        cmd=[sys.executable,str(self.root/"kivrenza_collection.py"),"pack",str(out),"--manifest",
             str(self.root/"manifest.json"),*bindings]
        result=subprocess.run(cmd,capture_output=True,text=True,cwd=self.root)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(out.read_bytes(),self.pack())
        self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
        cmd=[sys.executable,"-I","-S","-c",
             "import sys; sys.path.insert(0,sys.argv.pop(1)); import kivrenza_audit; kivrenza_audit.main()",
             str(self.root),str(out),*bindings,"--json"]
        result=subprocess.run(cmd,capture_output=True,text=True,cwd=self.root)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout),self.verify(out.read_bytes()))
        self.assertEqual(audit.audit(out.read_bytes(),inputs=self.inputs),self.verify(out.read_bytes()))
        with self.assertRaises(ValueError):
            audit.audit(out.read_bytes(),program=self.question,inputs=self.inputs)
        with self.assertRaises(ValueError):
            audit.audit(self.records[0]["evidence"],inputs=self.inputs)


if __name__=="__main__":
    unittest.main()
