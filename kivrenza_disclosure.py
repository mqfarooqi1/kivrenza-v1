"""Selective disclosure of Kivrenza evidence collections (stdlib only).

Salted, domain-separated Merkle membership, with independent replay of
disclosed members. A trusted root is mandatory. Hidden members are not verified.
"""
import argparse
import base64
import binascii
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets

import kivrenza_collection as collection
import kivrenza_comparison_verify as comparison

FORMAT = "kivrenza.evidence-disclosure/1"
KEY_FORMAT = "kivrenza.disclosure-key/1"
RESULT_FORMAT = "kivrenza.disclosure-audit/1"
MAX_KEY = 32_000
MAX_DISCLOSURE = 20_000_000
require = collection.require
canonical = collection.canonical
digest = collection.digest
check_keys = collection.check_keys
identity = collection.identity
hash_value = collection.hash_value


def hash_parts(domain, *parts):
    h = sha256()
    h.update(("kivrenza.disclosure/1:" + domain + "\0").encode("ascii"))
    for part in parts:
        h.update(part)
    return h.hexdigest()


def dependency_hash(salt, deps):
    require(hash_value(salt), "invalid dependency salt")
    return hash_parts("dependencies", bytes.fromhex(salt), canonical(deps))


def leaf_hash(salt, content):
    require(hash_value(salt), "invalid member salt")
    return hash_parts("leaf", bytes.fromhex(salt), canonical(content))


def parent_hash(left, right):
    return hash_parts("node", bytes.fromhex(left), bytes.fromhex(right))


def root_hash(count, top):
    return hash_parts("root", count.to_bytes(2, "big"), bytes.fromhex(top))


def tree(leaves):
    count = len(leaves)
    require(1 <= count <= collection.MAX_MEMBERS and all(hash_value(v) for v in leaves),
            "invalid Merkle leaves")
    width = 1 << (count-1).bit_length()
    level = leaves + [hash_parts("padding", count.to_bytes(2,"big"), i.to_bytes(2,"big"))
                      for i in range(count, width)]
    levels = [level]
    while len(level) > 1:
        level = [parent_hash(level[i], level[i+1]) for i in range(0,len(level),2)]
        levels.append(level)
    return root_hash(count, level[0]), levels


def path_for(levels, index):
    siblings = []
    for level in levels[:-1]:
        siblings.append(level[index ^ 1])
        index //= 2
    return siblings


def check_path(root, count, index, leaf, siblings):
    require(type(count) is int and 1 <= count <= collection.MAX_MEMBERS
            and type(index) is int and 0 <= index < count, "invalid commitment count or index")
    require(isinstance(siblings,list) and len(siblings) == (count-1).bit_length()
            and all(hash_value(h) for h in siblings), "invalid Merkle proof path")
    current = leaf
    for sibling in siblings:
        current = parent_hash(sibling,current) if index & 1 else parent_hash(current,sibling)
        index //= 2
    require(root_hash(count,current) == root, "Merkle membership proof mismatch")


def private_seal(payload):
    return canonical(dict(payload,key_sha256=digest(canonical(payload)))) + b"\n"


def disclosure_seal(payload):
    return canonical(dict(payload,disclosure_sha256=digest(canonical(payload)))) + b"\n"


def read_collection(blob):
    """Validate the canonical collection structure without trusting it as replayed."""
    require(isinstance(blob,bytes) and 0 < len(blob) <= collection.MAX_COLLECTION,
            "collection size limit exceeded")
    obj = collection.object_from(blob)
    check_keys(obj,{"format","inputs","members","collection_sha256"},"invalid collection schema")
    require(obj["format"] == collection.FORMAT,"unsupported collection format")
    payload = {k:v for k,v in obj.items() if k!="collection_sha256"}
    require(blob == collection.seal(payload),"invalid canonical collection envelope")
    require(isinstance(obj["members"],list) and 1 <= len(obj["members"]) <= collection.MAX_MEMBERS,
            "invalid collection member count")
    require(isinstance(obj["inputs"],list) and 1 <= len(obj["inputs"]) <= 2*collection.MAX_MEMBERS,
            "invalid collection input anchors")
    anchors = {}
    for a in obj["inputs"]:
        validate_anchor(a)
        require(a["id"] not in anchors,"duplicate collection input anchor")
        anchors[a["id"]] = a
    ids = []
    used = set()
    total = 0
    for entry in obj["members"]:
        check_keys(entry,{"id","format","bindings","depends_on","evidence_sha256","evidence_base64"},
                   "invalid collection member")
        member = {k:v for k,v in entry.items() if k!="depends_on"}
        raw = decode_member(member)
        total += len(raw)
        require(total <= collection.MAX_MEMBER_TOTAL,"total member evidence size limit exceeded")
        ids.append(entry["id"])
        for kind,alias in entry["bindings"].items():
            require(alias in anchors and anchors[alias]["kind"] == kind,"invalid collection anchor binding")
            used.add(alias)
    require(ids == sorted(ids) and len(ids)==len(set(ids)),"noncanonical member IDs")
    require(used == set(anchors),"unused collection anchors")
    require([a["id"] for a in obj["inputs"]] == sorted(anchors),"noncanonical input anchors")
    collection.topological(obj["members"])
    require(all(m["depends_on"]==sorted(m["depends_on"]) for m in obj["members"]),
            "noncanonical dependency order")
    return obj, anchors


