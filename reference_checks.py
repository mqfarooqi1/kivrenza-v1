"""Replay checked-in reference results using only an installed Kivrenza wheel."""
import argparse
from importlib.metadata import distribution
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import kivrenza
from kivrenza_play import GALLERY, execute
from test_release_candidate import report_digest


ROOT = Path(__file__).resolve().parent
ENVIRONMENT_FIELDS = {"platform", "python"}
TIMING_FIELDS = {"elapsed_ms", "full_run_elapsed_ms", "solve_seconds", "verify_seconds",
                 "solve_ms", "verify_ms", "base_solve_seconds", "cold_solve_seconds",
                 "independent_check_seconds", "repair_seconds", "cold_checks_seconds",
                 "isolated_verify_seconds"}
STDOUT_AUDITS = {"adaptive", "cost", "measurement", "precision", "regret", "sequential", "shift", "strategy"}
EDITOR_FILES = ("package.json", "language.json", "grammar.json", "extension.js", "core.js", "server.js")


def exact_fields(record):
    if isinstance(record, dict):
        return {key: exact_fields(value) for key, value in record.items() if key not in TIMING_FIELDS}
    if isinstance(record, list):
        return [exact_fields(value) for value in record]
    return record


def first_difference(expected, actual, path=""):
    if isinstance(expected, dict) and isinstance(actual, dict):
        if expected.keys() != actual.keys():
            return f"{path or '/'} keys differ: {sorted(expected.keys() ^ actual.keys())}"
        for key, value in expected.items():
            difference = first_difference(value, actual[key], f"{path}/{key}")
            if difference:
                return difference
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return f"{path} length expected {len(expected)}, got {len(actual)}"
        for i, (left, right) in enumerate(zip(expected, actual)):
            difference = first_difference(left, right, f"{path}/{i}")
            if difference:
                return difference
    elif type(expected) is not type(actual) or expected != actual:
        return f"{path or '/'} expected {expected!r}, got {actual!r}"
    return None


def check_gallery(expected, entry):
    assert GALLERY["examples"].keys() == expected.keys(), "Reference gallery inventory changed"
    for name, fingerprint in expected.items():
        program = ROOT/name
        file_report = kivrenza.run(program, workers=1)
        assert report_digest(file_report) == fingerprint, f"Installed file report differs: {name}"
        browser_report = execute({"source": GALLERY["examples"][name]})
        for report in (file_report, browser_report):
            for field in ("program_sha256", "csv_sha256"):
                report.pop(field, None)
        assert first_difference(file_report, browser_report) is None, f"Installed playground differs: {name}"
    raw = subprocess.check_output([str(entry), "demo.kvz", "--json"], cwd=ROOT, timeout=30)
    assert report_digest(json.loads(raw)) == expected["demo.kvz"], "Installed console script differs"
    print(f"{len(expected)} gallery reference results and the installed console script verified", flush=True)


def check_audits(names, gallery):
    # Branding records describe repository history, not interpreter output.
    saved = {path.name.removesuffix("_audit_results.json") for path in ROOT.glob("*_audit_results.json")}
    assert saved-{"branding"} == set(names), "Reference audit inventory changed"
    with TemporaryDirectory(prefix="kivrenza-audits-") as folder:
        for name in names:
            filename = f"{name}_audit_results.json"
            script = ROOT/f"{name}_audit.py"
            output = Path(folder)/filename
            command = [sys.executable, "-B", str(script)]
            if name == "workflow":
                command.append("--archived-inputs")
            if name not in STDOUT_AUDITS:
                command.extend(("--output", str(output)))
            result = subprocess.run(command, cwd=ROOT, capture_output=True, check=False, timeout=300)
            if result.returncode:
                details = (result.stdout+result.stderr).decode("utf-8", errors="replace")
                raise RuntimeError(f"{script.name} failed\n{details}")
            actual = json.loads(output.read_bytes() if output.exists() else result.stdout)
            expected = json.loads((ROOT/filename).read_bytes())
            for value in (actual, expected):
                for key in ENVIRONMENT_FIELDS:
                    value.pop(key, None)
            if name == "capability":
                from kvz_capabilities import canonical, sha256
                for case, archived in expected["cases"].items():
                    observed = actual["cases"][case]["report_sha256"]
                    if observed != archived["report_sha256"]:
                        # The exact receipt hash can differ with platform math.
                        # Verify it against this report and match the full portable baseline.
                        report = kivrenza.run(ROOT/case, workers=1)
                        assert observed == sha256(canonical(report)), case
                        assert report_digest(report) == gallery[case], case
                        archived["report_sha256"] = observed
            difference = first_difference(exact_fields(expected), exact_fields(actual))
            assert difference is None, f"{filename}: {difference}"
            print(f"{filename} verified", flush=True)
    print(f"{len(names)} archived computational audits verified", flush=True)


