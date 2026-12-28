import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread
import unittest
from unittest.mock import patch

import kivrenza
import kivrenza_audit as audit
import kivrenza_evidence as evidence
import kivrenza_provenance_verify as provenance
from kivrenza_play import GALLERY, Handler, evidence_action

ROOT=Path(__file__).resolve().parent
CASES=(
    ("reversal.kvz","reversal.csv",kivrenza.export_evidence),
    ("retain.kvz","threshold.csv",kivrenza.export_evidence),
    ("people.kvz","visits.csv",kivrenza.export_evidence),
    ("paired.kvz","paired.csv",kivrenza.export_evidence),
    ("ask.kvz","appointments.csv",kivrenza.export_comparison_evidence),
    ("expression_history.kvz",None,kivrenza.export_provenance),
)


class PortableEvidenceTests(unittest.TestCase):
    def test_all_six_legacy_byte_parity_and_audit(self):
        formats=set()
        for program,csv,older in CASES:
            with self.subTest(program=program):
                path=ROOT/program
                files={csv:(ROOT/csv).read_bytes()} if csv else {}
                blob=evidence.export(path)
                self.assertEqual(blob,older(path))
                self.assertEqual(blob,evidence.export_bytes(path.read_bytes(),files))
                memory=evidence.verify_bytes(blob,path.read_bytes(),files)
                disk=audit.audit(blob,program=path if csv is None or program=="ask.kvz" else None,
                                 csv_path=ROOT/csv if csv else None)
                self.assertEqual(memory,disk)
                formats.add(memory["evidence_format"])
        self.assertEqual(len(formats),6)

    def test_portable_cli_exclusive_output_and_compatibility(self):
        with TemporaryDirectory() as d:
            output=Path(d)/"proof file.json"
            cmd=[sys.executable,str(ROOT/"kivrenza.py"),str(ROOT/"ask.kvz"),
                 "--portable-evidence",str(output)]
            run=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertEqual(output.read_bytes(),evidence.export(ROOT/"ask.kvz"))
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
            self.assertEqual(output.read_bytes(),evidence.export(ROOT/"ask.kvz"))
            run=subprocess.run([sys.executable,str(ROOT/"kivrenza.py"),str(ROOT/"sales.kvz"),
                 "--portable-evidence",str(Path(d)/"unsupported.json")],capture_output=True)
            self.assertNotEqual(run.returncode,0)
            self.assertFalse((Path(d)/"unsupported.json").exists())

    def test_memory_modules_and_independent_replay_no_disk(self):
        source=b'import "m.kvz"\ns = [inc(1),inc(2)]\nshow s at 1\ntrace expressions\n'
        module=b'define inc(x) {\nreturn x + 1\n}\n'
        files={"m.kvz":module}
        with patch.object(Path,"read_bytes",side_effect=AssertionError("no filesystem file bytes")):
            blob=evidence.export_bytes(source,files)
            result=evidence.verify_bytes(blob,source,files)
            self.assertEqual(result["inputs"]["module_sha256"],{"m.kvz":evidence.comparison.digest(module)})
            with self.assertRaisesRegex(ValueError,"provenance mismatch"):
                evidence.verify_bytes(blob,source,{"m.kvz":module.replace(b"+ 1",b"+ 2")})
        with TemporaryDirectory() as d:
            p=Path(d)/"source.kvz"
            p.write_bytes(source)
            (p.parent/"m.kvz").write_bytes(module)
            self.assertEqual(blob,kivrenza.export_provenance(p))

    def test_snapshot_reads_each_input_once_even_if_disk_changes(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            source=(ROOT/"ask.kvz").read_bytes()
            original=(ROOT/"appointments.csv").read_bytes()
            p=root/"ask.kvz"
            p.write_bytes(source)
            data=root/"appointments.csv"
            data.write_bytes(original)
            read=evidence.comparison.read_limited
            calls=[]
            def change(path,limit):
                raw=read(path,limit)
                # Windows may spell the temporary directory with a short
                # alias while Snapshot resolves its long path. Count reads
                # of the actual CSV file under either spelling.
                if Path(path).samefile(data):
                    calls.append(path)
                    data.write_bytes(raw+b"2026,999\n")
                return raw
            with patch.object(evidence.comparison,"read_limited",side_effect=change):
                blob=evidence.export(p)
            self.assertEqual(len(calls),1)
            self.assertEqual(blob,evidence.export_bytes(source,{"appointments.csv":original}))
            with self.assertRaisesRegex(ValueError,"mismatch"):
                audit.audit(blob,program=p,csv_path=data)

    def test_fail_closed_before_file_access(self):
        for name in ("sales.kvz","worlds.kvz","demo.kvz","within.kvz","explore.kvz","uncertainty.kvz"):
            with self.subTest(name=name),patch.object(evidence.Snapshot,"read",side_effect=AssertionError("unexpected input")):
                with self.assertRaises(ValueError):
                    evidence.export_bytes((ROOT/name).read_bytes(),{})
        source=(ROOT/"ask.kvz").read_bytes()
        with self.assertRaisesRegex(ValueError,"CSV name"):
            evidence.export_bytes(source.replace(b"appointments.csv",b"../secret.csv"),{"../secret.csv":b"x"})
        with self.assertRaisesRegex(ValueError,"safe local CSV basename"):
            evidence.export_bytes(source.replace(b"appointments.csv",b"CON.csv"),{"CON.csv":b"x"})
        with self.assertRaisesRegex(ValueError,"missing explicit input"):
            evidence.export_bytes(source,{})
        with self.assertRaisesRegex(ValueError,"invalid or oversized"):
            evidence.export_bytes(source,{"appointments.csv":"not bytes"})
        with patch.object(evidence.comparison,"MAX_CSV",1):
            with self.assertRaisesRegex(ValueError,"oversized"):
                evidence.export_bytes(source,{"appointments.csv":b"xx"})

    def test_stale_and_tampered_all_routes(self):
        path=ROOT/"ask.kvz"
        source=path.read_bytes()
        files={"appointments.csv":(ROOT/"appointments.csv").read_bytes()}
        blob=evidence.export_bytes(source,files)
        for src,data in ((source+b"# changed\n",files),
                         (source,{"appointments.csv":files["appointments.csv"]+b"2026,1\n"})):
            with self.assertRaisesRegex(ValueError,"mismatch"):
                evidence.verify_bytes(blob,src,data)
        with self.assertRaisesRegex(ValueError,"trusted evidence"):
            evidence.verify_bytes(blob,source,files,"0"*64)
        with self.assertRaisesRegex(ValueError,"mismatch"):
            evidence.verify_bytes(blob+b" ",source,files)
        legacy=kivrenza.export_evidence(ROOT/"reversal.kvz",True)
        with self.assertRaisesRegex(ValueError,"detached"):
            evidence.verify_bytes(legacy,(ROOT/"reversal.kvz").read_bytes(),
                                  {"reversal.csv":(ROOT/"reversal.csv").read_bytes()})
        with self.assertRaisesRegex(ValueError,"individual detached"):
            evidence.verify_bytes(b'{"format":"kivrenza.evidence-collection/1"}',source,files)

    def test_playground_same_exact_bytes_and_uploaded_csv(self):
        source=GALLERY["examples"]["ask.kvz"]
        files={k:v.encode() for k,v in GALLERY["files"].items()}
        result=evidence_action({"action":"export-evidence","source":source})
        blob=result["evidence"].encode()
        self.assertEqual(blob,evidence.export_bytes(source.encode(),files))
        with TemporaryDirectory() as d:
            root=Path(d); p=root/"ask.kvz"; p.write_bytes(source.encode())
            (root/"appointments.csv").write_bytes(files["appointments.csv"])
            self.assertEqual(blob,evidence.export(p))
            self.assertEqual(evidence_action({"action":"verify-evidence","source":source,"evidence":result["evidence"]})["audit"],
                             audit.audit(blob,program=p,csv_path=root/"appointments.csv"))
        upload={"name":"appointments.csv","content":"year,days\n2025,20\n2026,10\n"}
        local=evidence_action({"action":"export-evidence","source":source,"upload":upload})["evidence"]
        self.assertNotEqual(local,result["evidence"])
        self.assertTrue(evidence_action({"action":"verify-evidence","source":source,"upload":upload,"evidence":local})["audit"]["verified"])
        with self.assertRaisesRegex(ValueError,"mismatch"):
            evidence_action({"action":"verify-evidence","source":source,"evidence":local})

    def test_playground_all_six_formats(self):
        for program,csv,older in CASES:
            source=GALLERY["examples"][program]
            data=evidence_action({"action":"export-evidence","source":source})
            with patch.object(kivrenza,"_execute",side_effect=AssertionError("verifier must not invoke interpreter")):
                result=evidence_action({"action":"verify-evidence","source":source,"evidence":data["evidence"]})["audit"]
            self.assertTrue(result["verified"])
            self.assertEqual(result["program_verified"],program in ("ask.kvz","expression_history.kvz"))

    def test_playground_http_exchange(self):
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)
        def post(body,origin=None):
            conn=HTTPConnection("127.0.0.1",server.server_port,timeout=20)
            try:
                conn.request("POST","/run",None if body is None else json.dumps(body),{"Content-Type":"application/json",
                    "Origin":origin or f"http://127.0.0.1:{server.server_port}"})
                r=conn.getresponse()
                return r.status,json.loads(r.read())
            finally:
                conn.close()
        source=GALLERY["examples"]["expression_history.kvz"]
        status,result=post({"source":source,"action":"export-evidence"})
        self.assertEqual(status,200)
        self.assertIn("evidence",result)
        status,checked=post({"source":source,"action":"verify-evidence","evidence":result["evidence"]})
        self.assertEqual(status,200)
        self.assertTrue(checked["audit"]["verified"])
        _,bad=post({"source":source,"action":"verify-evidence","evidence":result["evidence"]+" "})
        self.assertIn("error",bad)
        status,_=post(None,origin="https://example.invalid")
        self.assertEqual(status,403)
        # Rejected bodies are intentionally not read. On Windows the
        # connection can reset when the server closes instead of returning
        # a readable 403; neither case permits access to the worker.
        try:
            status,_=post({"source":source,"action":"export-evidence"},origin="https://example.invalid")
        except (ConnectionAbortedError, ConnectionResetError):
            pass
        else:
            self.assertEqual(status,403)

    def test_base_r_cross_runtime(self):
        rscript=shutil.which("Rscript")
        if not rscript and os.name=="nt":
            candidates=sorted((Path(os.environ.get("ProgramFiles","C:/Program Files"))/"R").glob("R-*/bin/Rscript.exe"))
            if candidates:rscript=str(candidates[-1])
        if not rscript:
            self.skipTest("R runtime not installed")
        env=dict(os.environ,KIVRENZA_PYTHON=sys.executable)
        run=subprocess.run([rscript,"--vanilla",str(ROOT/"test_evidence_bridge.R")],
                           cwd=ROOT,env=env,capture_output=True,text=True,timeout=90)
        self.assertEqual(run.returncode,0,run.stdout+"\n"+run.stderr)
        self.assertIn("Portable evidence R checks passed",run.stdout)


if __name__=="__main__":
    unittest.main()
