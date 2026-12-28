import os,sys,json,uuid,time,tempfile,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
import bridge,tracking,persistent,dual,models,register

class Live(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        env=patch.dict(os.environ,{'LOCALAPPDATA':tmp.name,dual.DEPTH_ENV:''})
        env.start()
        self.addCleanup(env.stop)
        self.delay={'claude':.02,'agy':.02}
        def command(n,q,t,sid,m,timeout):
            data=dict(session_id=sid or str(uuid.uuid4()),result='answer '+q,modelUsage={m:{}})
            if n=='agy':data=dict(conversation_id=sid or str(uuid.uuid4()),status='SUCCESS',response='agy '+q)
            code='import time;time.sleep('+str(self.delay[n])+');print('+repr(json.dumps(data))+')'
            return [sys.executable,'-c',code],q
        cmd=patch.object(persistent,'cmd',side_effect=command)
        cmd.start()
        self.addCleanup(cmd.stop)
    def call(self,n,**args):
        r=bridge.handle('codex',{'method':'tools/call','id':7,'params':{'name':n,'arguments':args}})
        self.assertNotIn('error',r)
        return r['result']['content'][0]['text']
    def start(self,target='team',q='Q'):
        return json.loads(self.call('consult_'+target,question=q,task='T',root='standalone',project='P',background=True,complexity='heavy'))['run_id']
    def wait(self,rid,partial=False):
        for _ in range(120):
            a=json.loads(self.call('dual_live',run_id=rid))
            if a['finished'] or partial and any(x['state']=='complete' for x in a['peers']):
                return {x['peer']:x for x in a['peers']}
            time.sleep(.05)
        self.fail('jobs never finished')
    def test_partial_and_cancel_cross_process(self):
        self.delay['agy']=4
        rid=self.start()
        data=self.wait(rid,True)
        self.assertEqual(data['claude']['untrusted_exchange']['answer'],'answer Q')
        self.assertIn(data['agy']['state'],['queued','running'])
        request=dict(id=1,method='tools/call',params=dict(name='dual_cancel',arguments=dict(run_id=rid,peer='agy')))
        out=subprocess.check_output([sys.executable,'-B','bridge.py','codex'],input=(json.dumps(request)+'\n').encode(),cwd=Path(__file__).parent,timeout=10)
        self.assertIn(b'stop_requested',out)
        final=self.wait(rid)
        self.assertEqual(final['agy']['state'],'cancelled')
        self.assertEqual(final['claude']['state'],'complete')
    def test_history_and_session(self):
        first=self.start('claude','one')
        a=self.wait(first)['claude']
        b=self.wait(self.start('claude','two'))['claude']
        self.assertEqual(a['sid'],b['sid'])
        self.assertEqual(self.wait(first)['claude']['untrusted_exchange']['question'],'one')
        self.assertGreater(a['seconds'],0)
        self.assertEqual(a['reported'],[dual.CLAUDE_MODEL])
        self.assertEqual(a['timeout_s'],180)
        self.assertNotIn('answer one',self.call('dual_status'))
        self.assertFalse(tracking.status('agy',dict(run_id=first)))
    def test_timeout(self):
        self.delay['claude']=2
        r=persistent.run('codex','claude','Q','P','T',.2)
        self.assertEqual(tracking.status('codex',dict(run_id=r['run_id']))[0]['state'],'timeout')
    def test_sync(self):
        text=self.call('consult_team',question='abc',root='standalone',project='P',task='T',models={'claude':'auto'},complexity='light')
        for s in ('COMPLETE','explicit -> auto -> light','sonnet','seconds','unknown','run_id'):self.assertIn(s,text)
    def test_invalid_args(self):
        for opts in ({'background':1},{'timeout_s':301},{'timeout_s':True}):
            self.assertTrue(bridge.consult('codex','claude',dict(root='standalone',project='P',task='T',question='Q',**opts))[1])
        for a in ({},{'run_id':''},{'run_id':'a'*32,'peer':None}):
            with self.assertRaises(ValueError):bridge.monitor('codex','dual_cancel',a)
    def test_health(self):
        self.assertEqual(json.loads(self.call('dual_health'))['version'],bridge.VERSION)
    def test_upgrade(self):
        path=self.root/'profile.json'
        with patch.object(register,'locations',return_value={'agy':path}),patch.object(register,'BASE',self.root/'0.1.7'):
            register.stage()
            register.change('agy')
            models.prefs('claude','default','sonnet')
            register.BASE=self.root/'0.6.0'
            register.stage()
            register.install('agy')
            self.assertTrue(register.ours(register.entries('agy')[register.NAME],'agy'))
            self.assertEqual(models.resolve('claude',{}),'sonnet')
            register.change('agy',True)
    def test_progress(self):
        import io
        q=dict(method='tools/call',id=8,params=dict(name='consult_team',arguments=dict(question='Q',task='T',root='standalone',project='P'),_meta=dict(progressToken='token')))
        out=io.BytesIO()
        bridge.serve('codex',io.BytesIO(json.dumps(q).encode()+b'\n'),out)
        responses=[json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r['params']['progress'] for r in responses[:-1]],[0,1,2])
        self.assertFalse(responses[-1]['result']['isError'])