def validate_anchor(a):
    require(isinstance(a,dict),"invalid input anchor")
    keys = {"id","kind","sha256"}
    if a.get("kind") == "program":
        keys.add("module_sha256")
    check_keys(a,keys,"invalid input anchor schema")
    require(identity(a["id"]) and a["kind"] in ("csv","program") and hash_value(a["sha256"]),
            "invalid input anchor")
    if a["kind"]=="program":
        mods=a["module_sha256"]
        require(isinstance(mods,dict) and all(isinstance(k,str) and hash_value(v) for k,v in mods.items()),
                "invalid module anchor")


def decode_member(member):
    check_keys(member,{"id","format","bindings","evidence_sha256","evidence_base64"},"invalid disclosed member schema")
    require(identity(member["id"]) and isinstance(member["bindings"],dict)
            and all(identity(alias) for alias in member["bindings"].values()),"invalid member or bindings")
    encoded=member["evidence_base64"]
    require(isinstance(encoded,str) and len(encoded)<=4*((collection.MAX_MEMBER+2)//3),
            "invalid or oversized member encoding")
    try:
        raw=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error) as exc:
        raise ValueError("invalid member Base64") from exc
    require(base64.b64encode(raw).decode("ascii")==encoded and hash_value(member["evidence_sha256"])
            and digest(raw)==member["evidence_sha256"],"member encoding or fingerprint mismatch")
    fmt,kinds=collection.member_kind(raw)
    require(member["format"]==fmt and set(member["bindings"])==kinds,
            "member evidence format or input kinds differ")
    return raw


def leaf_content(entry,anchors,dependency_salt):
    member={k:v for k,v in entry.items() if k!="depends_on"}
    return dict(member=member,inputs=[anchors[a] for a in sorted(entry["bindings"].values())],
                dependency_commitment=dependency_hash(dependency_salt,entry["depends_on"]))


def create_commitment(blob, inputs):
    """Fully replay collection, then create a PRIVATE random-salt commitment key."""
    collection.verify_collection(blob,inputs)
    obj,anchors=read_collection(blob)
    salts=[]
    leaves=[]
    used=set()
    for entry in obj["members"]:
        item=dict(id=entry["id"],leaf_salt=secrets.token_hex(32),dependency_salt=secrets.token_hex(32))
        for salt in (item["leaf_salt"],item["dependency_salt"]):
            require(salt not in used,"random commitment salt collision")
            used.add(salt)
        salts.append(item)
        leaves.append(leaf_hash(item["leaf_salt"],leaf_content(entry,anchors,item["dependency_salt"])))
    root,_=tree(leaves)
    key=dict(format=KEY_FORMAT,collection_sha256=digest(blob),root=root,member_count=len(leaves),salts=salts)
    return private_seal(key)


def read_key(raw,obj,blob):
    require(isinstance(raw,bytes) and len(raw)<=MAX_KEY,"private key size limit exceeded")
    key=collection.object_from(raw)
    check_keys(key,{"format","collection_sha256","root","member_count","salts","key_sha256"},"invalid private key")
    require(key["format"]==KEY_FORMAT and key["collection_sha256"]==digest(blob)
            and hash_value(key["root"]) and type(key["member_count"]) is int
            and key["member_count"]==len(obj["members"]),"private key does not match collection")
    payload={k:v for k,v in key.items() if k!="key_sha256"}
    require(raw==private_seal(payload),"private key integrity mismatch")
    salts=key["salts"]
    require(isinstance(salts,list) and len(salts)==len(obj["members"]),"invalid private key salts")
    used=set()
    for item,entry in zip(salts,obj["members"]):
        check_keys(item,{"id","leaf_salt","dependency_salt"},"invalid private key salt entry")
        require(item["id"]==entry["id"] and hash_value(item["leaf_salt"])
                and hash_value(item["dependency_salt"]),"private key salt mismatch")
        for salt in (item["leaf_salt"],item["dependency_salt"]):
            require(salt not in used,"private key salts must be distinct")
            used.add(salt)
    return key


