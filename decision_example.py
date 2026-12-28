"""Synthetic robust choice example: adaptation vs buffer with uncertain demand."""
import copy
from kvz_workflow import seal_workflow
from kvz_counterfactual import Endpoint


def fixture():
    contract=dict(limits=dict(timeout_ms=10000,max_work=2000,max_report_bytes=100000),
                  requires=[],ensures=[])
    def stage(sid,program,asset):
        return dict(id=sid,program=program,input=dict(alias=asset,asset=asset),
                    contract=copy.deepcopy(contract))
    spec=dict(limits=dict(timeout_ms=30000,max_package_bytes=100000),stages=[
        stage("original","source.kvz","data.csv"),
        stage("reserve","reserve.kvz","buffer.csv"),
        dict(id="decision",program="decision.kvz",
             input=dict(alias="derived.csv",columns=["group","value"],
                  segments=[dict(stage=s,path="/result/answers/mean/values",
                                 fields=[{"key":True},{"path":""}]) for s in ("original","reserve")]),
             contract=copy.deepcopy(contract))])
    before={"source.kvz":b'from "data.csv"\nask mean of x by group\nis B below A?\n',
            "reserve.kvz":b'from "buffer.csv"\nask mean of value by group\nis B below A?\n',
            "decision.kvz":b'from "derived.csv"\nask sum of value by group\nis B below A?\n',
            "data.csv":b'group,x,y\nA,10,10\nB,8,4\n',
            "buffer.csv":b'group,value\nA,0\nB,0\n'}
    after=dict(before,**{"source.kvz":before["source.kvz"].replace(b"of x",b"of y"),
                          "data.csv":b'group,x,y\nA,10,10\nB,2,12\n',
                          "buffer.csv":b'group,value\nA,4\nB,0\n'})
    experiment=dict(factors=[
        dict(id="adapt",assets=["source.kvz"],contracts=[]),
        dict(id="buffer",assets=["buffer.csv"],contracts=[]),
        dict(id="demand",assets=["data.csv"],contracts=[])],
        target=dict(stage="decision",measure="sum"),
        limits=dict(timeout_ms=120000,max_certificate_bytes=100000))
    decision=dict(decisions=["adapt","buffer"],uncertainties=["demand"],
                  costs={"adapt":"1","buffer":"2"},
                  weights=[dict(enabled=[],weight="3/4"),dict(enabled=["demand"],weight="1/4")],
                  constraints=dict(max_cost="3",min_margin="1",require_holds=True),
                  objectives=["maximin","minimax_regret","expected_margin","min_cost"],
                  limits=dict(timeout_ms=120000,max_certificate_bytes=100000))
    return Endpoint(seal_workflow(spec,before),before),Endpoint(seal_workflow(spec,after),after),experiment,decision
