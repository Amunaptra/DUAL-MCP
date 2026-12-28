import os,unittest,sys,subprocess
from unittest.mock import patch
import register as r
class Reg(unittest.TestCase):
    def test_refuse(self):
        with patch.object(r,'entries',return_value={r.NAME:{'args':['other']}}),patch.object(subprocess,'run') as p:
            for op in (False,True):
                with self.assertRaises(RuntimeError):r.change('codex',op)
            p.assert_not_called()
    def test_noop(self):
        with patch.object(r,'entries',return_value={}),patch.object(subprocess,'run') as p:
            r.change('claude',True);p.assert_not_called()
    def test_other_entries(self):
        with patch.object(r,'entries',side_effect=[{'keep':{}},{}]),patch.object(r,'command',return_value=[]),patch.object(subprocess,'run',return_value=subprocess.CompletedProcess([],0)):
            with self.assertRaisesRegex(RuntimeError,'Diğer'):r.change('claude')
    def test_denied_legacy_path(self):
        import tempfile, json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            current=root/'0.6.0'
            old=root/'0.5.0'
            original=Path.stat
            def denied(path,*a,**kw):
                if old==path or old in path.parents:raise PermissionError(5,'Access denied',str(path))
                return original(path,*a,**kw)
            for host in ('codex','claude','agy'):
                record=dict(command='python.exe',args=['-I','-B','-u',str(old/'bridge.py'),host])
                registry={'keep':{'command':'unchanged'},r.NAME:record}
                path=root/'agy.json'
                path.write_text(json.dumps({'mcpServers':registry}))
                read=r.entries
                def entries(h):
                    if h=='agy':return read(h)
                    return registry.copy()
                def cli(args,**kw):
                    self.assertEqual(kw['cwd'],current)
                    if 'remove' in args:del registry[r.NAME]
                    else:registry[r.NAME]=dict(command=sys.executable,args=args[args.index('--')+2:])
                    return subprocess.CompletedProcess(args,0)
                with patch.dict(os.environ,{'CLAUDE_CONFIG_DIR':''}),patch.object(r,'BASE',current),patch.object(r,'locations',return_value={'agy':path}),patch.object(r,'entries',entries),patch.object(Path,'stat',denied),patch.object(r.dual,'find_exe',return_value='dummy'),patch.object(subprocess,'run',cli):
                    r.stage()
                    r.install(host)
                    self.assertTrue(r.ours(entries(host)[r.NAME],host))
                    self.assertEqual(entries(host)['keep']['command'],'unchanged')
                    self.assertEqual(r.install(host),'Zaten kayıtlı')
    def test_elevation_stop(self):
        with patch.object(r,'elevated',return_value=True),patch.object(r,'stage') as stage:
            self.assertEqual(r.main(),1)
            stage.assert_not_called()
    def test_stage_direct_and_failure(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)/'0.6.0'
            with patch.object(r,'BASE',base):
                def fail(src,dst):
                    self.assertEqual(dst.parent.parent,base.parent)
                    raise PermissionError('denied')
                with patch.object(r.shutil,'copyfile',fail):
                    with self.assertRaises(PermissionError):r.stage()
                self.assertEqual(list(base.parent.iterdir()),[])
                r.stage()
                r.stage()
                self.assertEqual((base/'bridge.py').read_bytes(),(r.SRC/'bridge.py').read_bytes())