def check_benchmark_references():
    from benchmark_quantiles import SCENARIOS, execute as profile, fixture, write_program
    from test_release_candidate import digest

    with TemporaryDirectory(prefix="kivrenza-benchmark-reference-") as folder:
        directory = Path(folder)
        expected = json.loads((ROOT/"benchmark_quantiles_results.json").read_bytes())
        for name, repeated, measures in SCENARIOS:
            data, program = directory/"sample.csv", directory/"bench.kvz"
            fixture(data, expected["rows"], repeated)
            write_program(program, measures, 5000)
            fingerprint, counters = profile(ROOT, program)
            case = expected["scenarios"][name]
            assert len(measures) == case["measures"] and digest(data.read_bytes()) == case["data_sha256"], name
            assert fingerprint == case["report_sha256"], f"{name}: quantile report fingerprint changed"
            assert counters["rank_index"] == case["runs"]["candidate"][0]["rank_index"], name
    result = subprocess.check_output([sys.executable, "-B", "benchmark_guard.py"], cwd=ROOT, timeout=180)
    actual = json.loads(result)
    expected = json.loads((ROOT/"benchmark_guard_results.json").read_bytes())
    for document in (actual, expected):
        for key in ENVIRONMENT_FIELDS:
            document.pop(key, None)
    difference = first_difference(exact_fields(expected), exact_fields(actual))
    assert difference is None, f"Guarded benchmark reference: {difference}"
    print("Quantile report fingerprints and deterministic guarded-work boundaries verified", flush=True)


def check_editor(version):
    editor = ROOT/"vscode"
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js is required to verify the packaged editor fixtures")
    with ZipFile(editor/"release.vsix") as archive:
        assert archive.read("extension/LICENSE") == (ROOT/"LICENSE").read_bytes()
        for name in EDITOR_FILES:
            (editor/name).write_bytes(archive.read("extension/"+name))
    assert json.loads((editor/"package.json").read_bytes())["version"] == version
    for name in ("test.js", "test_measures.js", "test_short.js"):
        subprocess.run([node, name], cwd=editor, check=True, timeout=60)


def check_interop(required):
    rscript = shutil.which("Rscript")
    if not rscript and os.name == "nt":
        choices = sorted((Path(os.environ.get("ProgramFiles", "C:/Program Files"))/"R").glob("R-*/bin/Rscript.exe"))
        rscript = str(choices[-1]) if choices else None
    if required:
        import importlib.util
        for package in ("pyarrow", "duckdb", "psycopg"):
            if importlib.util.find_spec(package) is None:
                raise RuntimeError(f"Missing required adapter: {package}")
        if not (rscript and os.environ.get("KIVRENZA_TEST_DSN")):
            raise RuntimeError("The interop profile requires Rscript and KIVRENZA_TEST_DSN")
    if rscript:
        environment = dict(os.environ, KIVRENZA_PYTHON=sys.executable)
        # The discovery suite runs the separate evidence bridge check as well.
        subprocess.run([rscript, "--vanilla", "test_bridge.R"], cwd=ROOT, env=environment, check=True, timeout=120)
    else:
        print("R table bridge skipped: Rscript unavailable", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--require-interop", action="store_true")
    args = parser.parse_args()
    package = distribution("kivrenza-lang-prototype")
    assert package.version == args.version and Path(kivrenza.__file__).resolve().parent == ROOT
    installed_licence = next(p for p in package.files if str(p).replace("\\", "/").endswith("/licenses/LICENSE"))
    assert package.locate_file(installed_licence).read_bytes() == (ROOT/"LICENSE").read_bytes()
    manifest = json.loads((ROOT/"reference_results.json").read_bytes())
    check_gallery(manifest["gallery"], args.entry)
    check_editor(args.version)
    check_interop(args.require_interop)
    tests = unittest.defaultTestLoader.loadTestsFromNames(sorted(path.stem for path in ROOT.glob("test_*.py")))
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    if not result.wasSuccessful():
        return 1
    if args.require_interop and any("test_data.DataTests" in str(test) or "cross_runtime" in str(test)
                                    for test, _ in result.skipped):
        raise RuntimeError("A required installed interop test was skipped")
    check_audits(manifest["audits"], manifest["gallery"])
    check_benchmark_references()
    print("Clean-install reference verification passed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
