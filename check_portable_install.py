"""Build a wheel and verify portable evidence or the full installed reference suite."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import kivrenza_evidence as evidence
from kivrenza_comparison_verify import digest

ROOT=Path(__file__).resolve().parent
VERSION = "1.0.0"
CASES=(("reversal.kvz","reversal.csv"),("retain.kvz","threshold.csv"),
       ("people.kvz","visits.csv"),("paired.kvz","paired.csv"),
       ("ask.kvz","appointments.csv"),("expression_history.kvz",None))


def run(args,cwd):
    result=subprocess.run(args,cwd=cwd,capture_output=True,text=True)
    if result.returncode:
        raise RuntimeError(result.stdout+"\n"+result.stderr)
    return result.stdout


def reference_install(wheel, root, with_interop):
    """Stage only reference inputs and test code beside normally installed modules."""
    env = root/"reference-env"
    run([sys.executable, "-I", "-m", "venv", str(env)], root)
    scripts = env/("Scripts" if os.name == "nt" else "bin")
    python = scripts/("python.exe" if os.name == "nt" else "python")
    options = ["--only-binary=:all:"] if with_interop else ["--no-index", "--no-deps"]
    specification = str(wheel)+"[data]" if with_interop else str(wheel)
    run([str(python), "-I", "-m", "pip", "install", "--disable-pip-version-check",
         *options, specification], root)
    site = Path(run([str(python), "-I", "-c",
                     'import sysconfig; print(sysconfig.get_path("purelib"))'], root).strip())
    patterns = ("test_*.py", "*_audit.py", "*_example.py", "benchmark_*.py", "*.kvz", "*.csv", "*.R", "*.sql",
                "*.example.json", "*_audit_results.json", "*.evidence.json")
    names = {"SPEC.md", "README.md", "LICENSE", "measure_cases.json", "short_cases.json",
             "benchmark_guard_results.json", "benchmark_quantiles_results.json",
             "collection.manifest.json", "release_candidate.json", "reference_results.json", "reference_checks.py"}
    for pattern in patterns:
        names.update(p.name for p in ROOT.glob(pattern) if p.is_file() and p.name != "kivrenza_audit.py")
    for name in sorted(names):
        destination = site/name
        if destination.exists():
            raise RuntimeError(f"Reference file would replace installed content: {name}")
        shutil.copyfile(ROOT/name, destination)
    editor = site/"vscode"
    editor.mkdir()
    for path in ROOT.joinpath("vscode").glob("test*.js"):
        shutil.copyfile(path, editor/path.name)
    shutil.copyfile(ROOT/"vscode"/f"kivrenza-language-{VERSION}.vsix", editor/"release.vsix")
    environment = {key: value for key, value in os.environ.items() if not key.upper().startswith("PYTHON")}
    entry = scripts/("kivrenza.exe" if os.name == "nt" else "kivrenza")
    command = [str(python), "-I", "-B", "-m", "reference_checks", "--entry", str(entry), "--version", VERSION]
    if with_interop:
        command.append("--require-interop")
    subprocess.run(command, cwd=site, env=environment, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--references", action="store_true", help="replay all reference results in a fresh installation")
    parser.add_argument("--with-interop", action="store_true", help="require R and a test PostgreSQL DSN; install data extras")
    args = parser.parse_args()
    if args.with_interop and not args.references:
        parser.error("--with-interop requires --references")
    # Keep Windows launcher and staged fixture paths below the legacy path limit.
    staging = ROOT if os.name == "nt" and args.references else None
    with TemporaryDirectory(prefix=".kvz-release-", dir=staging) as folder:
        root=Path(folder)
        src=root/"source";src.mkdir()
        wheel_dir=root/"wheels";wheel_dir.mkdir()
        target=root/"installed";target.mkdir()
        fixtures=root/"fixtures";fixtures.mkdir()
        for path in [*ROOT.glob("*.py"),ROOT/"pyproject.toml",ROOT/"README.md",ROOT/"LICENSE"]:
            shutil.copyfile(path,src/path.name)
        shutil.copytree(ROOT/"kivrenza_play",src/"kivrenza_play",ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
        # Build directly into the short-lived wheel directory. This avoids
        # pip's deeply nested ephemeral wheel-cache paths on Windows.
        run([sys.executable,"-c",
             "import sys; from setuptools import build_meta; build_meta.build_wheel(sys.argv[1])",
             str(wheel_dir)],src)
        wheels=list(wheel_dir.glob("*.whl"))
        if len(wheels)!=1:
            raise RuntimeError("expected exactly one built wheel")
        run([sys.executable,"-m","pip","install","--no-index","--no-deps",
             "--disable-pip-version-check","--target",str(target),str(wheels[0])],root)
        expected={}
        for program,csv in CASES:
            shutil.copyfile(ROOT/program,fixtures/program)
            if csv:
                shutil.copyfile(ROOT/csv,fixtures/csv)
            expected[program]=digest(evidence.export(ROOT/program))
        for name in ("workflow_totals.kvz","workflow_merge.kvz","workflow.example.json","integer.example.json","constraint.example.json","multi.example.json","decomposition.example.json","separator.example.json","junction.example.json","sensitivity.example.json","regions.example.json","adaptive.example.json","cost.example.json","workload.example.json","shift.example.json","guard.example.json","holdout.example.json"):
            shutil.copyfile(ROOT/name,fixtures/name)
        # -I -S excludes installed site packages and checkout imports.
        code=r"""
