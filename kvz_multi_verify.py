"""Independent checker for proof-carrying multi-row integer cuts."""
from fractions import Fraction
from math import ceil, floor, gcd, lcm
import json
import re
import time

from kvz_capabilities import CapabilityDenied, _json, canonical, sha256
from kvz_constraint_verify import (ConstraintModel, counts, summary, size, approved,
    Deadline, OptimizationDenied, require, MAX_PLAN, MAX_PROOF)

CERTIFICATE = "kivrenza.multi-constraint-proof/1"
MAX_CUTS = 24
MAX_BITS = 512
CUT_ID = re.compile(r"cut:[0-9]{3}")


def integer_form(a, cap, strict=False):
    """Equivalent inequality on the integer lattice; bounded exact arithmetic.

    Scale coefficients to integers and divide by their gcd. The resulting
    left hand side is integral, so a strict cap becomes ceil(cap)-1 and an
    inclusive cap becomes floor(cap). No rounding of coefficients occurs.
    """
    scale = 1
    for v in a:
        scale = lcm(scale, v.denominator)
        if scale.bit_length() > MAX_BITS:
            return None
    ints = tuple(int(v*scale) for v in a)
    common = gcd(*ints) or 1
    coeff = tuple(v//common for v in ints)
    bound = cap*scale/common
    rhs = ceil(bound)-1 if strict else floor(bound)
    if any(abs(v).bit_length() > MAX_BITS for v in (*coeff, rhs)):
        return None
    return coeff, rhs


class CutModel(ConstraintModel):
    def __init__(self, obj):
        super().__init__(obj)
        self.original = frozenset(self.rules)
        self.forms = {}
        self.support = {}
        for name, (a, cap, strict) in self.rules.items():
            form = integer_form(a, cap, strict)
            if form is not None:
                self.forms[name] = form
            self.support[name] = frozenset((name,))
        self.cut_ids = []

    def combine(self, sources):
        """Validate positive rational multipliers and derive the exact row."""
        require(isinstance(sources,list) and 2 <= len(sources) <= 3, "invalid_cut_sources")
        names = []
        coeff = [Fraction(0)]*len(self.names)
        rhs = Fraction(0)
        support = set()
        for src in sources:
            require(isinstance(src,dict) and set(src) == {"row","multiplier"}
                    and isinstance(src["row"],str) and src["row"] in self.forms
                    and isinstance(src["multiplier"],str) and len(src["multiplier"]) <= 160, "invalid_cut_sources")
            name = src["row"]
            try:
                weight = Fraction(src["multiplier"])
            except (ValueError, ZeroDivisionError):
                raise OptimizationDenied("invalid_cut_multiplier") from None
            require(weight > 0 and str(weight) == src["multiplier"]
                    and weight.numerator.bit_length() <= MAX_BITS and weight.denominator.bit_length() <= MAX_BITS,
                    "invalid_cut_multiplier")
            names.append(name)
            a, cap = self.forms[name]
            coeff = [x + weight*y for x,y in zip(coeff,a)]
            rhs += weight*cap
            support.update(self.support[name])
        require(names == sorted(set(names)), "invalid_cut_sources")
        form = integer_form(tuple(coeff), rhs)
        require(form is not None, "cut_arithmetic_limit")
        return form, frozenset(support)

    def payload(self, name, sources, form):
        a, cap = form
        return dict(id=name,sources=sources,coefficients={k:str(v) for k,v in zip(self.names,a) if v},upper=str(cap))

    def add_cut(self, payload):
        require(isinstance(payload,dict) and set(payload) == {"id","sources","coefficients","upper"}
                and isinstance(payload["id"],str) and CUT_ID.fullmatch(payload["id"]) is not None
                and payload["id"] not in self.rules and len(self.cut_ids) < MAX_CUTS
                and (not self.cut_ids or payload["id"] > self.cut_ids[-1]), "invalid_cut_id")
        name = payload["id"]
        form, support = self.combine(payload["sources"])
        require(canonical(payload) == canonical(self.payload(name,payload["sources"],form)), "invalid_cut_derivation")
        self.forms[name] = form
        self.support[name] = support
        self.cut_ids.append(name)
        a = tuple(Fraction(x) for x in form[0])
        cap = Fraction(form[1])
        self.rules[name] = (a,cap,False)
        # Also strengthen the exact fractional resource relaxations used for
        # objective bounds. This order is reproduced from the certificate.
        self.rows.append((name,a,cap))
        per_gain = []
        for g in self.gains:
            directed = tuple(x if y >= 0 else -x for x,y in zip(g,a))
            order = tuple(sorted((i for i,x in enumerate(directed) if x > 0),
                     key=lambda i:(a[i] != 0,-directed[i]/abs(a[i]) if a[i] else 0,i)))
            per_gain.append((directed,order))
        self.orders.append(per_gain)

    def eligible(self, originals):
        return set(originals) | {k for k in self.cut_ids if self.support[k] <= originals}

    def roots(self, used):
        return set().union(*(self.support[k] for k in used))


def verify_multi(raw, approval, *, trusted_sha256, cancel_event=None):
    start = time.monotonic()
    obj = approved(approval,trusted_sha256)
    limits = obj["limits"]
    deadline = Deadline(start,limits["timeout_ms"],cancel_event)
    require(type(raw) is bytes and 0 < len(raw) <= limits["max_proof_bytes"],"multi_proof_limit")
    deadline.check()
    try:
        cert = _json(raw)
        require(canonical(cert) == raw, "invalid_multi_proof")
    except (CapabilityDenied, ValueError, TypeError, RecursionError):
        raise OptimizationDenied("invalid_multi_proof") from None
    require(isinstance(cert,dict) and set(cert) == {"schema","model_sha256","status","winner","core","cuts","proof","summary"}
            and cert["schema"] == CERTIFICATE and cert["model_sha256"] == trusted_sha256,"invalid_multi_proof")
    model = CutModel(obj)
    cuts, proof = cert["cuts"], cert["proof"]
    require(isinstance(cuts,list) and len(cuts) <= MAX_CUTS and isinstance(proof,list)
            and proof and len(cuts)+len(proof) <= limits["max_nodes"],"multi_node_limit")
    for cut in cuts:
        deadline.check()
        model.add_cut(cut)
    core = cert["core"]
    if cert["status"] == "optimal":
        require(core is None and cert["winner"] is not None,"invalid_constraint_status")
        winner = model.read_winner(cert["winner"])
        best = model.score(winner)
        active = set(model.rules)
    elif cert["status"] == "infeasible":
        require(cert["winner"] is None and isinstance(core,dict) and set(core) == {"rows","removal_witnesses"},"invalid_conflict_core")
        rows,witnesses = core["rows"],core["removal_witnesses"]
        require(isinstance(rows,list) and rows and all(isinstance(k,str) and k in model.original for k in rows)
                and rows == sorted(set(rows)) and isinstance(witnesses,dict) and witnesses.keys() == set(rows),"invalid_conflict_core")
        originals = set(rows)
        active = model.eligible(originals)
        require(set(model.cut_ids) <= active,"cut_outside_core")
        best = None
        for name,witness in witnesses.items():
            deadline.check()
            x = model.vector(witness)
            require(not model.holds(name,x) and all(model.holds(k,x) for k in originals-{name}),"invalid_conflict_witness")
    else:
        raise OptimizationDenied("invalid_constraint_status")
    stack = [model.initial]
    nodes,covered = counts(),counts()
    for node in proof:
        deadline.check()
        require(stack and isinstance(node,dict) and isinstance(node.get("kind"),str) and node["kind"] in nodes,"invalid_constraint_partition")
        box=stack.pop()
        kind=node["kind"]
        nodes[kind]+=1
        if kind=="split":
            stack.extend(reversed(model.children(box,node)))
        elif kind=="tighten":
            new=model.tighten_box(box,node,active)
            covered[kind]+=size(box)-size(new)
            stack.append(new)
        else:
            if kind=="conflict":
                require(set(node)=={"kind","row"} and isinstance(node["row"],str) and node["row"] in active
                        and model.contradiction(box,node["row"]),"invalid_constraint_conflict")
            elif kind=="objective":
                require(best is not None and set(node)=={"kind","bound"},"invalid_constraint_objective")
                failure,states=model.resource_states(box)
                require(failure is None,"invalid_constraint_objective")
                _,optimistic,payload=model.bounds(box,states)
                require(optimistic<=best and canonical(node["bound"])==canonical(payload),"invalid_constraint_objective")
            else:
                require(best is not None and set(node)=={"kind"} and size(box)==1,"invalid_constraint_leaf")
                x=tuple(lo for lo,_ in box)
                require(not model.feasible(x) or model.score(x)<=best,"constraint_leaf_beats_winner")
            covered[kind]+=size(box)
    require(not stack and sum(covered.values())==size(model.initial),"invalid_constraint_partition")
    stats=summary(model,nodes,covered)
    stats["derived_cuts"]=len(cuts)
    stats["certificate_nodes"]=len(cuts)+len(proof)
    require(canonical(stats)==canonical(cert["summary"]),"invalid_constraint_summary")
    deadline.check()
    return dict(verified=True,status=cert["status"],certificate_sha256=sha256(raw),
                winner=cert["winner"],core=core,cuts=cuts,summary=stats)


def main():
    import argparse
    from pathlib import Path
    from kvz_capabilities import _read
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("approval",type=Path)
    p.add_argument("certificate",type=Path)
    p.add_argument("--trust-sha256",required=True)
    a=p.parse_args()
    try:
        print(json.dumps(verify_multi(_read(a.certificate,MAX_PROOF),_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256),indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:
        p.error(str(exc))


if __name__=="__main__":
    main()
