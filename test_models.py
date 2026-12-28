import os,tempfile,unittest,json
from unittest.mock import patch
import bridge,models,persistent,dual

class Preferences(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        env=patch.dict(os.environ,{'LOCALAPPDATA':d.name,dual.DEPTH_ENV:''})
        env.start()
        self.addCleanup(env.stop)
    def test_auto(self):
        models.prefs('claude','default','auto')
        models.prefs('claude','heavy','opus')
        self.assertEqual(models.resolve('claude',{'complexity':'heavy'}),'opus')
        self.assertEqual(models.resolve('claude',{'complexity':'light'}),'sonnet')
        self.assertEqual(models.resolve('claude',{}),dual.CLAUDE_MODEL)
    def test_override(self):
        models.prefs('codex','default','custom')
        self.assertEqual(models.resolve('codex',{'model':'native'}),'native')
        self.assertEqual(models.resolve('codex',{'models':{'agy':'other'}}),'custom')
        self.assertEqual(models.prefs('codex','default','reset')['default'],'native')
    def test_mcp(self):
        def call(n,a):
            return bridge.handle('codex',dict(id=1,method='tools/call',params=dict(name=n,arguments=a)))
        call('dual_set_model',dict(peer='claude',slot='default',model='sonnet'))
        data=call('dual_models',dict(peer='claude'))
        self.assertEqual(json.loads(data['result']['content'][0]['text'])['claude']['preferences']['default'],'sonnet')
        self.assertIn('error',call('dual_set_model',dict(peer='claude',slot='default',model='--help')))
    def test_flags(self):
        with patch.object(dual,'find_exe',return_value='dummy.exe'):
            for peer in dual.AGENTS:
                for sid in (None,'abc'):
                    args,_=persistent.cmd(peer,'Q','T',sid,'example')
                    self.assertEqual(args[args.index('--model')+1],'example')
                    self.assertNotIn('--model',persistent.cmd(peer,'Q','T',sid,'native')[0])
    def test_reject(self):
        with patch.object(persistent,'run') as r:
            for n,opts in [('claude',dict(model='--version')),('all',dict(models={'codex':'x'})),('all',dict(model='x'))]:
                self.assertTrue(bridge.consult('codex',n,dict(question='x',project='p',task='t',**opts))[1])
            r.assert_not_called()
    def test_reporting(self):
        self.assertEqual(models.reported({'modelUsage':{'first':{},'second':{}}}),['first','second'])
        self.assertEqual(models.reported({}),[])