import json,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import kivrenza_evidence as evidence
import kivrenza_audit as audit
import kivrenza_play as play
from importlib.metadata import version
target=Path(sys.argv[1]).resolve()
fixtures=Path(sys.argv[2])
cases=json.loads(sys.argv[3])
expected=json.loads(sys.argv[4])
assert Path(evidence.__file__).resolve().parent==target
assert version("kivrenza-lang-prototype")=="1.0.0"
for program,csv in cases:
    path=fixtures/program
    raw=path.read_bytes()
    files={csv:(fixtures/csv).read_bytes()} if csv else {}
    blob=evidence.export(path)
    assert evidence.comparison.digest(blob)==expected[program]
    assert evidence.export_bytes(raw,files)==blob
    checked=evidence.verify_bytes(blob,raw,files)
    assert checked==audit.audit(blob,program=path if checked["program_verified"] else None,
                                csv_path=fixtures/csv if csv else None)
    request={"source":play.GALLERY["examples"][program],"action":"export-evidence"}
    out=play.evidence_action(request)["evidence"]
    assert play.evidence_action(dict(request,action="verify-evidence",evidence=out))["audit"]["verified"]
    print(program,checked["evidence_format"],"verified")
from kvz_guard import guarded_run
from kivrenza import run
guarded=guarded_run(fixtures/"ask.kvz",max_work=1000,timeout_ms=10000)
assert guarded["status"]=="completed" and guarded["report"]==run(fixtures/"ask.kvz")
stopped=guarded_run(fixtures/"ask.kvz",max_work=0,timeout_ms=10000)
assert stopped["status"]=="interrupted" and "report" not in stopped
print("Installed guard completion and interruption verified")
from kvz_capabilities import grant,run_capability,sha256,verify_receipt
source=(fixtures/"ask.kvz").read_bytes()
files={"appointments.csv":(fixtures/"appointments.csv").read_bytes()}
manifest=grant(source,files)
allowed=run_capability(source,files,manifest,trusted_sha256=sha256(manifest),max_work=1000)
assert allowed["status"]=="completed" and allowed["report"]==run(fixtures/"ask.kvz")
assert verify_receipt(allowed["capability_receipt"],manifest,allowed["report"],sha256(manifest))
denied=run_capability(source,{},manifest,trusted_sha256=sha256(manifest))
assert denied["status"]=="rejected" and "report" not in denied
print("Installed capability grant, receipt and denial verified")
from kvz_execution_contract import seal_contract,run_contract,verify_contract_receipt
policy={"limits":{"timeout_ms":10000,"max_work":1000,"max_report_bytes":100000},
        "requires":[{"id":"schema","kind":"csv","alias":"appointments.csv",
            "columns":{"year":"integer","days":"decimal"},"allow_extra":False,
            "min_rows":6,"max_rows":6,"unique":[]}],
        "ensures":[{"id":"claim","path":"/answers/mean/holds","op":"eq","value":True}]}
