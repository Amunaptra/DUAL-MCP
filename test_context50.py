import os,tempfile,uuid,json,unittest,concurrent.futures
from unittest.mock import patch
from pathlib import Path
import bridge,context50,work,persistent,sessions,tracking,dual

class Context(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ,{'LOCALAPPDATA':tmp.name,dual.DEPTH_ENV:''}))
        self.root=Path(tmp.name)/'Deneme ğ'
        self.root.mkdir()
        self.other=self.root/'sub'
        self.other.mkdir()
        self.p=self.call('codex','project')['project']
        self.t='Sınır değerleri'
    def call(self,h,n,path=None,**a):
        return work.call(h,'dual_'+n,dict(root=str(path or self.root),**a))
    def save(self,host='claude',rev=0,**kv):
        return self.call(host,'checkpoint',action='save',task=self.t,revision=rev,summary='Test denemesi',**kv)
    def test_share_clear(self):
        self.save(decisions='0 kabul',tests='2 geçti',next_step='59 dene')
        for h in dual.AGENTS:
            r=self.call(h,'context')
            self.assertEqual(r['checkpoint']['record']['tests'],'2 geçti')
            self.assertEqual(r['checkpoint']['author'],'claude')
        self.assertIsNone(self.call('codex','context',path=self.other)['checkpoint'])
        self.assertIsNone(self.call('agy','context',task='b')['checkpoint']['record'])
        self.call('agy','checkpoint',revision=1,action='clear',task=self.t)
        self.assertIsNone(self.call('codex','context',task=self.t)['checkpoint']['record'])
        self.assertEqual(self.save()['status'],'revision_conflict')
    def test_concurrent(self):
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            result=list(pool.map(self.save,['codex','agy']))
        self.assertEqual(sorted(x['status'] for x in result),['revision_conflict','saved'])
    def test_evidence(self):
        rid=tracking.start('agy',self.p,self.t,{'claude':('native','default')},30)
        self.assertEqual(self.save(source_run='a'*32)['status'],'source_not_in_task')
        self.assertEqual(self.save(source_run=rid)['record']['source_host'],'agy')
        self.assertEqual(self.call('codex','checkpoint',path=self.other,action='save',revision=0,task=self.t,summary='no',source_run=rid)['status'],'source_not_in_task')
    def test_title(self):
        original=persistent.directory('agy','claude',self.p,self.t)
        self.call('agy','checkpoint',action='name',revision=0,display_name='Deneme')
        self.assertEqual(context50.title(self.p,self.t,'agy'),'DUAL • Deneme • Sınır değerleri • Antigravity')
        self.assertEqual(self.call('codex','context')['name_revision'],1)
        self.assertEqual(original,persistent.directory('agy','claude',self.p,self.t))
        self.assertIsNone(self.call('codex','context',path=self.other)['display_name'])
        self.assertEqual(self.call('claude','checkpoint',action='name',revision=0,display_name='Yeni')['status'],'revision_conflict')
    def test_old_log(self):
        sid=str(uuid.uuid4())
        with sessions.slot('agy','claude',self.p,self.t) as s:s.save(sid)
        path=persistent.directory('agy','claude',self.p,self.t).with_suffix('.jsonl')
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(dict(question='not shown',answer='ğ'*1900,run_id='c'*32)),encoding='utf8')
        self.assertNotIn('untrusted_excerpt',self.call('codex','context')['sessions'][0])
        x=self.call('codex','context',answers=True,peer='claude')['sessions'][0]
        self.assertEqual(len(x['untrusted_excerpt']),1800)
        self.assertTrue(x['truncated'])
        self.assertEqual(self.call('codex','context',source_host='claude')['sessions'],[])
        self.assertEqual(self.call('codex','context',path=self.other,answers=True)['sessions'],[])
    def test_mcp(self):
        for h in dual.AGENTS:
            r=bridge.handle(h,dict(id=1,method='tools/call',params=dict(name='dual_context',arguments=dict(root=str(self.root)))))
            self.assertEqual(json.loads(r['result']['content'][0]['text'])['project'],self.p)
