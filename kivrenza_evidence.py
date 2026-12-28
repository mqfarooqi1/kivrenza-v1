"""Stable portable-evidence facade for file-based and exact byte inputs.

No new evidence wrapper: existing format-specific independent checkers are
the authority. Each execution reads its used inputs once into a snapshot.
"""
import hashlib
import json
from pathlib import Path
import re

import kivrenza
import kivrenza_audit as audit
import kivrenza_comparison_verify as comparison
import kivrenza_provenance_verify as provenance
import kivrenza_verify as removal
from kvz_frontend import parse_source

MAX_SOURCE = provenance.MAX_SOURCE
MAX_TOTAL_INPUT = 32_000_000
MAX_FILES = 128
SAFE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_ .-]*\.(?:csv|kvz)", re.I)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safe_name(name):
    # Disallow Windows device aliases even on other operating systems.
    return (isinstance(name, str) and bool(SAFE_NAME.fullmatch(name)) and
            not re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", name.split(".", 1)[0].rstrip(), re.I))


class SnapshotFile:
    def __init__(self, snapshot, name):
        self.snapshot, self.name = snapshot, name

    def read_bytes(self):
        return self.snapshot.read(self.name)


class Snapshot:
    """Controlled basename-only files with stable bytes across replay and engine."""
    def __init__(self, *, directory=None, files=None):
        require((directory is None) != (files is None), "provide a directory or explicit byte inputs")
        self.directory = Path(directory).resolve() if directory is not None else None
        require(files is None or isinstance(files, dict), "files must be a name-to-bytes mapping")
        self.files = dict(files) if files is not None else None
        self.cache = {}
        self.total = 0

    def __truediv__(self, name):
        return SnapshotFile(self,name)

    def read(self, name):
        require(safe_name(name), "evidence requires a safe local CSV or KVZ basename")
        if name not in self.cache:
            require(len(self.cache) < MAX_FILES, "too many evidence input files")
            limit = comparison.MAX_CSV if name.lower().endswith(".csv") else provenance.MAX_SOURCE
            if self.files is not None:
                require(name in self.files, "missing explicit input: "+name)
                raw = self.files[name]
                require(isinstance(raw,bytes) and len(raw)<=limit, "invalid or oversized input bytes: "+name)
            else:
                path = self.directory / name
                require(path.resolve().parent == self.directory, "input must be beside program")
                raw = comparison.read_limited(path,limit)
            self.total += len(raw)
            require(self.total<=MAX_TOTAL_INPUT,"total evidence input size limit exceeded")
            self.cache[name]=raw
        return self.cache[name]


def route(source):
    """Choose exactly one evidence family before any input is read."""
    require(isinstance(source,bytes) and 0 < len(source)<=MAX_SOURCE,"invalid or oversized program bytes")
    parsed=parse_source(source.decode("utf-8-sig"))
    match=parsed.paired or parsed.claim
    if parsed.paired or (parsed.claim and parsed.claim.strict is not None):
        filename=match.file
        require(safe_name(filename) and filename.lower().endswith(".csv"),
                "portable removal evidence requires a local CSV basename")
        return "removal",filename
    if parsed.question:
        filename,_=comparison.parse_program(source)
        require(safe_name(filename),"portable comparison evidence requires a safe local CSV basename")
        return "comparison",filename
    if parsed.form=="model":
        return "provenance",None
    raise ValueError("portable evidence is not supported for this program; a report is not independently verified evidence")


def _export(source, snapshot):
    family,filename=route(source)
    if family=="removal":
        snapshot.read(filename)  # safe, bounded, identical bytes for engine and checker
        return kivrenza._export_removal(source,snapshot)
    if family=="comparison":
        return kivrenza._export_comparison(source,snapshot)
    # Independently validate subset before executing the engine.
    expected=provenance.Replay(source=source,module_reader=snapshot.read).payload()
    blob=kivrenza._project_provenance(kivrenza._execute(source,snapshot,1))
    require(blob==provenance.seal(expected),"provenance mismatch: exact claim differs from independent replay")
    return blob


def export(program):
    """Auto-select detached evidence for an exact local program and its local inputs."""
    path=Path(program)
    return _export(comparison.read_limited(path,MAX_SOURCE),Snapshot(directory=path.parent))


def export_bytes(source, files):
    """Export using exact byte inputs; this function never reads original inputs from disk."""
    return _export(source,Snapshot(files=files))


def verify_bytes(blob,source,files,expected_hash=None):
    """Independently verify an individual evidence file against explicit in-memory inputs.

    The source locates a CSV for legacy evidence, but legacy verification
    still does not attest original program text. No collection or disclosure
    is implicitly reduced to a single-member check.
    """
    require(isinstance(blob,bytes) and 0<len(blob)<=audit.MAX_PACKAGE,"invalid or oversized evidence bytes")
    fingerprint=hashlib.sha256(blob).hexdigest()
    if expected_hash is not None:
        require(fingerprint==expected_hash,"trusted evidence fingerprint mismatch")
    obj=json.loads(blob,object_pairs_hook=removal.unique_keys)
    require(isinstance(obj,dict),"evidence must be an object")
    payload=obj.get("payload")
    fmt=payload.get("format") if isinstance(payload,dict) else obj.get("format")
    require(isinstance(fmt,str),"missing evidence format")
    snapshot=Snapshot(files=files)
    family,filename=route(source)
    if fmt in audit.REMOVAL_COVERAGE:
        require(family=="removal","evidence format is incompatible with current program")
        require(isinstance(payload,dict) and "csv_base64" not in payload,
                "in-memory verification requires detached evidence, not embedded CSV")
        removal.verify(blob,snapshot.read(filename),expected_hash)
        return audit._individual_summary(fmt,fingerprint,payload)
    if fmt==comparison.FORMAT:
        require(family=="comparison","evidence format is incompatible with current program")
        result=comparison.verify(blob,source,snapshot.read(filename))
        return audit._individual_summary(fmt,fingerprint,result)
    if fmt==provenance.FORMAT:
        require(family=="provenance","evidence format is incompatible with current program")
        result=provenance.verify_bytes(blob,source,snapshot.read)
        return audit._individual_summary(fmt,fingerprint,result)
    raise ValueError("in-memory verification supports individual detached evidence only; use the audit CLI for collections or disclosures")