contract=seal_contract(manifest,policy)
checked=run_contract(source,files,manifest,contract,trusted_sha256=sha256(contract))
assert checked["status"]=="completed" and checked["report"]==allowed["report"]
assert verify_contract_receipt(checked["contract_receipt"],contract,manifest,source,
    files,checked["report"],checked["capability_receipt"],sha256(contract))
policy["ensures"][0]["value"]=False
contract=seal_contract(manifest,policy)
denied=run_contract(source,files,manifest,contract,trusted_sha256=sha256(contract))
assert denied["status"]=="rejected" and "report" not in denied
print("Installed contract completion, receipt and refusal verified")
from kvz_workflow import seal_workflow,run_workflow,verify_workflow
workflow_assets={k:(fixtures/k).read_bytes() for k in
    ("ask.kvz","appointments.csv","workflow_totals.kvz","workflow_merge.kvz")}
workflow_spec=json.loads((fixtures/"workflow.example.json").read_text(encoding="utf8"))
workflow_plan=seal_workflow(workflow_spec,workflow_assets)
result=run_workflow(workflow_plan,workflow_assets,trusted_sha256=sha256(workflow_plan))
assert result["status"]=="completed"
assert verify_workflow(result["package"],workflow_plan,workflow_assets,
                       trusted_sha256=sha256(workflow_plan))["handoff_segments"]==3
print("Installed workflow execution and independent reconstruction verified")
from kvz_workflow import IncrementalWorkflow
session=IncrementalWorkflow()
cold=session.run(workflow_plan,workflow_assets,trusted_sha256=sha256(workflow_plan))
warm=session.run(workflow_plan,workflow_assets,trusted_sha256=sha256(workflow_plan))
assert cold["computed"]==3 and warm["reused"]==3
assert cold["package"]==warm["package"]==result["package"]
changed=dict(workflow_assets, **{"appointments.csv":workflow_assets["appointments.csv"].replace(b"2025,18",b"2025,16").replace(b"2025,22",b"2025,24")})
changed_plan=seal_workflow(workflow_spec,changed)
refresh=session.run(changed_plan,changed,trusted_sha256=sha256(changed_plan))
assert refresh["computed"]==1 and refresh["reused"]==2
assert verify_workflow(refresh["package"],changed_plan,changed,
                       trusted_sha256=sha256(changed_plan))["verified"]
print("Installed incremental workflow cold, warm and early cutoff verified")
from kvz_revision import Revision,certify_revision,verify_revision
before=Revision(workflow_plan,workflow_assets,cold["package"],sha256(workflow_plan))
after=Revision(changed_plan,changed,refresh["package"],sha256(changed_plan))
certificate=certify_revision(before,after)
assert verify_revision(certificate,before,after)["verified"]
stages={v["id"]:v for v in json.loads(certificate)["stages"]}
assert stages["original"]["evaluation_changes"]==["input"]
assert stages["merge"]["reuse_eligible"] and list(stages["merge"]["changes"])==["lineage"]
assert stages["original"]["comparison"]["values_changed"]==["p90"]
print("Installed certified revision exact comparison and independent verification passed")
from kvz_counterfactual import Endpoint,seal_experiment,run_experiment,verify_experiment
import copy
policy={"limits":{"timeout_ms":10000,"max_work":2000,"max_report_bytes":100000},"requires":[],"ensures":[]}
design={"limits":{"timeout_ms":30000,"max_package_bytes":100000},"stages":[
    {"id":"original","program":"source.kvz","input":{"alias":"data.csv","asset":"data.csv"},"contract":copy.deepcopy(policy)},
    {"id":"decision","program":"decision.kvz","input":{"alias":"derived.csv","columns":["group","value"],
     "segments":[{"stage":"original","path":"/result/answers/mean/values","fields":[{"key":True},{"path":""}]}]},
     "contract":copy.deepcopy(policy)}]}
old_assets={"source.kvz":b'from "data.csv"\nask mean of x by group\nis B below A?\n',
            "decision.kvz":b'from "derived.csv"\nask mean of value by group\nis B below A?\n',
            "data.csv":b'group,x,y\nA,10,10\nB,6,8\n'}
