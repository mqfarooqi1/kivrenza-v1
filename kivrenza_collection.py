"""Portable, detached Kivrenza evidence collections (standard library only).

Each member is replayed by the corresponding independent verifier. Logical
input IDs are not filenames. Dependencies specify order, not proof of dataflow.
"""
import argparse
import base64
import binascii
import csv
from hashlib import sha256
import heapq
import json
from pathlib import Path
import re

import kivrenza_audit as router
import kivrenza_comparison_verify as comparison
import kivrenza_provenance_verify as provenance
import kivrenza_verify as removal

FORMAT = "kivrenza.evidence-collection/1"
RESULT_FORMAT = "kivrenza.collection-audit/1"
MAX_MEMBERS = 32
MAX_MEMBER = 4_000_000
MAX_MEMBER_TOTAL = 12_000_000
MAX_COLLECTION = 18_000_000
MAX_MANIFEST = 64_000
IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
HEX = re.compile(r"[0-9a-f]{64}")


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def seal(payload):
    return canonical(dict(payload, collection_sha256=digest(canonical(payload)))) + b"\n"


def object_from(raw):
    try:
        obj = json.loads(raw, object_pairs_hook=removal.unique_keys,
                         parse_constant=lambda token: reject_constant(token))
    except (UnicodeError, RecursionError) as exc:
        raise ValueError("invalid collection JSON") from exc
    require(isinstance(obj, dict), "expected a JSON object")
    return obj


def reject_constant(token):
    raise ValueError("invalid JSON constant: " + token)


def identity(value):
    return isinstance(value, str) and bool(IDENTIFIER.fullmatch(value))


def hash_value(value):
    return isinstance(value, str) and bool(HEX.fullmatch(value))


def check_keys(obj, keys, message):
    require(isinstance(obj, dict) and set(obj) == set(keys), message)


def member_kind(blob):
    """Determine a member's required input bindings, rejecting embedded data."""
    require(isinstance(blob, bytes) and 0 < len(blob) <= MAX_MEMBER,
            "invalid or oversized member evidence")
    obj = object_from(blob)
    if "payload" in obj:
        payload = obj["payload"]
        require(isinstance(payload, dict), "invalid legacy member payload")
        fmt = payload.get("format")
        require(isinstance(fmt, str) and fmt in router.REMOVAL_COVERAGE,
                "unsupported legacy member format")
        require("csv_base64" not in payload, "embedded CSV is forbidden in detached collections")
        return fmt, {"csv"}
    fmt = obj.get("format")
    if fmt == comparison.FORMAT:
        return fmt, {"program", "csv"}
    if fmt == provenance.FORMAT:
        return fmt, {"program"}
    raise ValueError("unsupported member evidence format; nested collections are forbidden")