def disclose(blob, key_raw, selected):
    """Create a view of selected complete member evidence; no original inputs needed."""
    obj,anchors=read_collection(blob)
    key=read_key(key_raw,obj,blob)
    require(isinstance(selected,(list,tuple)) and 1 <= len(selected) <= len(obj["members"])
            and all(identity(i) for i in selected) and len(set(selected))==len(selected),
            "select distinct member IDs")
    selected=set(selected)
    require(selected <= {m["id"] for m in obj["members"]},"unknown selected member ID")
    contents=[leaf_content(m,anchors,s["dependency_salt"]) for m,s in zip(obj["members"],key["salts"])]
    leaves=[leaf_hash(s["leaf_salt"],content) for s,content in zip(key["salts"],contents)]
    root,levels=tree(leaves)
    require(root==key["root"],"private key commitment root mismatch")
    disclosures=[]
    for index,(entry,salt,content) in enumerate(zip(obj["members"],key["salts"],contents)):
        if entry["id"] not in selected:
            continue
        # Reveal the complete dependency list only if every dependency is
        # selected. Otherwise reveal no dependency IDs or dependency salt.
        opening=None
        if set(entry["depends_on"])<=selected:
            opening=dict(salt=salt["dependency_salt"],ids=entry["depends_on"])
        disclosures.append(dict(index=index,leaf_salt=salt["leaf_salt"],content=content,
                                siblings=path_for(levels,index),dependency_opening=opening))
    payload=dict(format=FORMAT,root=root,member_count=len(leaves),disclosures=disclosures)
    proof=disclosure_seal(payload)
    require(len(proof)<=MAX_DISCLOSURE,"disclosure size limit exceeded")
    return proof


