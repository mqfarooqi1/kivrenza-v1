"""Small explicit factorial experiment: data/source changes interact."""
import copy
from kvz_workflow import seal_workflow
from kvz_counterfactual import Endpoint


def fixture():
    contract=dict(limits=dict(timeout_ms=10000,max_work=2000,max_report_bytes=100000),
                  requires=[],ensures=[])
    spec=dict(limits=dict(timeout_ms=30000,max_package_bytes=100000),stages=[
        dict(id="original",program="source.kvz",
             input=dict(alias="data.csv",asset="data.csv"),contract=copy.deepcopy(contract)),
        dict(id="decision",program="decision.kvz",
             input=dict(alias="derived.csv",columns=["group","value"],
                        segments=[dict(stage="original",path="/result/answers/mean/values",
                                       fields=[{"key":True},{"path":""}])]),
             contract=copy.deepcopy(contract))])
    a={"source.kvz":b'from "data.csv"\nask mean of x by group\nis B below A?\n',
       "decision.kvz":b'from "derived.csv"\nask mean of value by group\nis B below A?\n',
       "data.csv":b'group,x,y\nA,10,10\nB,6,8\n'}
    b=dict(a,**{"source.kvz":a["source.kvz"].replace(b"of x",b"of y"),
                "data.csv":b'group,x,y\nA,10,10\nB,8,12\n'})
    factors=[dict(id="data",assets=["data.csv"],contracts=[]),
             dict(id="program",assets=["source.kvz"],contracts=[])]
    policy=dict(factors=factors,target=dict(stage="decision",measure="mean"),
                limits=dict(timeout_ms=120000,max_certificate_bytes=100000))
    return Endpoint(seal_workflow(spec,a),a),Endpoint(seal_workflow(spec,b),b),policy,spec