def topological(members):
    """Stable Kahn ordering, independently of the input declaration order."""
    by_id = {}
    for item in members:
        ident = item["id"]
        require(identity(ident) and ident not in by_id, "duplicate or invalid member ID")
        by_id[ident] = item
    successors = {ident: [] for ident in by_id}
    indegree = {ident: 0 for ident in by_id}
    for ident, item in by_id.items():
        deps = item["depends_on"]
        require(isinstance(deps, list) and all(identity(dep) for dep in deps),
                "invalid dependency list for " + ident)
        require(len(deps) == len(set(deps)) and set(deps) <= by_id.keys()
                and ident not in deps, "duplicate, missing or self dependency for " + ident)
        indegree[ident] = len(deps)
        for dep in deps:
            successors[dep].append(ident)
    ready = [ident for ident, n in indegree.items() if n == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        ident = heapq.heappop(ready)
        order.append(ident)
        for child in successors[ident]:
            indegree[child] -= 1
            if indegree[child] == 0:
                heapq.heappush(ready, child)
    require(len(order) == len(by_id), "dependency cycle")
    return [by_id[ident] for ident in order]


def validate_bindings(members, inputs):
    require(isinstance(inputs, dict) and all(identity(ident) for ident in inputs),
            "invalid input bindings")
    required = {}
    for item in members:
        bindings = item["bindings"]
        require(isinstance(bindings, dict) and all(identity(v) for v in bindings.values()),
                "invalid member input bindings")
        for kind, ident in bindings.items():
            require(kind in ("program", "csv"), "unknown input kind")
            require(ident not in required or required[ident] == kind,
                    "input ID cannot denote both a program and CSV: " + ident)
            required[ident] = kind
    require(set(inputs) == set(required),
            "input IDs must match exactly; missing=" + str(sorted(set(required)-set(inputs)))
            + ", unused=" + str(sorted(set(inputs)-set(required))))
    return required


def validate_members(records, inputs):
    """Preflight schema, graph, formats and limits before touching bound paths."""
    require(isinstance(records, list) and 1 <= len(records) <= MAX_MEMBERS,
            "collection must contain 1 to 32 members")
    total = 0
    for item in records:
        check_keys(item, {"id", "evidence", "bindings", "depends_on"}, "invalid member schema")
        blob = item["evidence"]
        fmt, kinds = member_kind(blob)
        total += len(blob)
        require(total <= MAX_MEMBER_TOTAL, "total member evidence size limit exceeded")
        require(isinstance(item["bindings"], dict) and set(item["bindings"]) == kinds,
                "member input kinds do not match evidence format")
    order = topological(records)
    validate_bindings(records, inputs)
    return order


def replay(records, inputs):
    """Replay all members and enforce one exact fingerprint per input ID."""
    order = validate_members(records, inputs)
    anchors, results, entries = {}, [], []
    for item in order:
        ident, bindings, blob = item["id"], item["bindings"], item["evidence"]
        try:
            result = router.audit(blob, program=inputs[bindings["program"]] if "program" in bindings else None,
                                  csv_path=inputs[bindings["csv"]] if "csv" in bindings else None)
        except (ValueError, OSError, csv.Error, TypeError, KeyError, RecursionError, ArithmeticError) as exc:
            raise ValueError("member " + ident + " failed: " + str(exc)) from exc
        for kind, alias in bindings.items():
            fp = result["inputs"][kind+"_sha256"]
            require(hash_value(fp), "invalid replay input fingerprint")
            anchor = {"id": alias, "kind": kind, "sha256": fp}
            if kind == "program":
                # Bind the full imported-module snapshot as well as the main
                # program bytes, including an empty map for module-free models.
                anchor["module_sha256"] = result["inputs"].get("module_sha256", {})
            require(alias not in anchors or anchors[alias] == anchor,
                    "shared input fingerprint disagreement: " + alias)
            anchors[alias] = anchor
        dependencies = sorted(item["depends_on"])
        entries.append(dict(id=ident, format=result["evidence_format"], bindings=bindings,
                            depends_on=dependencies, evidence_sha256=digest(blob),
                            evidence_base64=base64.b64encode(blob).decode("ascii")))
        results.append(dict(id=ident, depends_on=dependencies, bindings=bindings, audit=result))
    payload = dict(format=FORMAT, inputs=[anchors[key] for key in sorted(anchors)],
                   members=sorted(entries, key=lambda item: item["id"]))
    return payload, results


def pack(records, inputs):
    """Create a detached collection only after every member independently verifies.

    Records contain id, evidence (bytes), bindings (logic IDs), depends_on.
    Inputs maps logical IDs to explicitly supplied local paths.
    """
    payload, _ = replay(records, inputs)
    blob = seal(payload)
    require(len(blob) <= MAX_COLLECTION, "collection size limit exceeded")
    return blob


def verify_collection(blob, inputs, expected_hash=None):
    """Verify all member claims; no successful collection result on partial failure."""
    require(isinstance(blob, bytes) and 0 < len(blob) <= MAX_COLLECTION,
            "collection size limit exceeded")
    file_sha = digest(blob)
    if expected_hash is not None:
        require(file_sha == expected_hash, "trusted collection fingerprint mismatch")
    obj = object_from(blob)
    check_keys(obj, {"format", "inputs", "members", "collection_sha256"}, "invalid collection schema")
    require(obj["format"] == FORMAT and hash_value(obj["collection_sha256"]), "unsupported collection format")
    payload = {k: v for k, v in obj.items() if k != "collection_sha256"}
    require(blob == seal(payload), "collection canonical envelope or checksum mismatch")
    expected_anchors = obj["inputs"]
    require(isinstance(expected_anchors, list) and 1 <= len(expected_anchors) <= 2*MAX_MEMBERS,
            "invalid collection inputs")
    seen = set()
    for anchor in expected_anchors:
        require(isinstance(anchor, dict), "invalid collection input schema")
        expected_keys = {"id", "kind", "sha256"}
        if anchor.get("kind") == "program":
            expected_keys.add("module_sha256")
        check_keys(anchor, expected_keys, "invalid collection input schema")
        require(identity(anchor["id"]) and anchor["id"] not in seen
                and anchor["kind"] in ("csv", "program") and hash_value(anchor["sha256"]),
                "invalid or duplicate collection anchor")
        if anchor["kind"] == "program":
            module_hashes = anchor["module_sha256"]
            require(isinstance(module_hashes, dict) and all(isinstance(k, str) and
                    hash_value(v) for k, v in module_hashes.items()), "invalid module anchor")
        seen.add(anchor["id"])
    require(isinstance(obj["members"], list) and 1 <= len(obj["members"]) <= MAX_MEMBERS,
            "invalid collection member count")
    records = []
    total = 0
    for entry in obj["members"]:
        check_keys(entry, {"id", "format", "bindings", "depends_on", "evidence_sha256", "evidence_base64"},
                   "invalid collection member schema")
        encoded = entry["evidence_base64"]
        require(isinstance(encoded, str) and len(encoded) <= 4*((MAX_MEMBER+2)//3),
                "invalid or oversized member encoding")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("invalid member Base64") from exc
        total += len(raw)
        require(total <= MAX_MEMBER_TOTAL, "total member evidence size limit exceeded")
        require(base64.b64encode(raw).decode("ascii") == encoded
                and hash_value(entry["evidence_sha256"]) and digest(raw) == entry["evidence_sha256"],
                "member encoding or fingerprint mismatch")
        fmt, _ = member_kind(raw)
        require(entry["format"] == fmt, "declared member format differs from evidence")
        records.append(dict(id=entry["id"], evidence=raw, bindings=entry["bindings"],
                            depends_on=entry["depends_on"]))
    # Preflight anchors before any replay. The canonical payload is finally
    # rebuilt from verified member results, not trusted digest declarations.
    order = validate_members(records, inputs)
    required = validate_bindings(order, inputs)
    require({a["id"]:a["kind"] for a in expected_anchors} == required,
            "collection anchors do not match required inputs")
    actual, results = replay(records, inputs)
    require(canonical(payload) == canonical(actual), "collection metadata or shared-input fingerprint mismatch")
    return dict(format=RESULT_FORMAT, verified=True, evidence_format=FORMAT,
                member_count=len(results), claim_count=sum(item["audit"]["claim_count"] for item in results),
                program_verified=all(item["audit"]["program_verified"] for item in results),
                inputs=dict(evidence_sha256=file_sha, bindings=actual["inputs"]),
                coverage=["every member independently replayed", "shared input fingerprints agree",
                          "declared dependency order validated (not proof of computational dataflow)"],
                members=results)


def input_paths(values):
    """Parse user-supplied ID=PATH bindings; paths never come from collection bytes."""
    paths = {}
    for value in values:
        ident, sep, path = value.partition("=")
        require(bool(sep) and identity(ident) and bool(path) and ident not in paths,
                "use a unique --input ID=PATH for each input")
        paths[ident] = Path(path)
    return paths


def load_manifest(path):
    """Trusted local pack instructions; only evidence file paths are read from it."""
    path = Path(path)
    obj = object_from(comparison.read_limited(path, MAX_MANIFEST))
    check_keys(obj, {"members"}, "invalid pack manifest")
    require(isinstance(obj["members"], list) and 1 <= len(obj["members"]) <= MAX_MEMBERS,
            "invalid manifest member count")
    records = []
    total = 0
    for member in obj["members"]:
        check_keys(member, {"id", "file", "bindings", "depends_on"}, "invalid manifest member")
        require(isinstance(member["file"], str) and member["file"], "invalid local evidence path")
        raw = comparison.read_limited(path.parent / member["file"], MAX_MEMBER)
        total += len(raw)
        require(total <= MAX_MEMBER_TOTAL, "total member evidence size limit exceeded")
        records.append(dict(id=member["id"], evidence=raw, bindings=member["bindings"],
                            depends_on=member["depends_on"]))
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    p = modes.add_parser("pack", help="verify members and create a detached collection")
    p.add_argument("output", type=Path)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--input", action="append", default=[], metavar="ID=PATH")
    v = modes.add_parser("verify", help="verify a detached collection")
    v.add_argument("collection", type=Path)
    v.add_argument("--input", action="append", default=[], metavar="ID=PATH")
    v.add_argument("--sha256", help="independently trusted complete collection SHA-256")
    v.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        paths = input_paths(args.input)
        if args.mode == "pack":
            blob = pack(load_manifest(args.manifest), paths)
            with args.output.open("xb") as out:
                out.write(blob)
            print("Detached collection exported. SHA-256 " + digest(blob))
            return
        report = verify_collection(comparison.read_limited(args.collection, MAX_COLLECTION), paths, args.sha256)
    except (ValueError, OSError, csv.Error, TypeError, KeyError, RecursionError, ArithmeticError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, sort_keys=True, indent=2))
    else:
        print(f"Verified {report['member_count']} member(s), {report['claim_count']} counted claim(s).")
        for item in report["members"]:
            print(f"  {item['id']}: {item['audit']['evidence_format']}")
        print("Collection SHA-256 " + report["inputs"]["evidence_sha256"])


if __name__ == "__main__":
    main()