def verify_disclosure(blob,inputs,trusted_root,expected_hash=None):
    """Verify membership against a trusted root and independently replay visible claims."""
    require(isinstance(blob,bytes) and 0 < len(blob)<=MAX_DISCLOSURE,"disclosure size limit exceeded")
    require(hash_value(trusted_root),"an independently trusted 64-hex commitment root is required")
    fingerprint=digest(blob)
    if expected_hash is not None:
        require(fingerprint==expected_hash,"trusted disclosure fingerprint mismatch")
    obj=collection.object_from(blob)
    check_keys(obj,{"format","root","member_count","disclosures","disclosure_sha256"},"invalid disclosure schema")
    require(obj["format"]==FORMAT and obj["root"]==trusted_root,"trusted commitment root mismatch")
    require(blob==disclosure_seal({k:v for k,v in obj.items() if k!="disclosure_sha256"}),
            "disclosure canonical envelope or checksum mismatch")
    count=obj["member_count"]
    require(type(count) is int and 1 <= count <= collection.MAX_MEMBERS,"invalid member count")
    rows=obj["disclosures"]
    require(isinstance(rows,list) and 1 <= len(rows)<=count,"invalid disclosed member count")
    records=[]
    anchors={}
    declared={}
    visible={}
    indices=[]
    total=0
    for row in rows:
        check_keys(row,{"index","leaf_salt","content","siblings","dependency_opening"},"invalid disclosure proof")
        content=row["content"]
        check_keys(content,{"member","inputs","dependency_commitment"},"invalid commitment leaf content")
        require(hash_value(content["dependency_commitment"]),"invalid dependency commitment")
        check_path(trusted_root,count,row["index"],leaf_hash(row["leaf_salt"],content),row["siblings"])
        indices.append(row["index"])
        member=content["member"]
        raw=decode_member(member)
        total+=len(raw)
        require(total<=collection.MAX_MEMBER_TOTAL,"total disclosed evidence size limit exceeded")
        ident=member["id"]
        require(ident not in visible,"duplicate disclosed member")
        visible[ident]=member
        needed=member["bindings"]
        items=content["inputs"]
        require(isinstance(items,list) and len(items)==len(needed),"invalid disclosed input anchors")
        unique={}
        for anchor in items:
            validate_anchor(anchor)
            alias=anchor["id"]
            require(alias not in unique and (alias not in anchors or anchors[alias]==anchor),
                    "duplicate or inconsistent disclosed input anchor")
            unique[alias]=anchor
            anchors[alias]=anchor
        require({a["id"]:a["kind"] for a in items}=={v:k for k,v in needed.items()}
                and [a["id"] for a in items]==sorted(unique),"disclosed anchors do not match bindings")
        opening=row["dependency_opening"]
        deps=None
        if opening is not None:
            check_keys(opening,{"salt","ids"},"invalid dependency opening")
            deps=opening["ids"]
            require(isinstance(deps,list) and all(identity(i) for i in deps)
                    and deps==sorted(set(deps)) and ident not in deps,"invalid opened dependencies")
            require(dependency_hash(opening["salt"],deps)==content["dependency_commitment"],
                    "dependency commitment mismatch")
        declared[ident]=deps
        records.append(dict(id=ident,evidence=raw,bindings=needed,depends_on=deps if deps is not None else []))
    require(indices==sorted(set(indices)),"duplicate or noncanonical disclosed proof indices")
    # Opened dependencies may only identify disclosed members. Omitted
    # dependency openings are unknown, not silently treated as absent.
    for ident,deps in declared.items():
        if deps is not None:
            require(set(deps)<=set(visible),"opened dependency refers to a hidden member")
    if len(rows)==count:
        require(all(deps is not None for deps in declared.values()),
                "complete disclosure requires every dependency opening")
    actual,results=collection.replay(records,inputs)
    require(canonical(actual["inputs"])==canonical([anchors[k] for k in sorted(anchors)]),
            "disclosed input anchors differ from replay")
    for entry in actual["members"]:
        member={k:v for k,v in entry.items() if k!="depends_on"}
        require(canonical(member)==canonical(visible[entry["id"]]),"disclosed member differs from replay")
    for result in results:
        result["depends_on"]=declared[result["id"]]
        result["dependency_opened"]=declared[result["id"]] is not None
    withheld=count-len(rows)
    return dict(format=RESULT_FORMAT,verified=True,evidence_format=FORMAT,root=trusted_root,
                verification_scope="disclosed-members-only",member_count=count,
                disclosed_member_count=len(rows),withheld_member_count=withheld,
                complete_disclosure=withheld==0,claim_count=sum(r["audit"]["claim_count"] for r in results),
                program_verified=all(r["audit"]["program_verified"] for r in results),
                inputs=dict(evidence_sha256=fingerprint,bindings=actual["inputs"]),
                coverage=["membership in independently supplied commitment root","disclosed members independently replayed",
                          "disclosed shared input fingerprints agree",
                          "opened dependency edges validated; unopened edges and hidden members not verified"],
                members=results)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_subparsers(dest="mode",required=True)
    p=modes.add_parser("commit",help="fully verify collection and create a PRIVATE salted key")
    p.add_argument("collection",type=Path)
    p.add_argument("key",type=Path)
    p.add_argument("--input",action="append",default=[],metavar="ID=PATH")
    s=modes.add_parser("select",help="create a disclosure from a collection and its private key")
    s.add_argument("collection",type=Path)
    s.add_argument("key",type=Path)
    s.add_argument("output",type=Path)
    s.add_argument("--member",action="append",required=True)
    v=modes.add_parser("verify",help="verify disclosed members against an independently trusted root")
    v.add_argument("disclosure",type=Path)
    v.add_argument("--root",required=True)
    v.add_argument("--input",action="append",default=[],metavar="ID=PATH")
    v.add_argument("--sha256")
    v.add_argument("--json",action="store_true")
    args=parser.parse_args()
    try:
        if args.mode=="commit":
            raw=comparison.read_limited(args.collection,collection.MAX_COLLECTION)
            blob=create_commitment(raw,collection.input_paths(args.input))
            # Exclusive creation; POSIX permissions are restricted to the
            # owner. Windows uses the containing directory's inherited ACL.
            fd=os.open(args.key,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_BINARY",0),0o600)
            with os.fdopen(fd,"wb") as out:
                out.write(blob)
            print("PRIVATE commitment key created. Do not share the key or original collection.")
            print("Commitment root " + collection.object_from(blob)["root"])
            return
        if args.mode=="select":
            blob=disclose(comparison.read_limited(args.collection,collection.MAX_COLLECTION),
                          comparison.read_limited(args.key,MAX_KEY),args.member)
            with args.output.open("xb") as out:
                out.write(blob)
            print("Selected evidence disclosed. Review the visible claims before sharing.")
            print("Disclosure SHA-256 "+digest(blob))
            return
        report=verify_disclosure(comparison.read_limited(args.disclosure,MAX_DISCLOSURE),
                                 collection.input_paths(args.input),args.root,args.sha256)
    except (ValueError,OSError,csv.Error,TypeError,KeyError,RecursionError,ArithmeticError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report,sort_keys=True,indent=2))
    else:
        print(f"Verified {report['disclosed_member_count']} disclosed member(s); "
              f"{report['withheld_member_count']} withheld member(s) not verified.")
        print("Commitment root "+report["root"])


if __name__=="__main__":
    main()
