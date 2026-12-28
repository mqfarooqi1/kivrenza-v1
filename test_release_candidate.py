"""Executable syntax freeze and migrations from verified private releases."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import kivrenza
from kivrenza_audit import audit
from kvz_frontend import expand_challenge, inspect_source
from kvz_source import format_source


ROOT = Path(__file__).resolve().parent


def digest(raw):
    return sha256(raw).hexdigest()


def syntax_signature(source):
    return dict(form=inspect_source(source)["form"], source_sha256=digest(source.encode("utf-8")),
                formatted_sha256=digest(format_source(source).encode("utf-8")))


def report_digest(report):
    def stable(value):
        if isinstance(value, dict):
            return {key: stable(item) for key, item in value.items()}
        if isinstance(value, list):
            return [stable(item) for item in value]
        if isinstance(value, float):
            # Platform math libraries can differ in the last bits of a float.
            return {"float": format(value, ".9g")}
        return value

    return digest(json.dumps(stable(report), sort_keys=True, separators=(",", ":")).encode("ascii"))


class ReleaseCandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = json.loads((ROOT/"release_candidate.json").read_bytes())

    def test_frozen_syntax_corpus_and_editor_grammar(self):
        programs = {path.name: syntax_signature(path.read_text(encoding="utf-8"))
                    for path in ROOT.glob("*.kvz")}
        self.assertEqual(programs, self.baseline["syntax"]["programs"])
        for name, expected in self.baseline["syntax"]["editor"].items():
            with self.subTest(name=name):
                self.assertEqual(digest((ROOT/name).read_text(encoding="utf-8").encode("utf-8")), expected)

    def test_legacy_examples_and_input_bytes(self):
        for release in self.baseline["migrations"]:
            for case in release["programs"]:
                filename = case["name"]
                with self.subTest(version=release["version"], program=filename):
                    for name, expected in case["inputs"].items():
                        self.assertEqual(digest((ROOT/name).read_bytes()), expected, name)
                    report = kivrenza.run(ROOT/filename, workers=1)
                    self.assertEqual(report_digest(report), case["report_sha256"])

    def test_archived_evidence_replays(self):
        for entry in self.baseline["evidence"]:
            with self.subTest(release=entry["version"], evidence=entry["name"]):
                proof = (ROOT/entry["name"]).read_bytes()
                embedded = "csv_base64" in json.loads(proof)["payload"]
                csv = None if embedded else ROOT/entry["csv"]
                result = audit(proof, csv_path=csv, expected_hash=entry["sha256"])
                self.assertEqual(result["evidence_format"], entry["format"])
                self.assertFalse(result["program_verified"])
                self.assertEqual(kivrenza.export_evidence(ROOT/entry["program"], include_csv=embedded), proof)

    def test_expand_and_cross_platform_source_migrations(self):
        for name in ("short.kvz", "retain.kvz"):
            with self.subTest(name=name):
                source = (ROOT/name).read_text(encoding="utf-8")
                variants = (source, format_source(source), expand_challenge(source),
                            "\ufeff"+source.replace("\n", "\r\n"))
                reports = [kivrenza.run_text(text, base_dir=ROOT) for text in variants]
                for report in reports:
                    report.pop("program_sha256")
                    self.assertEqual(report, reports[0])

    def test_saved_report_regeneration_after_source_migration(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            program, report = root/"sales.kvz", root/"report.json"
            for name in ("sales.kvz", "sales.csv"):
                (root/name).write_bytes((ROOT/name).read_bytes())
            command = [sys.executable, "-B", str(ROOT/"kivrenza.py"), str(program)]
            original = subprocess.check_output(command+["--json"])
            report.write_bytes(original)
            subprocess.run(command+["--verify", str(report)], check=True, capture_output=True)
            program.write_bytes(program.read_bytes()+b"\n# Migrated example\n")
            stale = subprocess.run(command+["--verify", str(report)], capture_output=True)
            self.assertEqual(stale.returncode, 2)
            self.assertIn(b"Report mismatch", stale.stderr)
            refreshed = subprocess.check_output(command+["--json"])
            report.write_bytes(refreshed)
            subprocess.run(command+["--verify", str(report)], check=True, capture_output=True)
            first, second = json.loads(original), json.loads(refreshed)
            self.assertNotEqual(first.pop("program_sha256"), second.pop("program_sha256"))
            self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
