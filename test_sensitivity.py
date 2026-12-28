import bisect
from copy import deepcopy
from fractions import Fraction as F
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest

from kvz_capabilities import canonical,sha256
from kvz_integer_verify import OptimizationDenied
from kvz_sensitivity import solve_sensitivity
from kvz_sensitivity_verify import seal_sensitivity,verify_sensitivity,query_sensitivity,Interval
from test_integer import random_model,reference


def spec(model,end_budget=None,baselines=None,floors=None):
    baselines=baselines or {};floors=floors or {}
    return dict(model=model,end=dict(budget=model['budget'] if end_budget is None else end_budget,
        scenarios={s['id']:dict(baseline=baselines.get(s['id'],s['baseline']),floor=floors.get(s['id'],s['floor'])) for s in model['scenarios']}))


def scenario_pair(forced=False):
    return dict(variables=[dict(id='a',kind='binary',lower=int(forced),upper=1,cost='1',effects={'normal':'0' if forced else '2','stress':'0'}),
                           dict(id='b',kind='binary',lower=0,upper=0 if forced else 1,cost='1',effects={'normal':'0','stress':'2'})],
                scenarios=[dict(id='normal',baseline='0',weight='1/2',floor='1' if forced else '-3',require_positive=False),
                           dict(id='stress',baseline='2',weight='1/2',floor='1' if forced else '-3',require_positive=False)],
                constraints=[],budget='1',limits=dict(timeout_ms=120000,max_nodes=20000,max_proof_bytes=1000000))


def interpolate(f,t):
    m=deepcopy(f['model']);end=f['end']
    def at(a,b):return str(F(a)+(F(b)-F(a))*t)
    m['budget']=at(m['budget'],end['budget'])
    for s in m['scenarios']:
        for k in ('baseline','floor'):s[k]=at(s[k],end['scenarios'][s['id']][k])
    return m


def lookup(knots,t):
    xs=[F(k['at']) for k in knots];i=bisect.bisect_left(xs,t)
    return knots[i]['point'] if i<len(xs) and xs[i]==t else knots[i-1]['open_after']


def checked(f):
    a=seal_sensitivity(f);raw=solve_sensitivity(a,trusted_sha256=sha256(a))
    result=verify_sensitivity(raw,a,trusted_sha256=sha256(a))
    return a,raw,result


def exhaustive_at(f,t):
    return max(((score,x) for x,_,score,ok in reference(interpolate(f,t)) if ok),default=None)


class SensitivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.family=json.loads(Path(__file__).with_name('sensitivity.example.json').read_bytes())
        cls.plan,cls.raw,cls.result=checked(cls.family)

    def assert_reference(self,f,r,ts):
        for t in ts:
            with self.subTest(t=t):
                observed=lookup(r['knots'],t);expected=exhaustive_at(f,t)
                if expected is None:self.assertIsNone(observed)
                else:
                    self.assertIsNotNone(observed)
                    self.assertEqual(tuple(observed['values'].values()),expected[1])
                    line=observed['maximin_affine']
                    self.assertEqual(F(line['intercept'])+F(line['slope'])*t,expected[0][0])

    def test_large_continuous_envelope(self):
        s=self.result['summary']
        self.assertEqual(s['assignments'],2**25)
        self.assertEqual(s['frontier_points'],50)
        self.assertEqual(s['distinct_winners'],8)
        self.assertEqual(s['knots'],9)
        self.assertEqual(s['infeasible_cells'],0)
        self.assertEqual(solve_sensitivity(self.plan,trusted_sha256=sha256(self.plan)),self.raw)

    def test_isolated_feasibility_and_strict(self):
        m=scenario_pair(True);f=spec(m,baselines={'normal':'2','stress':'0'})
        _,_,r=checked(f)
        self.assertEqual([k['at'] for k in r['knots']],['0','1/2','1'])
        self.assertIsNone(lookup(r['knots'],F(1,3)))
        self.assertEqual(lookup(r['knots'],F(1,2))['values'],{'a':1,'b':0})
        self.assertIsNone(lookup(r['knots'],F(2,3)))
        m['scenarios'][0].update(floor='0',require_positive=True)
        f=spec(m,baselines={'normal':'2','stress':'0'})
        _,_,r=checked(f)
        self.assertIsNone(lookup(r['knots'],F(0)))
        self.assertIsNotNone(lookup(r['knots'],F(1,1000)))
        self.assertIsNotNone(lookup(r['knots'],F(1,2)))
        self.assertIsNone(lookup(r['knots'],F(3,4)))

    def test_switch_and_tie_break(self):
        f=spec(scenario_pair(),baselines={'normal':'2','stress':'0'})
        _,_,r=checked(f)
        self.assertEqual(lookup(r['knots'],F(1,3))['values'],{'a':1,'b':0})
        self.assertEqual(lookup(r['knots'],F(1,2))['values'],{'a':0,'b':1})
        self.assertEqual(lookup(r['knots'],F(2,3))['values'],{'a':0,'b':1})
        self.assert_reference(f,r,[F(i,31) for i in range(32)]+[F(1,2)])

    def test_budget_activation_exact_and_signed(self):
        m=scenario_pair();m['budget']='0';m['constraints']=[dict(id='signed',coefficients={'a':'-1/2','b':'1'},min='-1/2',max='1')]
        f=spec(m,end_budget='3/2',baselines={'normal':'2','stress':'0'})
        _,_,r=checked(f)
        self.assertEqual(lookup(r['knots'],F(2,3)-F(1,1000))['values'],{'a':0,'b':0})
        self.assertEqual(lookup(r['knots'],F(2,3))['values'],{'a':0,'b':1})
        self.assert_reference(f,r,[F(i,17) for i in range(18)]+[F(2,3)])

    def test_empty_frontier_and_constant_family(self):
        m=scenario_pair();m['constraints']=[dict(id='impossible',coefficients={},min='1',max=None)]
        _,_,r=checked(spec(m));self.assertEqual(r['summary']['frontier_points'],0)
        self.assertEqual(r['summary']['infeasible_cells'],3)
        m=scenario_pair();_,_,r=checked(spec(m))
        self.assertEqual(r['summary']['knots'],2);self.assertEqual(r['summary']['distinct_winners'],1)

    def test_random_models_against_exhaustive_oracle(self):
        for seed in range(48):
            m=random_model(seed)
            f=spec(m,end_budget=str(F(seed%7,2)),
                   baselines={'normal':str(F(seed%9-4,3)),'stress':str(F(4-seed%9,2))},
                   floors={'normal':str(F(seed%5-2,2)),'stress':str(F(seed%3-1,3))})
            _,_,r=checked(f);ts=[F(k['at']) for k in r['knots']]
            self.assert_reference(f,r,ts+[(a+b)/2 for a,b in zip(ts,ts[1:])]+[F(i,13) for i in range(14)])

    def test_complete_analytical_oracle_on_small_cases(self):
        # All feasible assignments' scenario lines; construct every possible
        # pairwise crossing and feasibility root independently of the solver.
        from itertools import product,combinations
        for seed in range(10):
            m=random_model(seed);m['variables']=m['variables'][:2]
            for c in m['constraints']:c['coefficients']={k:v for k,v in c['coefficients'].items() if k in {v['id'] for v in m['variables']}}
            f=spec(m,end_budget='5/2',baselines={'normal':'7/3','stress':'-4/3'},floors={'normal':'-1/3','stress':'2/3'})
            _,_,r=checked(f);start=interpolate(f,F(0));end=interpolate(f,F(1));lines=[];events={F(0),F(1)}
            def root(a,b):
                if a!=b:
                    t=-a/(b-a)
                    if 0<t<1:events.add(t)
            for x in product(*(range(v['lower'],v['upper']+1) for v in m['variables'])):
                cost=sum(F(v['cost'])*n for v,n in zip(m['variables'],x));root(F(start['budget'])-cost,F(end['budget'])-cost)
                for s,z in zip(start['scenarios'],end['scenarios']):
                    gain=sum(F(v['effects'][s['id']])*n for v,n in zip(m['variables'],x))
                    a,b=F(s['baseline'])+gain,F(z['baseline'])+gain
                    lines.append((a,b));root(a-F(s['floor']),b-F(z['floor']))
                    if s['require_positive']:root(a,b)
            for (a,b),(c,d) in combinations(lines,2):root(a-c,b-d)
            ts=sorted(events);self.assert_reference(f,r,ts+[(a+b)/2 for a,b in zip(ts,ts[1:])])

    def test_verified_query(self):
        f=spec(scenario_pair(True),baselines={'normal':'2','stress':'0'})
        a,raw,_=checked(f);trust=sha256(a)
        r=query_sensitivity(raw,a,'0.5',trusted_sha256=trust)
        self.assertEqual(r['winner']['maximin'],'1')
        self.assertEqual(r['region'],{'kind':'point','at':'1/2'})
        r=query_sensitivity(raw,a,'1/3',trusted_sha256=trust)
        self.assertEqual(r['status'],'infeasible');self.assertEqual(r['region']['kind'],'open')
        with self.assertRaises(OptimizationDenied):query_sensitivity(raw,a,'2',trusted_sha256=trust)
        with self.assertRaises(OptimizationDenied):query_sensitivity(raw,a,'1/2',trusted_sha256='0'*64)

    def test_tampering(self):
        def reject(fn):
            c=json.loads(self.raw);fn(c)
            with self.assertRaises(OptimizationDenied):verify_sensitivity(canonical(c),self.plan,trusted_sha256=sha256(self.plan))
        reject(lambda c:c.update(family_sha256='0'*64))
        reject(lambda c:c['junction']['root_stages'][-1]['frontier'].pop())
        reject(lambda c:c['knots'].pop(1))
        reject(lambda c:c['knots'][0].update(at='1/100'))
        reject(lambda c:c['knots'][1].update(at='0'))
        reject(lambda c:c['knots'][0].update(point=None))
        reject(lambda c:c['knots'][1]['point']['maximin_affine'].update(slope='999'))
        reject(lambda c:c['knots'][0].update(open_after=c['knots'][-1]['point']))
        reject(lambda c:c['summary'].update(verification_work_records=1))
        with self.assertRaises(OptimizationDenied):verify_sensitivity(self.raw,self.plan,trusted_sha256='0'*64)

    def test_limits_validation_cli_and_cancellation(self):
        for key,n in [('max_nodes',1),('max_proof_bytes',10)]:
            f=deepcopy(self.family);f['model']['limits'][key]=n
            a=seal_sensitivity(f)
            with self.assertRaises(OptimizationDenied):solve_sensitivity(a,trusted_sha256=sha256(a))
        f=deepcopy(self.family);f['end']['budget']='-1'
        with self.assertRaises(OptimizationDenied):seal_sensitivity(f)
        e=Event();e.set()
        for fn,args in [(solve_sensitivity,(self.plan,)),(verify_sensitivity,(self.raw,self.plan))]:
            with self.assertRaises(OptimizationDenied):fn(*args,trusted_sha256=sha256(self.plan),cancel_event=e)
        with tempfile.TemporaryDirectory() as tmp:
            a=Path(tmp)/'approved';p=Path(tmp)/'proof';a.write_bytes(self.plan);p.write_bytes(self.raw)
            out=subprocess.run([sys.executable,'-B','-m','kvz_sensitivity_verify',str(a),str(p),'--trust-sha256',sha256(self.plan)],capture_output=True,text=True,check=True)
            self.assertEqual(json.loads(out.stdout),self.result)
            subprocess.run([sys.executable,'-B','-c',"import sys,kvz_sensitivity_verify; assert not {'kvz_sensitivity','kvz_junction','kvz_repair','kvz_decompose','kivrenza'} & sys.modules.keys()"],check=True)
            cmd=[sys.executable,'-B','-m','kvz_sensitivity','solve',str(a),'--trust-sha256',sha256(self.plan),'--out',str(p)]
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0);self.assertEqual(p.read_bytes(),self.raw)


if __name__=='__main__':unittest.main()
