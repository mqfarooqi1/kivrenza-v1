import base64
import copy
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
import kivrenza_disclosure as disclosure

ROOT=Path(__file__).resolve().parent
QUESTION='from "data.csv"\nask mean, median, p90 of days by year\nis 2026 below 2025?\n'


class DisclosureTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.csv=self.root/"data.csv"
        shutil.copyfile(ROOT/"reversal.csv",self.csv)
        self.question=self.root/"question.kvz"
        self.question.write_bytes(QUESTION.encode())
        self.series=self.root/"series.kvz"
        shutil.copyfile(ROOT/"expression_history.kvz",self.series)
        self.inputs={"observations":self.csv,"hidden-question":self.question,"hidden-model":self.series}
        self.records=[
            dict(id="hidden-baseline",evidence=kivrenza.export_comparison_evidence(self.question),
                 bindings={"program":"hidden-question","csv":"observations"},depends_on=[]),
            dict(id="sensitivity",evidence=kivrenza.export_evidence(ROOT/"reversal.kvz"),
                 bindings={"csv":"observations"},depends_on=["hidden-baseline"]),
            dict(id="hidden-series",evidence=kivrenza.export_provenance(self.series),
                 bindings={"program":"hidden-model"},depends_on=[]),
        ]
        self.blob=collection.pack(self.records,self.inputs)
        self.key=disclosure.create_commitment(self.blob,self.inputs)
        self.root_hash=json.loads(self.key)["root"]

    def select(self,*ids):
        return disclosure.disclose(self.blob,self.key,list(ids))

    def verify(self,proof,inputs=None,root=None):
        return disclosure.verify_disclosure(proof,{"observations":self.csv} if inputs is None else inputs,
                                            self.root_hash if root is None else root)

    def mutate(self,proof,fn):
        obj=json.loads(proof)
        obj.pop("disclosure_sha256")
        fn(obj)
        return disclosure.disclosure_seal(obj)

    def test_partial_selection_and_privacy(self):
        proof=self.select("sensitivity")
        self.assertEqual(proof,self.select("sensitivity"))
        obj=json.loads(proof)
        self.assertEqual(len(obj["disclosures"]),1)
        row=obj["disclosures"][0]
        self.assertIsNone(row["dependency_opening"])
        self.assertEqual(base64.b64decode(row["content"]["member"]["evidence_base64"]),
                         self.records[1]["evidence"])
        self.assertEqual(len(row["content"]["inputs"]),1)
        for token in (b"hidden-baseline",b"hidden-series",b"hidden-question",b"hidden-model",
                      b"collection_sha256",b"dependency_salt",self.records[0]["evidence"],
                      base64.b64encode(self.records[0]["evidence"]),
                      base64.b64encode(self.records[2]["evidence"])):
            self.assertNotIn(token,proof)
        key=json.loads(self.key)
        for salt in key["salts"]:
            if salt["id"]!="sensitivity":
                self.assertNotIn(salt["leaf_salt"].encode(),proof)
            self.assertNotIn(salt["dependency_salt"].encode(),proof)
        self.question.unlink()
        self.series.unlink()
        r=self.verify(proof)
        self.assertTrue(r["verified"])
        self.assertEqual(r["disclosed_member_count"],1)
        self.assertEqual(r["withheld_member_count"],2)
        self.assertEqual(r["claim_count"],1)
        self.assertFalse(r["complete_disclosure"])
        self.assertIsNone(r["members"][0]["depends_on"])
        self.assertFalse(r["members"][0]["dependency_opened"])

    def test_opened_dependencies_and_complete_disclosure(self):
        proof=self.select("sensitivity","hidden-baseline")
        result=self.verify(proof,{"observations":self.csv,"hidden-question":self.question})
        self.assertEqual([r["id"] for r in result["members"]],["hidden-baseline","sensitivity"])
        self.assertEqual(result["members"][1]["depends_on"],["hidden-baseline"])
        self.assertTrue(result["members"][1]["dependency_opened"])
        self.assertEqual(result["withheld_member_count"],1)
        self.assertNotIn(b"hidden-series",proof)
        complete=self.select("sensitivity","hidden-series","hidden-baseline")
        self.assertEqual(complete,self.select("hidden-series","hidden-baseline","sensitivity"))
        result=self.verify(complete,self.inputs)
        self.assertTrue(result["complete_disclosure"])
        self.assertEqual(result["claim_count"],5)
        self.assertEqual(result["withheld_member_count"],0)
        self.assertTrue(all(r["dependency_opened"] for r in result["members"]))

    def test_root_required_and_randomised_commitments(self):
        key2=disclosure.create_commitment(self.blob,self.inputs)
        root2=json.loads(key2)["root"]
        self.assertNotEqual(self.root_hash,root2)
        proof=self.select("sensitivity")
        with self.assertRaisesRegex(ValueError,"trusted commitment root mismatch"):
            self.verify(proof,root=root2)
        with self.assertRaisesRegex(ValueError,"independently trusted"):
            disclosure.verify_disclosure(proof,{"observations":self.csv},None)
        with self.assertRaisesRegex(ValueError,"trusted disclosure fingerprint"):
            disclosure.verify_disclosure(proof,{"observations":self.csv},self.root_hash,"0"*64)
        proof2=disclosure.disclose(self.blob,key2,["sensitivity"])
        self.assertNotEqual(proof,proof2)
        self.assertTrue(self.verify(proof2,root=root2)["verified"])

    def test_tree_all_sizes_and_proof_positions(self):
        for count in range(1,collection.MAX_MEMBERS+1):
            leaves=[disclosure.hash_parts("test",i.to_bytes(2,"big")) for i in range(count)]
            root,levels=disclosure.tree(leaves)
            for index,leaf in enumerate(leaves):
                proof=disclosure.path_for(levels,index)
                disclosure.check_path(root,count,index,leaf,proof)
                with self.assertRaisesRegex(ValueError,"proof mismatch"):
                    disclosure.check_path(root,count,index,"0"*64,proof)

    def test_forged_merkle_paths_and_claims_rejected_before_replay(self):
        proof=self.select("sensitivity")
        def alter_claim(p):
            member=p["disclosures"][0]["content"]["member"]
            envelope=json.loads(base64.b64decode(member["evidence_base64"]))
            envelope["payload"]["result"]["minimum"]=99
            from kivrenza_verify import canonical
            envelope["sha256"]=disclosure.digest(canonical(envelope["payload"]))
            modified=canonical(envelope)+b"\n"
            member["evidence_base64"]=base64.b64encode(modified).decode()
            member["evidence_sha256"]=disclosure.digest(modified)
        for fn in (
            alter_claim,
            lambda p:p["disclosures"][0].update(leaf_salt="0"*64),
            lambda p:p["disclosures"][0]["siblings"].__setitem__(0,"0"*64),
            lambda p:p["disclosures"][0].update(index=0),
            lambda p:p["disclosures"][0].update(index=True),
            lambda p:p.update(member_count=4),
            lambda p:p["disclosures"][0]["content"]["inputs"][0].update(sha256="0"*64),
            lambda p:p["disclosures"][0]["content"]["member"].update(id="forged"),
            lambda p:p["disclosures"][0]["content"].update(dependency_commitment="0"*64),
            lambda p:p["disclosures"].append(copy.deepcopy(p["disclosures"][0])),
        ):
            with self.subTest(fn=fn),patch.object(collection,"replay",side_effect=AssertionError("no replay")):
                with self.assertRaises(ValueError):
                    self.verify(self.mutate(proof,fn))
        with self.assertRaisesRegex(ValueError,"canonical envelope"):
            self.verify(proof+b" ")

    def test_forged_dependency_opening(self):
        proof=self.select("hidden-baseline","sensitivity")
        inputs={"observations":self.csv,"hidden-question":self.question}
        def forge(p):
            member=next(r for r in p["disclosures"] if r["content"]["member"]["id"]=="sensitivity")
            member["dependency_opening"]["ids"]=[]
        with self.assertRaisesRegex(ValueError,"dependency commitment mismatch"):
            self.verify(self.mutate(proof,forge),inputs)
        single=self.select("sensitivity")
        def fake(p):
            p["disclosures"][0]["dependency_opening"]={"salt":"0"*64,"ids":[]}
        with self.assertRaisesRegex(ValueError,"dependency commitment mismatch"):
            self.verify(self.mutate(single,fake))

    def test_complete_disclosure_cannot_omit_dependency_opening(self):
        proof=self.select("sensitivity","hidden-series","hidden-baseline")
        with self.assertRaisesRegex(ValueError,"complete disclosure requires"):
            self.verify(self.mutate(proof,lambda p:p["disclosures"][0].update(dependency_opening=None)),self.inputs)

    def test_original_inputs_still_required_selected_only(self):
        proof=self.select("sensitivity")
        for bindings in ({},self.inputs):
            with self.assertRaisesRegex(ValueError,"input IDs must match exactly"):
                self.verify(proof,bindings)
        self.csv.write_bytes(self.csv.read_bytes()+b"2026,100\n")
        with self.assertRaisesRegex(ValueError,"member sensitivity failed"):
            self.verify(proof)

    def test_owner_commit_requires_full_replay_and_key_matches(self):
        self.question.write_bytes(self.question.read_bytes()+b"# changed\n")
        with patch.object(disclosure.secrets,"token_hex",side_effect=AssertionError("no salts before replay")):
            with self.assertRaisesRegex(ValueError,"member hidden-baseline failed"):
                disclosure.create_commitment(self.blob,self.inputs)
        self.question.write_bytes(QUESTION.encode())
        obj=json.loads(self.key)
        obj.pop("key_sha256")
        obj["salts"][0]["leaf_salt"]="0"*64
        with self.assertRaisesRegex(ValueError,"commitment root mismatch"):
            disclosure.disclose(self.blob,disclosure.private_seal(obj),["sensitivity"])
        with self.assertRaisesRegex(ValueError,"does not match collection"):
            disclosure.disclose(self.blob,disclosure.private_seal(dict(obj,collection_sha256="0"*64)),["sensitivity"])
        for ids in ([],["unknown"],["sensitivity","sensitivity"]):
            with self.assertRaises(ValueError):
                disclosure.disclose(self.blob,self.key,ids)

    def test_single_member_tree_and_source_bound_disclosure(self):
        records=[self.records[2]]
        inputs={"hidden-model":self.series}
        blob=collection.pack(records,inputs)
        key=disclosure.create_commitment(blob,inputs)
        proof=disclosure.disclose(blob,key,["hidden-series"])
        r=disclosure.verify_disclosure(proof,inputs,json.loads(key)["root"])
        self.assertEqual(r["withheld_member_count"],0)
        self.assertEqual(json.loads(proof)["disclosures"][0]["siblings"],[])
        self.assertTrue(r["program_verified"])

    def test_cli_and_unified_audit_isolated(self):
        original=self.root/"collection.json"
        original.write_bytes(self.blob)
        key=self.root/"key.json"
        proof=self.root/"proof.json"
        for name in ("kivrenza_audit.py","kivrenza_collection.py","kivrenza_disclosure.py","kivrenza_verify.py",
                     "kivrenza_provenance_verify.py","kivrenza_comparison_verify.py"):
            shutil.copyfile(ROOT/name,self.root/name)
        bindings=[item for id,path in self.inputs.items() for item in ("--input",f"{id}={path}")]
        cli=[sys.executable,str(self.root/"kivrenza_disclosure.py")]
        commit=cli+["commit",str(original),str(key),*bindings]
        result=subprocess.run(commit,capture_output=True,text=True,cwd=self.root)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertNotEqual(subprocess.run(commit,capture_output=True).returncode,0)
        root=json.loads(key.read_bytes())["root"]
        select=cli+["select",str(original),str(key),str(proof),"--member","sensitivity"]
        self.assertEqual(subprocess.run(select,capture_output=True).returncode,0)
        self.assertNotEqual(subprocess.run(select,capture_output=True).returncode,0)
        # Only the proof, selected CSV, trusted root and standalone verifier
        # modules are needed; discard the original collection and private key.
        original.unlink()
        key.unlink()
        self.question.unlink()
        self.series.unlink()
        cmd=[sys.executable,"-I","-S","-c",
             "import sys; sys.path.insert(0,sys.argv.pop(1)); import kivrenza_audit; kivrenza_audit.main()",
             str(self.root),str(proof),"--input",f"observations={self.csv}","--root",root,"--json"]
        result=subprocess.run(cmd,capture_output=True,text=True,cwd=self.root)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)["withheld_member_count"],2)
        self.assertEqual(audit.audit(proof.read_bytes(),inputs={"observations":self.csv},root=root),
                         self.verify(proof.read_bytes(),root=root))
        with self.assertRaises(ValueError):
            audit.audit(proof.read_bytes(),inputs={"observations":self.csv})
        with self.assertRaises(ValueError):
            audit.audit(self.records[1]["evidence"],csv_path=self.csv,root=root)


if __name__=="__main__":
    unittest.main()