new_assets=dict(old_assets,**{"source.kvz":old_assets["source.kvz"].replace(b"of x",b"of y"),
                              "data.csv":b"group,x,y\nA,10,10\nB,8,12\n"})
old=Endpoint(seal_workflow(design,old_assets),old_assets)
new=Endpoint(seal_workflow(design,new_assets),new_assets)
experiment={"factors":[{"id":"data","assets":["data.csv"],"contracts":[]},
                       {"id":"program","assets":["source.kvz"],"contracts":[]}],
            "target":{"stage":"decision","measure":"mean"},
            "limits":{"timeout_ms":120000,"max_certificate_bytes":100000}}
approval=seal_experiment(old,new,experiment)
cert=run_experiment(approval,old,new,trusted_sha256=sha256(approval))
assert verify_experiment(cert,approval,old,new,trusted_sha256=sha256(approval))["scenarios"]==4
assert json.loads(cert)["attribution"]["minimal_flip_sets"]==[["data","program"]]
print("Installed factorial counterfactual execution and independent verification passed")
from kvz_decision import seal_decision,synthesize_decision,verify_decision
decision_spec={"decisions":["program"],"uncertainties":["data"],"costs":{"program":"1"},
               "weights":[{"enabled":[],"weight":"1/2"},{"enabled":["data"],"weight":"1/2"}],
               "constraints":{"max_cost":"1","min_margin":"0","require_holds":True},
               "objectives":["maximin","minimax_regret","expected_margin","min_cost"],
               "limits":{"timeout_ms":120000,"max_certificate_bytes":100000}}
decision_policy=seal_decision(approval,decision_spec)
decision_cert=synthesize_decision(decision_policy,approval,cert,old,new,trusted_sha256=sha256(decision_policy))
decision_check=verify_decision(decision_cert,decision_policy,approval,cert,old,new,trusted_sha256=sha256(decision_policy))
assert decision_check["verified"] and decision_check["selected_mask"]==0
assert json.loads(decision_cert)["candidates"][1]["feasible"] is False
print("Installed robust decision optimality and independent verification passed")
from kvz_optimize import solve_optimization
from kvz_optimize_verify import seal_optimization,verify_optimization
model={"items":[{"id":f"choice-{i:02d}","cost":"1",
                 "effects":{"normal":str(2*(32-i)),"stress":str(32-i)}} for i in range(32)],
       "scenarios":[{"id":"normal","baseline":"0","weight":"3/4","floor":"0","require_positive":False},
                    {"id":"stress","baseline":"-1","weight":"1/4","floor":"0","require_positive":False}],
       "budget":"8","limits":{"timeout_ms":120000,"max_nodes":20000,"max_proof_bytes":1000000}}
