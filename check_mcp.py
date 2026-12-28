"""Probe the local stdio transport and an isolated Codex client without consulting models."""
from pathlib import Path
import json,os,subprocess,sys,tempfile,threading,queue,time,re
import dual

def send(proc,data):
    proc.stdin.write(json.dumps(data).encode()+b'\n')
    proc.stdin.flush()

def start(args,cwd,env):
    p=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,cwd=cwd,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    q=queue.Queue()
    def read():
        for line in p.stdout:q.put(line)
        q.put(None)
    def errors():
        for line in p.stderr:
            err=line.decode('utf8','replace').strip()
            if re.match(r'^\w*(Error|Exception):',err) or 'dual_peers' in err and 'failed' in err.lower():
                print('HATA',err[:240],flush=True)
    for f in (read,errors):threading.Thread(target=f,daemon=True).start()
    return p,q

def receive(q,ident,timeout=25):
    end=time.monotonic()+timeout
    while True:
        line=q.get(timeout=max(0,end-time.monotonic()))
        if line is None:raise RuntimeError('Erken kapanis / EOF')
        data=json.loads(line)
        if data.get('id')==ident:
            if 'error' in data:raise RuntimeError(str(data['error'].get('message','RPC error'))[:180])
            return data['result']

def stop(p):
    if p is None:return
    try:p.stdin.close()
    except OSError:pass
    try:p.wait(4)
    except subprocess.TimeoutExpired:p.kill();p.wait(3)
    p.stdout.close();p.stderr.close()

def probe(exe,args,host,version=None):
    p=None
    t=time.monotonic()
    try:
        p,q=start([exe,*args],Path.home(),os.environ.copy())
        send(p,dict(jsonrpc='2.0',id=1,method='initialize',params=dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='DUAL-Test',version='1'))))
        actual=receive(q,1)['serverInfo']['version']
        send(p,dict(jsonrpc='2.0',method='notifications/initialized'))
        send(p,dict(jsonrpc='2.0',id=2,method='tools/list',params={}))
        names={r['name'] for r in receive(q,2)['tools']}
        print(host,actual,len(names),'tools',round(time.monotonic()-t,3),'s',flush=True)
        if version and actual!=version or len(names)!=(30 if actual=='0.6.0' else 28 if actual=='0.5.0' else 26 if actual in ('0.4.0','0.4.1','0.4.2','0.4.3') else 25 if actual=='0.3.0' else 21) or not {'dual_health','dual_build','dual_live','dual_debate'}<=names:raise RuntimeError('Unexpected version/tool list')
        if actual=='0.6.0' and not {'dual_desktop','dual_context','dual_checkpoint','dual_record','dual_route'}<=names:raise RuntimeError('Missing team tools')
        if actual=='0.5.0' and not {'dual_desktop','dual_context','dual_checkpoint'}<=names:raise RuntimeError('Missing context tools')
        if actual in ('0.4.1','0.4.2','0.4.3') and 'dual_desktop' not in names:raise RuntimeError('Missing dual_desktop')
        send(p,dict(jsonrpc='2.0',id=3,method='tools/call',params=dict(name='dual_health',arguments={})))
        result=receive(q,3)
        info=json.loads(result['content'][0]['text'])
        if result.get('isError') or info.get('storage')!='ok' or info['version']!=actual:raise RuntimeError('Health check failed')
        print('dual_health OK',info['cli'],flush=True)
        return True
    except Exception as e:
        print(host,'FAIL',type(e).__name__,str(e)[:180],flush=True)
        return False
    finally:stop(p)

def client(cli,exe,args):
    # A disposable config keeps all other registered servers and project data out of this check.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        p=None
        try:
            env=os.environ.copy()
            env['CODEX_HOME']=d
            for key in ('CODEX_THREAD_ID','CODEX_INTERNAL_ORIGINATOR_OVERRIDE'):env.pop(key,None)
            Path(d,'config.toml').write_text('[mcp_servers.dual_peers]\ncommand='+json.dumps(str(exe),ensure_ascii=False)+'\nargs='+json.dumps(args,ensure_ascii=False)+'\n',encoding='utf8')
            p,q=start([cli,'app-server'],d,env)
            send(p,dict(id=1,method='initialize',params=dict(clientInfo=dict(name='dual_probe',version='1.0'))))
            receive(q,1)
            send(p,dict(method='initialized'))
            send(p,dict(id=2,method='mcpServerStatus/list',params={}))
            data=receive(q,2)['data']
            entry=next((x for x in data if x['name']=='dual_peers'),{})
            count=len(entry.get('tools') or {})
            print('Codex app-server (isolated):',count,'tools',flush=True)
            return count==(30 if Path(args[-2]).parent.name=='0.6.0' else 28 if Path(args[-2]).parent.name=='0.5.0' else 26 if Path(args[-2]).parent.name in ('0.4.0','0.4.1','0.4.2','0.4.3') else 25 if Path(args[-2]).parent.name=='0.3.0' else 21)
        except Exception as e:
            print('Codex test FAIL',type(e).__name__,str(e)[:180],flush=True)
            return False
        finally:stop(p)

def main():
    import register as r
    row=r.entries('codex').get(r.NAME)
    if not row:return print('dual_peers kaydi bulunamadi')
    args=row.get('args',[])
    exe=Path(row.get('command',''))
    if not exe.is_absolute() or exe.name.lower()!='python.exe' or not any(args==prefix+[str(r.BASE.with_name(v)/'bridge.py'),'codex'] for v,prefix in [('0.6.0',['-I','-B','-u']),('0.5.0',['-I','-B','-u']),('0.4.3',['-I','-B','-u']),('0.4.2',['-I','-B','-u']),('0.4.1',['-I','-B','-u']),('0.4.0',['-I','-B','-u']),('0.3.0',['-I','-B','-u']),('0.2.0',[]),('0.2.2',['-I','-B','-u']),('0.2.1',['-I','-B','-u'])]):
        return print('Standart 0.2.0, 0.2.1, 0.2.2 , 0.3.0 0.4.0 , 0.4.1 , 0.4.2 , 0.4.3 , 0.5.0 veya 0.6.0 kaydi bulunamadi. Komut calistirilmadi.')
    print('Codex kaydi:',args[-2], 'enabled:',row.get('enabled',True))
    if probe(str(exe),args,'codex'):client(dual.find_exe('codex'),str(exe),args)

if __name__=='__main__':main()
