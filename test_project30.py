import os,sys,json,time,uuid,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import bridge,work,dual,persistent,flows

class Policy(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ,{'LOCALAPPDATA':tmp.name,dual.DEPTH_ENV:''}))
        self.root=Path(tmp.name)/'Deneme ğ'
        self.root.mkdir()
        self.other=self.root/'sub'
        self.other.mkdir()
        self.file=self.root/'main.py'
        self.file.write_text('x=1')
        self.answer='DUAL_REVIEW_PASS\nLooks good'
        self.peer='claude'
        def cmd(n,q,t,sid,m,timeout):
            sid=sid or str(uuid.uuid4())
            text='proposal' if n==self.peer else (self.answer.pop(0) if isinstance(self.answer,list) else self.answer)
            if n=='claude':data=json.dumps(dict(session_id=sid,result=text))
            elif n=='agy':data=json.dumps(dict(conversation_id=sid,status='SUCCESS',response=text))
            else:data=json.dumps(dict(type='thread.started',thread_id=sid))+'\n'+json.dumps(dict(type='item.completed',item=dict(type='agent_message',text=text)))
            return [sys.executable,'-c','print('+repr(data)+')'],q
        self.enterContext(patch.object(persistent,'cmd',side_effect=cmd))
    def call(self,n,host='codex',path=None,**a):
        return work.call(host,'dual_'+n,dict(root=str(path or self.root),**a))
    def mode(self,m,rev=0):return self.call('set_mode',mode=m,revision=rev)
    def job(self,rev,host='codex'):
        self.peer,reviewer=dual.peers(host,'all')
        result=self.call('workspace',host,task='Review',question='fix',peer=self.peer,reviewer=reviewer,revision=rev,snippets=[dict(path='main.py',text='x=1'),dict(path='lib/util.py',text='x=2')])
        rid=result['run_id']
        for _ in range(20):
            r=flows.live(host,rid,1)
            if r['finished']:
                self.assertEqual(len(r['peers']),4 if isinstance(self.answer,list) or self.answer=='DUAL_REVIEW_BLOCK' else 2)
                self.assertEqual(self.file.read_text(),'x=1')
                return rid
        self.fail('flow timeout')
    def test_exact(self):
        self.assertEqual(self.call('project')['mode'],'advisor')
        self.mode('auto')
        for h in dual.AGENTS:self.assertEqual(self.call('project',h)['mode'],'auto')
        self.assertEqual(self.call('project',path=self.other)['mode'],'advisor')
        with self.assertRaises(ValueError):self.mode('controlled')
    def test_host_triplet(self):
        for h in dual.AGENTS:
            rid=self.job(0,h)
            self.assertEqual(self.call('decision',h,run_id=rid,tests='passed',approved_in_chat=True)['action'],'analysis_only')
    def test_controlled(self):
        self.mode('controlled')
        rid=self.job(1)
        self.assertEqual(self.call('decision',run_id=rid,tests='passed')['action'],'await_user_in_chat')
        self.assertEqual(self.call('decision',run_id=rid,tests='passed',approved_in_chat=True)['action'],'host_may_apply_tested_diff')
        with self.assertRaises(ValueError):self.call('decision',run_id=rid,path=self.other)
        self.mode('auto',1)
        self.assertEqual(self.call('decision',run_id=rid,tests='passed')['action'],'policy_changed_restart')
    def test_auto(self):
        self.mode('auto')
        rid=self.job(1)
        for t in ('not_run','failed'):
            self.assertNotEqual(self.call('decision',run_id=rid,tests=t)['action'],'host_may_apply_tested_diff')
        self.assertEqual(self.call('decision',run_id=rid,tests='passed')['action'],'host_may_apply_tested_diff')
    def test_block(self):
        self.mode('auto')
        self.answer='DUAL_REVIEW_BLOCK'
        rid=self.job(1)
        self.assertNotEqual(self.call('decision',run_id=rid,tests='passed')['action'],'host_may_apply_tested_diff')
    def test_bad_path(self):
        for path in ('../etc.py','C:/dir/file.py','config/.env','credentials.json','/tmp/a.py','secrets.yml'):
            with self.assertRaises(ValueError):self.call('workspace',task='test',question='q',peer='claude',reviewer='agy',revision=0,snippets=[dict(path=path,text='text')])
    def test_tool(self):
        r=bridge.handle('codex',dict(id=1,method='tools/call',params=dict(name='dual_project',arguments=dict(root=str(self.root)))))
        self.assertEqual(json.loads(r['result']['content'][0]['text'])['mode'],'advisor')
    def test_revision(self):
        self.mode('controlled')
        self.answer=['DUAL_REVIEW_BLOCK\nmissing check','DUAL_REVIEW_PASS\nfixed']
        rid=self.job(1,'agy')
        self.assertEqual(self.call('decision','agy',run_id=rid,tests='passed')['action'],'await_user_in_chat')
        items=self.call('desktop','claude',action='list')['sessions']
        self.assertEqual(len(items),2)
        sid=next(x['session_id'] for x in items if x['peer']=='codex')
        self.assertIn('fixed',self.call('desktop','codex',action='read',session_id=sid)['untrusted_answer'])
        self.assertIn('missing check',self.call('desktop','codex',action='read',session_id=sid,page=2)['untrusted_answer'])
        with self.assertRaises(ValueError):self.call('desktop','codex',path=self.other,action='read',session_id=sid)
    def test_double_block(self):
        self.mode('controlled')
        self.answer='DUAL_REVIEW_BLOCK'
        rid=self.job(1)
        self.assertEqual(self.call('decision',run_id=rid,approved_in_chat=True,tests='passed')['action'],'review_required')
    def test_mixed(self):
        self.mode('auto')
        self.answer='DUAL_REVIEW_PASS\nDUAL_REVIEW_BLOCK'
        rid=self.job(1)
        self.assertEqual(self.call('decision',run_id=rid,tests='passed')['action'],'review_required')
    def test_open(self):
        import desktop40
        self.job(0,'agy')
        a=self.call('desktop',action='list')
        self.assertFalse(a['auto_open'])
        ids={x['peer']:x['session_id'] for x in a['sessions']}
        with patch.object(os,'startfile',create=True) as launch,patch.object(dual,'find_exe',return_value='claude'),patch('subprocess.Popen') as cli:
            cli.return_value.wait.return_value=0
            desktop40.after(a['project'],ids.values())
            launch.assert_not_called()
            self.call('desktop',action='enable')
            desktop40.after(a['project'],list(ids.values())*2)
            launch.assert_called_once_with('codex://threads/'+ids['codex'])
            self.assertEqual(cli.call_args.args[0],['claude','--desktop','--resume',ids['claude']])
            self.call('desktop',action='disable')
            desktop40.after(a['project'],ids.values())
            self.assertEqual(launch.call_count,1)
    def test_agi(self):
        self.job(0)
        sid=next(x['session_id'] for x in self.call('desktop',action='list')['sessions'] if x['peer']=='agy')
        self.assertEqual(self.call('desktop',action='open',session_id=sid)['status'],'use_read_in_this_chat')
    def test_claude_exit(self):
        self.job(0,'agy')
        sid=next(x['session_id'] for x in self.call('desktop',action='list')['sessions'] if x['peer']=='claude')
        with patch.object(dual,'find_exe',return_value='claude'),patch('subprocess.Popen') as cli:
            cli.return_value.wait.return_value=17
            r=self.call('desktop',action='open',session_id=sid)
            self.assertEqual(r['exit_code'],17)
            self.assertEqual(r['status'],'launch_failed_use_read')
            self.assertEqual(self.call('desktop',action='last',session_id=sid),r)
            cli.assert_called_once()
    def test_timeout_without_kill(self):
        import desktop40,subprocess
        with patch.object(dual,'find_exe',return_value='claude'),patch('subprocess.Popen') as cli:
            cli.return_value.wait.side_effect=[subprocess.TimeoutExpired('claude',12),0]
            r=desktop40.launch('claude',str(uuid.uuid4()),self.root,{},None)
            self.assertEqual(r['status'],'launch_pending_not_verified')
            cli.return_value.kill.assert_not_called()
    def test_consult_root_enforced(self):
        for h in dual.AGENTS:
            for t in ('all',*dual.peers(h,'all')):
                a=dict(question='Q',task='ornek',project='DUAL_Ornek')
                with patch.object(persistent,'run',return_value=dict(background=True)) as run:
                    self.assertTrue(bridge.consult(h,t,a)[1])
                    run.assert_not_called()
                    a['root']=str(self.root)
                    self.assertFalse(bridge.consult(h,t,a)[1])
                    self.assertEqual(run.call_args.args[3],self.call('project')['project'])
                    a['root']=str(self.other)
                    a['project']=self.call('project')['project']
                    self.assertTrue(bridge.consult(h,t,a)[1])
                    self.assertEqual(run.call_count,1)
    def test_auto_real_bridge(self):
        self.call('desktop',action='enable')
        with patch('desktop40.launch',return_value={'status':'requested'}) as launch:
            text,bad=bridge.consult('agy','all',dict(root=str(self.root),project='DUAL_Ornek',question='Q',task='ornek'))
            self.assertFalse(bad,text)
            self.assertEqual({x.args[0] for x in launch.call_args_list},{'claude','codex'})
            self.assertEqual(self.call('desktop',action='list')['total'],2)
    def test_legacy_recovery(self):
        x=persistent.run('agy','all','Q','DUAL_Ornek','ornek',30)
        a=dict(run_id=x['run_id'],action='open_run',legacy_project='DUAL_Ornek')
        with patch('desktop40.launch',return_value={'status':'requested'}) as launch:
            self.assertEqual(self.call('desktop','claude',**a)['status'],'legacy_run_mismatch')
            self.assertEqual(self.call('desktop','agy',**dict(a,legacy_project='other'))['status'],'legacy_run_mismatch')
            launch.assert_not_called()
            self.assertEqual(len(self.call('desktop','agy',**a)['results']),2)
            self.assertEqual(self.call('desktop',action='list')['total'],0)
