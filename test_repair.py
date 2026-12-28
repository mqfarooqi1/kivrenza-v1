import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from threading import Event

from kvz_capabilities import canonical,sha256
from kvz_integer_verify import seal_integer,OptimizationDenied
from kvz_junction import solve_junction
from kvz_junction_verify import verify_junction
from kvz_repair import repair_junction
from kvz_repair_verify import verify_repair
from test_junction import chain,run
from test_integer import random_model,reference


class RepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model=chain(groups=6)
        cls.plan,cls.proof,cls.base=run(cls.model)

    def repair(self,m,plan=None,proof=None):
        plan=self.plan if plan is None else plan
        proof=self.proof if proof is None else proof
        new=seal_integer(m)
        args=dict(old_trusted_sha256=sha256(plan),trusted_sha256=sha256(new))
        delta,full=repair_junction(plan,proof,new,**args)
        rebuilt,result=verify_repair(delta,plan,proof,new,**args)
        self.assertEqual(full,rebuilt)
        fresh=verify_junction(solve_junction(new,trusted_sha256=sha256(new)),new,trusted_sha256=sha256(new))
        self.assertEqual((result['status'],result['winner']),(fresh['status'],fresh['winner']))
        s=result['summary']
        self.assertEqual(s['work_rebuilt']+s['work_reused'],result['junction_summary']['work_records'])
        return new,delta,full,result

    def test_final_policy_edits(self):
        m=deepcopy(self.model);m['scenarios'][0]['floor']='100'
        _,_,_,r=self.repair(m)
        self.assertEqual(r['status'],'infeasible')
        self.assertEqual(r['summary']['work_rebuilt'],0)
        m['scenarios'][0].update(floor='0',baseline='2')
        _,_,_,r=self.repair(m)
        self.assertEqual(r['summary']['work_rebuilt'],0)
        self.assertNotEqual(r['winner'],self.base['winner'])

    def test_semantic_cutoff(self):
        m=deepcopy(self.model);m['constraints'][0]['max']='11/10'
        new,delta,full,r=self.repair(m)
        s=r['summary']
        self.assertEqual(s['contexts_rebuilt'],4)
        self.assertEqual(s['rebuilt_contexts_same_interface'],4)
        self.assertEqual(s['root_stages_rebuilt'],0)
        self.assertEqual(s['work_rebuilt'],14)
        self.assertEqual(s['work_reused'],626)
        self.assertEqual(r['winner'],self.base['winner'])
        self.assertEqual(repair_junction(self.plan,self.proof,new,old_trusted_sha256=sha256(self.plan),trusted_sha256=sha256(new)),(delta,full))

    def test_material_change_and_successive_revision(self):
        m=deepcopy(self.model);m['constraints'][0]['max']='0'
        new,_,full,r=self.repair(m)
        self.assertGreater(r['summary']['work_reused'],0)
        self.assertGreater(r['summary']['root_stages_rebuilt'],0)
        self.assertNotEqual(r['winner'],self.base['winner'])
        m['variables'][0]['effects']['normal']='7/2'
        _,_,_,r=self.repair(m,new,full)
        self.assertGreater(r['summary']['work_rebuilt'],0)

    def test_budget_weights_cost_and_structure(self):
        m=deepcopy(self.model);m['budget']='3'
        _,_,_,r=self.repair(m)
        self.assertGreater(r['summary']['contexts_reused'],0)
        self.assertGreater(r['summary']['root_stages_rebuilt'],0)
        m=deepcopy(self.model);m['scenarios'][0]['weight']='1';m['scenarios'][1]['weight']='0'
        _,_,_,r=self.repair(m)
        self.assertEqual(r['summary']['contexts_reused'],0)
        m=deepcopy(self.model);m['variables'][0]['cost']='3/2'
        self.repair(m)
        m=deepcopy(self.model);m['variables'].append(dict(id='zz',kind='binary',lower=0,upper=1,cost='0',effects={'normal':'1','stress':'1'}))
        _,_,_,r=self.repair(m)
        self.assertGreater(r['summary']['contexts_reused'],0)
        m=deepcopy(self.model);m['constraints'][0]['coefficients']['a01']='1/2'
        self.repair(m)

    def test_random_edited_models_exhaustive(self):
        for seed in range(48):
            with self.subTest(seed=seed):
                m=random_model(seed);plan,proof,_=run(m)
                m=deepcopy(m)
                if seed%4==0:m['budget']='4'
                elif seed%4==1:m['scenarios'][0]['floor']='1/2'
                elif seed%4==2:m['constraints'][0]['max']='1/2'
                else:m['variables'][seed%len(m['variables'])]['effects']['stress']='-1/2'
                _,_,_,r=self.repair(m,plan,proof)
                expected=[(score,x) for x,_,score,ok in reference(m) if ok]
                self.assertEqual(r['status'],'optimal' if expected else 'infeasible')
                if expected:self.assertEqual(tuple(r['winner']['values'].values()),max(expected)[1])

    def test_tampering_and_stale_reuse(self):
        m=deepcopy(self.model);m['constraints'][0]['max']='11/10'
        new,delta,_,_=self.repair(m)
        args=dict(old_trusted_sha256=sha256(self.plan),trusted_sha256=sha256(new))
        def rejects(fn):
            c=json.loads(delta);fn(c)
            with self.assertRaises(OptimizationDenied):verify_repair(canonical(c),self.plan,self.proof,new,**args)
        def reused(c):return next(x for b in c['bags'] for x in b['contexts'] if x['kind']=='reuse')
        def replaced(c):return next(x for b in c['bags'] for x in b['contexts'] if x['kind']=='replace')
        rejects(lambda c:c.update(base_proof_sha256='0'*64))
        rejects(lambda c:c.update(new_proof_sha256='0'*64))
        rejects(lambda c:c['bags'][0]['contexts'].pop())
        rejects(lambda c:reused(c).update(dependency_sha256='0'*64))
        rejects(lambda c:reused(c).update(source_sha256='0'*64))
        rejects(lambda c:replaced(c)['entry']['leaf']['proof'].pop())
        rejects(lambda c:c['root_stages'].pop())
        rejects(lambda c:c['summary'].update(work_reused=0))
        def stale(c):
            r=replaced(c);r.pop('entry');r.update(kind='reuse',source_sha256=reused(c)['source_sha256'])
        rejects(stale)
        with self.assertRaises(OptimizationDenied):verify_repair(delta,self.plan,self.proof,new,old_trusted_sha256='0'*64,trusted_sha256=sha256(new))
        with self.assertRaises(OptimizationDenied):verify_repair(delta,self.plan,self.proof,new,old_trusted_sha256=sha256(self.plan),trusted_sha256='0'*64)
        forged=json.loads(self.proof);forged['bags'][0]['contexts'].pop()
        with self.assertRaises(OptimizationDenied):verify_repair(delta,self.plan,canonical(forged),new,**args)

    def test_limits_cancellation_and_independent_cli(self):
        m=deepcopy(self.model);new,delta,full,_=self.repair(m)
        args=dict(old_trusted_sha256=sha256(self.plan),trusted_sha256=sha256(new))
        e=Event();e.set()
        for fn,params in ((repair_junction,(self.plan,self.proof,new)),(verify_repair,(delta,self.plan,self.proof,new))):
            with self.assertRaises(OptimizationDenied):fn(*params,**args,cancel_event=e)
        for key,n in [('max_nodes',1),('max_proof_bytes',20)]:
            m=deepcopy(self.model);m['limits'][key]=n;limited=seal_integer(m)
            with self.assertRaises(OptimizationDenied):repair_junction(self.plan,self.proof,limited,old_trusted_sha256=sha256(self.plan),trusted_sha256=sha256(limited))
        subprocess.run([sys.executable,'-B','-c',"import sys,kvz_repair_verify; assert not {'kvz_repair','kvz_junction','kvz_decompose','kvz_separator','kivrenza'} & sys.modules.keys()"],check=True)
        with tempfile.TemporaryDirectory() as tmp:
            paths=[Path(tmp)/s for s in ('old','proof','new','delta','full')]
            for p,b in zip(paths,(self.plan,self.proof,new,delta)):p.write_bytes(b)
            cmd=[sys.executable,'-B','-m','kvz_repair_verify',*map(str,paths[:4]),'--old-trust-sha256',sha256(self.plan),'--trust-sha256',sha256(new),'--out-proof',str(paths[4])]
            out=subprocess.run(cmd,check=True,capture_output=True,text=True)
            self.assertTrue(json.loads(out.stdout)['verified']);self.assertEqual(paths[4].read_bytes(),full)
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
            self.assertEqual(paths[4].read_bytes(),full)


if __name__=='__main__':unittest.main()