approval=seal_optimization(model)
proof=solve_optimization(approval,trusted_sha256=sha256(approval))
checked=verify_optimization(proof,approval,trusted_sha256=sha256(approval))
assert checked["verified"] and checked["selected_mask"]==255
assert checked["summary"]["assignments"]==2**32 and checked["summary"]["tree_nodes"]==65
print("Installed scalable optimization and independent proof verification passed")
from kvz_integer import solve_integer
from kvz_integer_verify import seal_integer,verify_integer
integer_model=json.loads((fixtures/"integer.example.json").read_text(encoding="utf8"))
integer_plan=seal_integer(integer_model)
integer_proof=solve_integer(integer_plan,trusted_sha256=sha256(integer_plan))
integer_checked=verify_integer(integer_proof,integer_plan,trusted_sha256=sha256(integer_plan))
assert integer_checked["verified"] and integer_checked["winner"]["maximin"]=="119"
assert integer_checked["summary"]["assignments"]==2*11**12
print("Installed bounded integer decisions and independent proof verification passed")
from kvz_constraint import solve_constraints
from kvz_constraint_verify import verify_constraints
conflict_model=json.loads((fixtures/"constraint.example.json").read_text(encoding="utf8"))
conflict_plan=seal_integer(conflict_model)
conflict_proof=solve_constraints(conflict_plan,trusted_sha256=sha256(conflict_plan))
conflict_checked=verify_constraints(conflict_proof,conflict_plan,trusted_sha256=sha256(conflict_plan))
assert conflict_checked["status"]=="infeasible"
assert conflict_checked["core"]["rows"]==["budget","constraint:activation:upper","positive:demand"]
from importlib.metadata import metadata,files
assert metadata("kivrenza-lang-prototype")["License-Expression"]=="LicenseRef-Kivrenza-Private"
assert any(str(p).endswith("/licenses/LICENSE") for p in files("kivrenza-lang-prototype"))
print("Installed certified conflict diagnosis, independent proof, and licence metadata passed")
from kvz_multi import solve_multi
from kvz_multi_verify import verify_multi
multi_model=json.loads((fixtures/"multi.example.json").read_text(encoding="utf8"))
multi_plan=seal_integer(multi_model)
multi_proof=solve_multi(multi_plan,trusted_sha256=sha256(multi_plan))
multi_checked=verify_multi(multi_proof,multi_plan,trusted_sha256=sha256(multi_plan))
assert multi_checked["status"]=="infeasible"
assert multi_checked["summary"]["proof_nodes"]==1 and multi_checked["summary"]["derived_cuts"]==2
assert multi_checked["core"]["rows"]==["constraint:xy:upper","constraint:xz:upper","constraint:yz:upper","floor:demand"]
print("Installed certified multi-row cuts, dependency checking and independent proof passed")
from kvz_decompose import solve_decomposition
from kvz_decompose_verify import verify_decomposition
decomposition_model=json.loads((fixtures/"decomposition.example.json").read_text(encoding="utf8"))
decomposition_plan=seal_integer(decomposition_model)
decomposition_proof=solve_decomposition(decomposition_plan,trusted_sha256=sha256(decomposition_plan))
decomposition_checked=verify_decomposition(decomposition_proof,decomposition_plan,trusted_sha256=sha256(decomposition_plan))
assert decomposition_checked["status"]=="optimal"
assert decomposition_checked["summary"]["components"]==12
assert decomposition_checked["winner"]["maximin"]=="12"
assert decomposition_checked["summary"]["assignments"]==2**24
print("Installed certified component frontiers and global composition passed")
from kvz_separator import solve_separator
from kvz_separator_verify import verify_separator
separator_model=json.loads((fixtures/"separator.example.json").read_text(encoding="utf8"))
separator_plan=seal_integer(separator_model)
separator_proof=solve_separator(separator_plan,trusted_sha256=sha256(separator_plan))
separator_checked=verify_separator(separator_proof,separator_plan,trusted_sha256=sha256(separator_plan))
assert separator_checked["status"]=="optimal"
assert separator_checked["summary"]["separator"]==["hub-a","hub-b"]
assert separator_checked["summary"]["reused_contexts"]==11
assert separator_checked["winner"]["maximin"]=="16"
print("Installed certified separator coverage and reusable conditional frontiers passed")
from kvz_junction import solve_junction
from kvz_junction_verify import verify_junction
junction_model=json.loads((fixtures/"junction.example.json").read_text(encoding="utf8"))
junction_plan=seal_integer(junction_model)
junction_proof=solve_junction(junction_plan,trusted_sha256=sha256(junction_plan))
junction_checked=verify_junction(junction_proof,junction_plan,trusted_sha256=sha256(junction_plan))
assert junction_checked["status"]=="optimal"
assert junction_checked["summary"]["induced_width"]==2
assert junction_checked["summary"]["tree_depth"]>6
assert junction_checked["winner"]["maximin"]=="10"
print("Installed hierarchical junction-tree frontier certificates passed")
from kvz_repair import repair_junction
from kvz_repair_verify import verify_repair
junction_model["constraints"][0]["max"]="11/10"
revised_plan=seal_integer(junction_model)
repair_args=dict(old_trusted_sha256=sha256(junction_plan),trusted_sha256=sha256(revised_plan))
delta,full=repair_junction(junction_plan,junction_proof,revised_plan,**repair_args)
reconstructed,repair_checked=verify_repair(delta,junction_plan,junction_proof,revised_plan,**repair_args)
assert reconstructed==full and repair_checked["verified"] and repair_checked["summary"]["work_reused"]>0
assert repair_checked["winner"]==junction_checked["winner"]
print("Installed incremental repair and independent full-proof reconstruction passed")
from kvz_sensitivity import solve_sensitivity
from kvz_sensitivity_verify import seal_sensitivity,verify_sensitivity,query_sensitivity
family=json.loads((fixtures/"sensitivity.example.json").read_text(encoding="utf8"))
family_plan=seal_sensitivity(family)
envelope_proof=solve_sensitivity(family_plan,trusted_sha256=sha256(family_plan))
envelope_checked=verify_sensitivity(envelope_proof,family_plan,trusted_sha256=sha256(family_plan))
assert envelope_checked["verified"] and envelope_checked["summary"]["knots"]==9
assert envelope_checked["summary"]["distinct_winners"]==8
assert envelope_checked["summary"]["assignments"]==2**25
queried=query_sensitivity(envelope_proof,family_plan,"5/24",trusted_sha256=sha256(family_plan))
assert queried["winner"]["maximin"]=="91/12" and queried["region"]["kind"]=="open"
print("Installed exact continuous sensitivity envelope and independent interval verification passed")
from kvz_regions import solve_regions
from kvz_regions_verify import seal_regions,verify_regions,query_regions
region_plan=seal_regions(json.loads((fixtures/"regions.example.json").read_bytes()))
region_args=dict(trusted_sha256=sha256(region_plan))
region_proof=solve_regions(region_plan,**region_args)
stats=verify_regions(region_proof,region_plan,**region_args)["summary"]
assert stats["assignments"]==2**25 and stats["area_cells"]>1 and stats["distinct_winners"]>1
left=query_regions(region_proof,region_plan,"1/4","0",**region_args)
right=query_regions(region_proof,region_plan,"0","1",**region_args)
assert left["budget"]==right["budget"]=="9" and left["winner"]["values"]!=right["winner"]["values"]
print("Installed two-parameter proof, region checker and independent-axis queries passed")
from kvz_resilience import solve_resilience
from kvz_resilience_verify import verify_resilience
resilience_args=dict(origin=("1/3","1/3"),**region_args)
proof=solve_resilience(region_plan,region_proof,**resilience_args)
result=verify_resilience(proof,region_plan,region_proof,**resilience_args)
assert result["verified"] and result["result"]["status"]=="infimum"
assert result["result"]["radius"]=="0" and result["result"]["witness_decision"]!=result["origin_decision"]
print("Installed decision resilience and independent distance verification passed")
from kvz_regret import solve_regret
from kvz_regret_verify import verify_regret
proof=solve_regret(region_plan,region_proof,**region_args)
result=verify_regret(proof,region_plan,region_proof,**region_args)
assert result["verified"] and result["result"]["status"]=="maximum"
assert result["result"]["worst_regret"]=="10" and len(result["evidence"])==50
print("Installed minimax regret and independent bound verification passed")
from kvz_adaptive import solve_policy
from kvz_adaptive_verify import verify_policy
plan=seal_regions(json.loads((fixtures/"adaptive.example.json").read_bytes()))
args=dict(trusted_sha256=sha256(plan))
regions=solve_regions(plan,**args)
proof=solve_policy(plan,regions,**args)
policy=verify_policy(proof,plan,regions,observation="7/15",**args)
assert policy["verified"] and policy["decision"]["values"]=={"a":1,"b":0}
assert policy["result"]["worst_regret"]=="1/3" and policy["result"]["improvement"]=="5/3"
print("Installed adaptive threshold policy and checked observation passed")
noisy=dict(x_error=("1/10","1/20"),**args)
proof=solve_policy(plan,regions,**noisy)
rule=verify_policy(proof,plan,regions,observation="53/120",**noisy)
assert rule["result"]["worst_regret"]=="17/24" and rule["decision"]["side"]=="left"
partial=verify_policy(proof,plan,regions,interval=("x","2/5","1/2"),**noisy)
assert partial["decision"]["true_range"]==["7/20","3/5"] and partial["decision"]["worst_regret"]=="11/12"
assert verify_policy(proof,plan,regions,missing=True,**noisy)["decision"]["status"]=="fallback"
print("Installed bounded errors, partial readings and fallback passed")
from kvz_precision import solve_precision
from kvz_precision_verify import verify_precision
precision_args=dict(max_regret="1",**args)
proof=solve_precision(plan,regions,**precision_args)
exact=verify_precision(proof,plan,regions,check_scale="2/15",**precision_args)
assert exact["verified"] and exact["result"]["scale"]=="2/15"
assert exact["policy"]["accepted"] and exact["policy"]["threshold"]=="7/15"
assert not verify_precision(proof,plan,regions,check_scale="1/7",**precision_args)["policy"]["accepted"]
print("Installed precision discovery and sensor limit checks passed")
from kvz_sequential import solve_sequential
from kvz_sequential_verify import verify_sequential
seq_args=dict(max_regret="0",**args)
proof=solve_sequential(plan,regions,**seq_args)
start=verify_sequential(proof,plan,regions,**seq_args)
assert start["verified"] and start["step"]["axis"]=="x"
assert verify_sequential(proof,plan,regions,x="2/5",**seq_args)["step"]["action"]=="decide"
assert verify_sequential(proof,plan,regions,x="1/2",**seq_args)["step"]["axis"]=="y"
end=verify_sequential(proof,plan,regions,x="1/2",y="0",**seq_args)
assert end["step"]["values"]=={"a":0,"b":1} and end["step"]["worst_regret"]=="0"
print("Installed sequential decision and early stopping checks passed")
from kvz_cost import solve_cost
from kvz_cost_verify import verify_cost
cost_plan=seal_regions(json.loads((fixtures/"cost.example.json").read_bytes()))
cost_args=dict(trusted_sha256=sha256(cost_plan))
cost_map=solve_regions(cost_plan,**cost_args)
workload=(fixtures/"workload.example.json").read_bytes()
opts=dict(max_regret="0",mode="mixed",**cost_args)
raw=solve_cost(cost_plan,cost_map,workload,**opts)
report=verify_cost(raw,cost_plan,cost_map,workload,ticket=2,x="1/4",**opts)
assert report["verified"] and report["result"]["worst_mean_cost"]=="19/5"
assert report["step"]["action"]=="decide" and report["step"]["spent"]=="3"
print("Installed cost-aware decision and routing checks passed")
from kvz_shift import solve_shift
from kvz_shift_verify import verify_shift
log=(fixtures/"shift.example.json").read_bytes()
shift=solve_shift(cost_plan,cost_map,workload,raw,log,**opts)
audit=verify_shift(shift,cost_plan,cost_map,workload,raw,log,**opts)
assert audit["verified"] and audit["review_orders"]==["y"]
assert audit["observations"]==270 and audit["alerts"][-1]["at"]==190
print("Installed workload shift detection and independent replay passed")
from kvz_strategy import solve_strategy
from kvz_strategy_verify import verify_strategy
guard=(fixtures/"guard.example.json").read_bytes()
full=(fixtures/"holdout.example.json").read_bytes()
training=(cost_plan,cost_map,workload,raw,log,shift,guard)
proposal=solve_strategy(*training,**opts)
candidate=verify_strategy(proposal,*training,**opts)
assert candidate["action"]=="collect_holdout" and candidate["x_share"]=="2/5"
trial=(cost_plan,cost_map,workload,raw,full,shift,guard)
pinned=dict(opts,proposal=proposal,trusted_proposal_sha256=candidate["certificate_sha256"])
evaluation=solve_strategy(*trial,**pinned)
decision=verify_strategy(evaluation,*trial,**pinned)
assert decision["action"]=="request_approval" and decision["saving"]=="11/20"
print("Installed strategy proposal and holdout replay passed")
from kvz_strategy_explain import explain_strategy
from kvz_strategy_explain_verify import verify_explanation
explanation = explain_strategy(*trial, evaluation=evaluation, **pinned)
checked = verify_explanation(explanation, *trial, evaluation=evaluation, **pinned)
assert list(checked["repair"]["constraining_workloads"]) == ["morning"]
assert checked["reversal"]["minimum_changes"] == 30
assert checked["reversal"]["bound"]["case_budget"] == 29
print("Installed strategy explanation witness and minimality replay passed")
print("Offline installed-wheel gate passed")
"""
        print(run([sys.executable,"-I","-S","-c",code,str(target),str(fixtures),
                   json.dumps(CASES),json.dumps(expected)],root),end="")
        if args.references:
            reference_install(wheels[0], root, args.with_interop)


if __name__=="__main__":
    main()
