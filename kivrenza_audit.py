"""Unified verification router for Kivrenza evidence; standard library only.

The three independent replay modules are required alongside this file.
Collection verification additionally requires kivrenza_collection.py.
Selective disclosure also requires kivrenza_disclosure.py.
No Kivrenza interpreter is imported, and evidence never supplies file paths.
"""
import argparse
import csv
import json
from pathlib import Path

import kivrenza_comparison_verify as comparison
import kivrenza_provenance_verify as provenance
import kivrenza_verify as removal

MAX_PACKAGE = 24_000_000
AUDIT_FORMAT = "kivrenza.audit-result/1"
REMOVAL_COVERAGE = {
    removal.FORMAT: "strict mean removal and minimum witness",
    removal.RETAINED_FORMAT: "strict mean removal with minimum retention",
    removal.PEOPLE_FORMAT: "person-level strict mean removal with minimum retention",
    removal.PAIRED_FORMAT: "matched-pair mean removal and minimum witness",
}


def _individual_summary(fmt, fingerprint, result):
    """Build identical coverage summaries after successful independent replay.

    This is a projection helper, not a verifier; callers must replay first.
    """
    inputs = {"evidence_sha256": fingerprint}
    if fmt in REMOVAL_COVERAGE:
        inputs["csv_sha256"] = result["csv_sha256"]
        coverage = [REMOVAL_COVERAGE[fmt]]
        source_verified = False
        claim_count = 1
    elif fmt == comparison.FORMAT:
        inputs.update(program_sha256=result["program_sha256"], csv_sha256=result["csv_sha256"])
        coverage = ["program question", "exact grouped statistics and strict comparisons"]
        if result["comparison"]["trial"] is not None:
            coverage.append("first insertion failure within the declared budget")
        source_verified = True
        claim_count = len(result["result"]["answers"])
    elif fmt == provenance.FORMAT:
        inputs.update(program_sha256=result["program_sha256"], module_sha256=result["module_sha256"])
        coverage = ["program and imported module fingerprints", "selected exact series means and noise coefficients",
                    "selected source-expression dependency closure"]
        source_verified = True
        claim_count = len(result["claims"])
    else:
        raise ValueError("unsupported individual evidence format")
    return dict(format=AUDIT_FORMAT, verified=True, evidence_format=fmt,
                program_verified=source_verified, claim_count=claim_count,
                inputs=inputs, coverage=coverage)


def audit(blob, *, program=None, csv_path=None, expected_hash=None, inputs=None, root=None):
    """Verify a known format and return a truthful, machine-readable coverage summary."""
    comparison.require(len(blob) <= MAX_PACKAGE, "audit package size limit exceeded")
    fingerprint = comparison.digest(blob)
    if expected_hash is not None:
        comparison.require(fingerprint == expected_hash, "trusted evidence fingerprint mismatch")
    obj = json.loads(blob, object_pairs_hook=removal.unique_keys)
    comparison.require(isinstance(obj, dict), "evidence must be a JSON object")
    payload = None
    if "payload" in obj:
        payload = obj["payload"]
        comparison.require(isinstance(payload, dict), "invalid legacy payload")
        fmt = payload.get("format")
    else:
        fmt = obj.get("format")
    comparison.require(isinstance(fmt, str), "missing evidence format")
    if fmt == "kivrenza.evidence-disclosure/1":
        from kivrenza_disclosure import verify_disclosure
        comparison.require(program is None and csv_path is None,
                           "disclosures require --input ID=PATH rather than --program or --csv")
        return verify_disclosure(blob, inputs if inputs is not None else {}, root, expected_hash)
    comparison.require(root is None, "--root is only supported for selective disclosures")
    if fmt == "kivrenza.evidence-collection/1":
        from kivrenza_collection import verify_collection
        comparison.require(program is None and csv_path is None,
                           "collections require --input ID=PATH rather than --program or --csv")
        return verify_collection(blob, inputs if inputs is not None else {}, expected_hash)
    comparison.require(inputs is None, "--input is only supported for evidence collections or disclosures")
    if fmt in REMOVAL_COVERAGE:
        comparison.require(payload is not None, "invalid legacy evidence wrapper")
        if "csv_base64" in payload:
            encoded = payload["csv_base64"]
            comparison.require(isinstance(encoded, str) and
                               len(encoded) <= 4*((comparison.MAX_CSV+2)//3),
                               "embedded CSV size limit exceeded")
        comparison.require(program is None, "removal evidence does not verify program source; omit --program")
        data = comparison.read_limited(csv_path, comparison.MAX_CSV) if csv_path is not None else None
        removal.verify(blob, data, expected_hash)
        return _individual_summary(fmt, fingerprint, payload)
    if fmt == comparison.FORMAT:
        comparison.require(program is not None and csv_path is not None,
                           "comparison evidence requires --program and --csv")
        result = comparison.verify(blob, comparison.read_limited(program, comparison.MAX_PROGRAM),
                                   comparison.read_limited(csv_path, comparison.MAX_CSV))
        return _individual_summary(fmt, fingerprint, result)
    if fmt == provenance.FORMAT:
        comparison.require(program is not None and csv_path is None,
                           "series provenance requires --program and no --csv")
        result = provenance.verify(blob, program)
        return _individual_summary(fmt, fingerprint, result)
    raise ValueError("unsupported evidence format: " + fmt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--program", type=Path, help="original program, for source-bound formats")
    parser.add_argument("--csv", type=Path, help="original CSV, for CSV-bound formats")
    parser.add_argument("--input", action="append", metavar="ID=PATH", help="explicit logical input binding for collections")
    parser.add_argument("--root", help="independently trusted Merkle root for selective disclosures")
    parser.add_argument("--sha256", help="independently trusted evidence-file SHA-256")
    parser.add_argument("--json", action="store_true", help="emit the versioned audit summary")
    args = parser.parse_args()
    try:
        paths = None
        if args.input is not None:
            from kivrenza_collection import input_paths
            paths = input_paths(args.input)
        report = audit(comparison.read_limited(args.evidence, MAX_PACKAGE), program=args.program,
                       csv_path=args.csv, expected_hash=args.sha256, inputs=paths, root=args.root)
    except (ValueError, OSError, csv.Error, TypeError, KeyError, RecursionError, ArithmeticError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, sort_keys=True, indent=2))
    else:
        print(f"Verified {report['evidence_format']}: {report['claim_count']} claim(s).")
        if "withheld_member_count" in report:
            print(f"Disclosed: {report['disclosed_member_count']}; withheld (not verified): {report['withheld_member_count']}.")
        for item in report["coverage"]:
            print("  - " + item)
        if not report["program_verified"]:
            print("Program source was not attested by this evidence format.")
        print("Evidence SHA-256 " + report["inputs"]["evidence_sha256"])


if __name__ == "__main__":
    main()
