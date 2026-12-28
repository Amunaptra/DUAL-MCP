import os,tempfile,uuid,unittest,time
from pathlib import Path
from unittest.mock import patch
import team60,work,flows,tracking,persistent,dual

class Team(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ,{'LOCALAPPDATA':tmp.name,dual.DEPTH_ENV:''}))
        self.root=Path(tmp.name)/'Deneme'
        self.root.mkdir()
        self.other=self.root/'sub'
        self.other.mkdir()
        self.p=self.call('project')['project']
        self.t='Sınır testi'
    def call(self,n,host='agy',path=None,**a):
        return work.call(host,'dual_'+n,dict(root=str(path or self.root),**a))
    def record(self,k,**a):
        return self.call('record',task=self.t,category=k,text='deneme',evidence='test raporu',**a)
    def test_decisions(self):
        self.assertEqual(self.record('user_decision')['status'],'explicit_user_statement_required')
        self.assertFalse(self.record('user_decision',explicit_user_statement=True)['grants_permission'])
        self.assertEqual(self.call('project')['mode'],'advisor')
    def test_separate_test_scopes(self):
        self.record('test_plan')
        for n in (29,38):self.record('test_report',passed=n,failed=0,scope='isolated')
        with self.assertRaises(ValueError):self.record('test_report')
        r=self.call('context','codex')['journal']['reported']
        self.assertEqual(len(r),3)
        self.assertEqual([x['details']['passed'] for x in r if x['kind']=='test_report'],[38,29])
        self.assertEqual(self.call('context',path=self.other)['journal']['reported'],[])
    def test_replaces(self):
        old=self.record('proposal')['id']
        self.assertEqual(self.record('proposal')['status'],'already_saved')
        self.assertEqual(self.record('next_step',replaces=old)['status'],'revision_conflict')
        self.assertEqual(self.record('proposal',replaces=old)['status'],'saved')
        self.assertEqual(self.record('proposal',replaces=old)['status'],'revision_conflict')
    def test_old_flow(self):
        fid=uuid.uuid4().hex
        with tracking.db() as c:
            flows.schema(c)
            c.execute("INSERT INTO flows20 VALUES(?,?,?,?,?,'partial','[]','review_required',0)",(fid,'agy',self.p,self.t,time.time()))
        x=self.call('context','claude',run_id=fid)
        self.assertEqual(x['reason'],'review_required')
        self.assertFalse(self.call('context','claude',path=self.other,run_id=fid)['found'])
        self.assertEqual(self.record('open_issue',source_run=fid)['status'],'saved')
    def test_journal(self):
        rid=tracking.start('agy',self.p,self.t,{'claude':('fable','explicit')},85)
        tracking.finish(rid,'claude','complete',4)
        self.assertEqual(self.call('project','codex')['latest_task'],self.t)
        j=self.call('context','claude')['journal']
        self.assertEqual(j['reported'],[])
        self.assertEqual(j['workflow'][0]['source_run'],rid)
        self.assertEqual(self.call('route',action='stats')['providers'][0]['completed'],1)
        self.assertEqual(self.call('route',action='stats',path=self.other)['providers'],[])
    def test_no_call_plan(self):
        with patch.object(persistent,'run') as run:
            for h in dual.AGENTS:
                for kind in ('development','audit','research','quick'):
                    r=self.call('route',h,action='plan',kind=kind)
                    self.assertEqual(len({h,r['primary'],r['alternate']}),3)
                    if kind=='development' and h!='claude':self.assertEqual(r['primary'],'claude')
            run.assert_not_called()
    def test_route_single(self):
        with patch.object(persistent,'run',return_value={'run_id':'a'*32}) as run:
            result=self.call('route',action='start',task=self.t,question='q')
            self.assertFalse(result['fallback_enabled'])
            run.assert_called_once()
            self.assertEqual(run.call_args.args[1],'claude')
    def test_route_failover(self):
        with patch.object(flows,'start',return_value={'run_id':'a'*32}) as fn:
            result=self.call('route',action='start',task=self.t,question='q',allow_fallback=True)
            self.assertTrue(result['fallback_enabled'])
            self.assertEqual(fn.call_args.args[1]['fallback'],'codex')
    def test_auto_pair(self):
        with patch('project30.start',side_effect=lambda h,a:a):
            for host in dual.AGENTS:
                result=self.call('workspace',host,revision=0,task=self.t,question='q')
                self.assertEqual(len({result['peer'],result['reviewer'],host}),3)
                with self.assertRaises(ValueError):self.call('workspace',host,revision=0,task=self.t,question='q',peer=result['peer'])
