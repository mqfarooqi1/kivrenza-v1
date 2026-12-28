import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from fractions import Fraction

import kivrenza
import kivrenza_audit as audit
import kivrenza_comparison_verify as verifier
from kivrenza_provenance_verify import FORMAT as PROVENANCE
from kivrenza_verify import FORMAT, RETAINED_FORMAT, PEOPLE_FORMAT, PAIRED_FORMAT

ROOT = Path(__file__).resolve().parent
QUESTION = 'from "data.csv"\nask mean, median, p90, sum, min, max, p0, p100 of value by group\nis A below B?\n'
DATA = b"group,value\nA,8\nA,9\nA,11\nA,12\nB,18\nB,22\n"


class ComparisonEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.program = self.root/"question.kvz"
        self.data = self.root/"data.csv"
        self.data.write_bytes(DATA)

    def export(self, source=QUESTION, raw=None):
        self.program.write_bytes(source.encode())
        if raw is not None:
            self.data.write_bytes(raw)
        return kivrenza.export_comparison_evidence(self.program)

    def replay(self, blob):
        return verifier.verify(blob, self.program.read_bytes(), self.data.read_bytes())

    def test_statistics_disagreement_and_exact_percentiles(self):
        blob = self.export()
        result = self.replay(blob)["result"]
        self.assertEqual(result["counts"], {"A": 4, "B": 2})
        self.assertEqual(result["answers"]["mean"]["values"], {"A":"10", "B":"20"})
        self.assertEqual(result["answers"]["p90"]["values"], {"A":"117/10", "B":"108/5"})
        self.assertFalse(result["answers"]["sum"]["holds"])
        self.assertTrue(result["disagreement"])
        self.assertEqual(self.export(), blob)
        self.assertNotIn(b"data.csv", blob)
        self.assertNotIn(b"group,value", blob)

    def test_first_failure_and_initial_false(self):
        result = self.replay(self.export(QUESTION+"try up to 10 more at 40\n"))["result"]["answers"]
        self.assertEqual(result["mean"]["minimum"], 2)
        self.assertEqual(result["mean"]["outcome"], "tie")
        self.assertEqual(result["median"]["minimum"], 4)
        self.assertEqual(result["p90"]["minimum"], 1)
        self.assertEqual(result["sum"]["minimum"], 0)
        self.assertNotIn("outcome", result["sum"])
        self.assertIsNone(result["min"]["minimum"])
        zero = self.replay(self.export(QUESTION+"try up to 0 more at 40\n"))["result"]["answers"]
        self.assertIsNone(zero["mean"]["minimum"])

    def test_randomized_independent_reference(self):
        rng = random.Random(57)
        stats = ["mean", "median", "sum", "min", "max", "p0", "p1", "p25", "p90", "p100"]
        for _ in range(125):
            a = [rng.randint(-10, 10) for _ in range(rng.randint(1, 8))]
            b = [rng.randint(-10, 10) for _ in range(rng.randint(1, 7))]
            inserted = rng.randint(-12,12)
            direction = rng.choice(["below","above"])
            op = (lambda x,y: x<y) if direction=="below" else (lambda x,y: x>y)
            source = 'from "data.csv"\nask '+", ".join(stats)+' of value by group\nis A '+direction+' B?\ntry up to 8 more at '+str(inserted)
            raw = ("group,value\n"+"".join(f"A,{x}\n" for x in a)+"".join(f"B,{x}\n" for x in b)).encode()
            answers = self.replay(self.export(source, raw))["result"]["answers"]

            def naive(items, stat):
                values = sorted(Fraction(x) for x in items)
                if stat=="sum":
                    return sum(values)
                if stat=="mean":
                    return sum(values)/len(values)
                q = {"median":50, "min":0, "max":100}.get(stat)
                if q is None: q=int(stat[1:])
                rank, rest = divmod(q*(len(values)-1),100)
                return values[rank] if not rest else values[rank]+Fraction(rest,100)*(values[rank+1]-values[rank])

            for stat, item in answers.items():
                y = naive(b,stat)
                self.assertEqual(item["values"], {"A":str(naive(a,stat)), "B":str(y)})
                expected = next((k for k in range(9) if not op(naive(a+[inserted]*k,stat),y)),None)
                self.assertEqual(item["minimum"], expected)

    def test_trials_decimal_and_quoted_labels(self):
        p = 'from "data.csv" # local input\nask mean, p25 of value by group\nis "New # cohort" above "Old cohort"?\ntry up to 10 more at -0.125\n'
        raw = b'group,value\nNew # cohort,0.125\nNew # cohort,0.250\nOld cohort,0.1\n'
        result = self.replay(self.export(p,raw))
        self.assertEqual(result["comparison"]["trial"]["value"], "-1/8")
        self.assertEqual(result["result"]["answers"]["mean"]["values"]["New # cohort"], "3/16")

    def test_resealed_forgery_and_changed_inputs(self):
        blob = self.export(QUESTION+"try up to 10 more at 40\n")
        for mutate in (
            lambda p: p["result"]["answers"]["mean"].update(minimum=1),
            lambda p: p["result"]["answers"]["p90"]["values"].update(A="0"),
            lambda p: p["result"]["counts"].update(A=True),
            lambda p: p["comparison"].update(operator=">"),
            lambda p: p["result"]["answers"].pop("max"),
        ):
            payload = json.loads(blob)
            payload.pop("evidence_sha256")
            mutate(payload)
            with self.assertRaisesRegex(ValueError,"mismatch"):
                self.replay(verifier.seal(payload))
        with self.assertRaisesRegex(ValueError,"mismatch"):
            self.replay(blob+b" ")
        self.program.write_bytes(self.program.read_bytes()+b"# changed\n")
        with self.assertRaisesRegex(ValueError,"mismatch"):
            self.replay(blob)
        self.program.write_bytes((QUESTION+"try up to 10 more at 40\n").encode())
        self.data.write_bytes(DATA+b"X,0\n")
        with self.assertRaisesRegex(ValueError,"mismatch"):
            self.replay(blob)

    def test_unsupported_and_bounded_before_interpreter(self):
        for source in (
            QUESTION+"within site\n",
            QUESTION+"try up to 5001 more at 0\n",
            QUESTION.replace("data.csv","../outside.csv"),
            QUESTION.replace("mean, median","mean, mean"),
            QUESTION.replace("mean, median","mean, p101"),
        ):
            with self.subTest(source=source), patch.object(kivrenza,"_execute",side_effect=AssertionError("not supported")):
                with self.assertRaises(ValueError):
                    self.export(source)
        with patch.object(kivrenza,"_execute",side_effect=AssertionError("invalid CSV")):
            for raw in (b"group,value\nA,1e3\nB,2\n", b"group,value\nA,1\nA,2\n",
                        b"group,value\nA,1,3\nB,2\n", b"group,group,value\nA,A,1\nB,B,2\n"):
                with self.assertRaises(ValueError):
                    self.export(QUESTION,raw)

    def test_disagreeing_interpreter_rejected(self):
        self.export()
        report = kivrenza.run(self.program)
        report["answers"]["mean"]["values"]["A"] = "999"
        with patch.object(kivrenza,"_execute",return_value=report):
            with self.assertRaisesRegex(ValueError,"independent comparison"):
                self.export()

    def test_unified_source_bound_and_legacy_formats(self):
        blob = self.export(QUESTION+"try up to 10 more at 40\n")
        result = audit.audit(blob, program=self.program, csv_path=self.data)
        self.assertEqual(result["evidence_format"],verifier.FORMAT)
        self.assertEqual(result["claim_count"],8)
        self.assertTrue(result["program_verified"])
        self.assertIn("first insertion failure within the declared budget",result["coverage"])
        for name, fmt in (("reversal",FORMAT),("retain",RETAINED_FORMAT),
                          ("people",PEOPLE_FORMAT),("paired",PAIRED_FORMAT)):
            legacy = kivrenza.export_evidence(ROOT/(name+".kvz"))
            csv_path = ROOT/{"reversal":"reversal.csv","retain":"threshold.csv","people":"visits.csv","paired":"paired.csv"}[name]
            result = audit.audit(legacy, csv_path=csv_path)
            self.assertEqual(result["evidence_format"],fmt)
            self.assertFalse(result["program_verified"])
        embedded = kivrenza.export_evidence(ROOT/"reversal.kvz",True)
        self.assertFalse(audit.audit(embedded)["program_verified"])
        program = ROOT/"expression_history.kvz"
        evidence = kivrenza.export_provenance(program)
        result = audit.audit(evidence, program=program)
        self.assertEqual(result["evidence_format"],PROVENANCE)
        self.assertTrue(result["program_verified"])

    def test_unified_fails_closed(self):
        blob = self.export()
        for kwargs in ({}, {"program":self.program}, {"csv_path":self.data},
                       {"program":self.program,"csv_path":self.data,"expected_hash":"0"*64}):
            with self.assertRaises(ValueError):
                audit.audit(blob,**kwargs)
        for invalid in (b'{"format":"unknown"}',b'{"format":"x","format":"x"}',b'[]',
                        b'{"format":1}', b'{"payload": []}'):
            with self.assertRaises(ValueError):
                audit.audit(invalid)
        legacy = kivrenza.export_evidence(ROOT/"reversal.kvz")
        with self.assertRaisesRegex(ValueError,"does not verify program"):
            audit.audit(legacy,program=self.program,csv_path=ROOT/"reversal.csv")

    def test_isolated_cli_no_overwrite(self):
        blob = self.export()
        evidence = self.root/"evidence.json"
        evidence.write_bytes(blob)
        for name in ("kivrenza_audit.py","kivrenza_verify.py","kivrenza_provenance_verify.py","kivrenza_comparison_verify.py"):
            shutil.copyfile(ROOT/name,self.root/name)
        # Isolated interpreter excludes site packages; explicitly add only
        # the directory of the copied trusted replay modules.
        run = subprocess.run([sys.executable,"-I","-S","-c",
                    "import sys; sys.path.insert(0,sys.argv.pop(1)); import kivrenza_audit; kivrenza_audit.main()",
                    str(self.root), str(evidence),"--program",str(self.program),"--csv",str(self.data),"--json"],
                    capture_output=True,text=True,cwd=self.root)
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertTrue(json.loads(run.stdout)["verified"])
        cmd = [sys.executable,str(ROOT/"kivrenza.py"),str(self.program),"--comparison-evidence",str(evidence)]
        self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
        self.assertEqual(evidence.read_bytes(),blob)


if __name__=="__main__":
    unittest.main()
