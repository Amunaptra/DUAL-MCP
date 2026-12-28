import subprocess,os,tempfile,sys,json,time,unittest,uuid
from pathlib import Path
from unittest.mock import patch
import bridge,work,files20,flows,tracking,persistent,dual,register,models

class Team(unittest.TestCase):
 def setUp(self):
    tmp=tempfile.TemporaryDirectory()
    self.addCleanup(tmp.cleanup)
    self.path=Path(tmp.name)
    self.enterContext(patch.dict(os.environ,{'LOCALAPPDATA':tmp.name,dual.DEPTH_ENV:''}))
    self.data=dict(project='D',task='test',question='Q')
    self.answer=lambda n,q:n
    self.delay=0
    self.calls=[]
    def command(n,q,t,sid,m,timeout):
        self.calls.append((n,q))
        answer=self.answer(n,q)
        sid=sid or str(uuid.uuid4())
        body=dict(result=answer,session_id=sid) if n=='claude' else dict(conversation_id=sid,status='SUCCESS',response=answer)
        code='import time;time.sleep('+str(self.delay)+');print('+repr(json.dumps(body))+')' if answer else 'raise SystemExit(1)'
        return [sys.executable,'-c',code],q
    self.enterContext(patch.object(persistent,'cmd',side_effect=command))
 def call(self,n,**a):
    return work.call('codex','dual_'+n,a)
 def wait(self,x):
    for _ in range(50):
        r=bridge.monitor('codex','dual_live',dict(run_id=x['run_id'],wait_s=1))
        if r['finished']:return r
    self.fail('flow stuck')
 def file(self):
    f=self.path/'toy.py'
    f.write_bytes(b'v=1\r\n')
    files20.grant('D',f)
    return f
 def test_memory(self):
    m=dict(action='put',revision=0,note='myDecision',project='D')
    self.call('memory',**m)
    self.assertEqual(work.notes('agy',dict(project='D',action='get'))['note'],'myDecision')
    with self.assertRaises(ValueError):self.call('memory',**m)
    self.assertFalse(self.call('memory',action='get',project='E')['note'])
    self.wait(self.call('review',**self.data))
    self.assertTrue(all('myDecision' not in q for n,q in self.calls))
    self.wait(self.call('review',**self.data,include_memory=True))
    self.assertIn('myDecision',self.calls[-1][1])
 def test_debate(self):
    self.answer=lambda n,q:json.dumps(dict(answer=n,open='',agree='Önceki' in q))
    result=self.wait(self.call('debate',**self.data))
    self.assertEqual(len(result['peers']),4)
    self.assertIn('peers_agree',result['flow']['reason'])
    self.assertTrue(all(r['process_started_at'] for r in result['peers']))
    self.assertEqual(sum(r['calls'] for r in self.call('usage')),4)
 def test_stalled(self):
    self.answer=lambda n,q:json.dumps(dict(answer=n,open='same',agree=False))
    self.assertEqual(self.wait(self.call('debate',**self.data))['flow']['reason'],'no_progress')
 def test_format(self):
    self.assertIn('format',self.wait(self.call('debate',**self.data))['flow']['reason'])
 def test_cancel(self):
    self.delay=2
    x=self.call('debate',**self.data)
    time.sleep(.15)
    bridge.monitor('codex','dual_cancel',dict(run_id=x['run_id']))
    self.assertEqual(self.wait(x)['flow']['reason'],'cancelled')
    self.assertLessEqual(len(self.calls),2)
 def test_delegate(self):
    self.answer=lambda n,q:None if n=='claude' else 'fallback'
    r=self.wait(self.call('delegate',**self.data,peer='claude',fallback='agy'))
    self.assertEqual(r['flow']['reason'],'handoff_complete')
    self.assertEqual([x[0] for x in self.calls],['claude','agy'])
 def test_resume(self):
    x=self.call('review',**self.data)
    self.wait(x)
    self.wait(self.call('handoff',**self.data,peer='agy',source_peer='claude',source_run=x['run_id']))
    self.assertIn('claude',self.calls[-1][1])
    self.wait(self.call('resume',**self.data,peer='agy',recovery_task='new'))
    self.assertIn('agy',self.calls[-1][1])
    with self.assertRaises(ValueError):self.call('handoff',project='other',task='T',question='Q',peer='agy',source_peer='claude',source_run=x['run_id'])
 def test_build(self):
    f=self.file()
    self.answer=lambda n,q:'v=2' if n=='claude' else 'review'
    r=self.wait(self.call('build',**self.data,peer='claude',reviewer='agy',alias=f.name))
    i=r['flow']['reason'].split(':')[1]
    self.assertEqual(f.read_bytes(),b'v=1\r\n')
    self.assertIn('v=2',self.calls[-1][1])
    files20.commit(i)
    self.assertEqual(f.read_bytes(),b'v=2\r\n')
    files20.commit(i,True)
    self.assertEqual(f.read_bytes(),b'v=1\r\n')
 def test_changed(self):
    f=self.file()
    data=dict(project='D',alias=f.name)
    sha=self.call('files',action='read',**data)['sha256']
    with self.assertRaises(SyntaxError):self.call('files',action='propose',**data,sha256=sha,replacement='if:')
    i=self.call('files',action='propose',**data,sha256=sha,replacement='v=3')['proposal']
    f.write_text('v=4')
    with self.assertRaises(ValueError):files20.commit(i)
    self.assertEqual(f.read_text(),'v=4')
    with self.assertRaises(KeyError):self.call('files',action='read',project='X',alias=f.name)
 def test_install(self):
    for raw in (b'',b'// hi\n{"mcpServers":{"other":{}},}',b'{}'):
        path=self.path/'mcp_config.json';path.write_bytes(raw)
        with patch.object(register,'locations',return_value={'agy':path}),patch.object(register,'BASE',self.path/'0.1.8'):
            register.stage();register.change('agy')
            register.BASE=self.path/'0.6.0'
            register.stage();register.install('agy')
            self.assertTrue(register.ours(register.entries('agy')[register.NAME],'agy'))
            if b'other' in raw:self.assertIn('other',register.entries('agy'))
            self.assertTrue(any(f.read_bytes()==raw for f in self.path.glob('*.bak')))
            path.write_bytes(b'{')
            with self.assertRaises(Exception):register.install('agy')
            self.assertEqual(path.read_bytes(),b'{')
 def test_quota(self):
    self.assertEqual(set(self.call('quota').values()),{'unknown'})
 def test_tools(self):
    for h in dual.AGENTS:
        self.assertEqual(len(bridge.tools(h)),30)
 def test_model_metadata(self):
    self.assertEqual(models.reported({'metadata':{'modelId':'gemini-4-neon-high'}}),['gemini-4-neon-high'])
    self.assertEqual(models.reported({'response':'my model is abc'}),[])
 def test_failed_review_no_change(self):
    f=self.file()
    self.answer=lambda n,q:'v=2' if n=='claude' else None
    r=self.wait(self.call('build',**self.data,peer='claude',reviewer='agy',alias=f.name))
    self.assertEqual(r['flow']['reason'],'review_failed')
    self.assertEqual(f.read_bytes(),b'v=1\r\n')
 def test_grant_lock(self):
    f=self.file()
    a=dict(project='D',alias=f.name)
    h=self.call('files',action='read',**a)['sha256']
    ids=[self.call('files',action='propose',**a,sha256=h,replacement='v='+str(i))['proposal'] for i in [3,4]]
    files20.commit(ids[0])
    with self.assertRaises(ValueError):files20.commit(ids[1])
    self.assertEqual(f.read_text(),'v=3')
 def test_health_transport(self):
    r=json.loads(subprocess.check_output([sys.executable,'-B','bridge.py','codex'],input=json.dumps(dict(id=1,method='tools/call',params=dict(name='dual_health'))).encode(),timeout=10))
    self.assertEqual(json.loads(r['result']['content'][0]['text'])['version'],'0.6.0')
