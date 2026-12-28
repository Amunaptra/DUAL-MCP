"""One private working directory per project, host, task and peer. No project files mounted."""
from pathlib import Path
import os,json,uuid,hashlib,subprocess,datetime,concurrent.futures
import dual,sessions,models,tracking,time,threading

def directory(host,peer,project,task):
    token=hashlib.sha256(json.dumps([host,peer,project,task]).encode()).hexdigest()[:24]
    return Path(os.environ['LOCALAPPDATA'])/'DUAL-MCP'/'threads'/token

def cmd(peer,question,title,sid,model,timeout=85):
    flags=[] if model=="native" else ["--model",model]
    exe=dual.find_exe(peer)
    prompt=title+'\n'+dual.FIRST+question
    if peer=='claude':
        args=[exe,'-p','--restricted','--tools','','--strict-mcp-config',*flags,'--output-format','json']
        return args+(['--resume',sid] if sid else ['--name',title]),prompt
    if peer=='codex':
        args=[exe,'exec','--ignore-user-config','-s','read-only','--skip-git-repo-check','--json']
        return args+(['resume',*flags,sid,'-'] if sid else [*flags,'-']),prompt
    args=[exe,*flags,'--disable-slash-commands','--print-timeout',str(timeout)+'s','--output-format','json']
    if sid:args+=['--conversation',sid]
    args+=['-p',prompt]
    if len(subprocess.list2cmdline(args).encode('utf-16-le'))//2>dual.CMD_LIMIT:raise dual.DualError('command too long')
    return args,None

def unpack(peer,out):
    used=[]
    if peer=='codex':
        sid=text=None
        for line in dual.decode(out).splitlines():
            if not line.strip():continue
            x=json.loads(line)
            used=models.reported(x) or used
            if x.get('type')=='thread.started':sid=x['thread_id']
            if x.get('type')=='item.completed' and x['item'].get('type')=='agent_message':
                text=x['item']['text']
            if x.get('type')=='turn.failed':raise dual.DualError('turn failed')
        if not text or not text.strip():raise dual.DualError('empty response')
    else:
        d=json.loads(dual.decode(out))
        sid=d['session_id' if peer=='claude' else 'conversation_id']
        used=models.reported(d)
        text=dual.parse(peer,out,None,False)
    return str(uuid.UUID(sid)),text,used

def ask(host,peer,project,task,question,timeout,model,rid,source):
    tracking.check(rid,peer,"running")
    wd=directory(host,peer,project,task);wd.mkdir(parents=True,exist_ok=True)
    with sessions.slot(host,peer,project,task) as s:
        old=str(uuid.UUID(s.sid)) if s.sid else None
        import context50
        title=context50.title(project,task,host)
        argv,prompt=cmd(peer,question,title,old,model,timeout)
        env=dual.child_env()
        proc=subprocess.Popen(argv,cwd=wd,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            tracking.launched(rid,peer,time.time())
            # One communicate call even on Windows, so stdin is never sent twice.
            deadline=time.monotonic()+timeout
            future=concurrent.futures.Future()
            def communicate():
                try:future.set_result(proc.communicate(prompt.encode() if prompt else b''))
                except Exception as exc:future.set_exception(exc)
            threading.Thread(target=communicate,daemon=True).start()
            while not future.done():
                tracking.check(rid,peer)
                remaining=deadline-time.monotonic()
                if remaining<=0:raise dual.DualError('zaman aşımı')
                concurrent.futures.wait([future],timeout=min(.4,remaining))
            out,err=future.result()
            tracking.check(rid,peer,'saving')
        except Exception:
            if proc.poll() is None:dual.stop_owned(proc)
            raise
        if proc.returncode:raise dual.DualError('çıkış kodu '+str(proc.returncode))
        sid,text,used=unpack(peer,out)
        if old and sid!=old:raise dual.DualError('session id changed')
        if not s.save(sid):raise dual.DualError("session lock lost")
        record=dict(run_id=rid,source=source,requested=model,reported=used,time=datetime.datetime.now().astimezone().isoformat(timespec='seconds'),question=question,answer=text)
        with (wd.parent/(wd.name+'.jsonl')).open('a',encoding='utf8') as f:f.write(json.dumps(record)+'\n')
        return sid,text,used

def run(host,target,question,project,task,timeout,options=None):
    received=time.monotonic()
    peers=dual.peers(host,target)
    choices={n:models.explain(n,options or {}) for n in peers}
    rid=tracking.start(host,project,task,choices,timeout,(options or {}).get("id"))
    result=dict(run_id=rid,selected={n:v[0] for n,v in choices.items()},source={n:v[1] for n,v in choices.items()},
                durations={},reported={},peers=peers,answers={},errors={},ids={})
    def one(n):
        start=time.monotonic()
        sid=None
        used=[]
        state='failed'
        try:
            sid,answer,used=ask(host,n,project,task,question,timeout,choices[n][0],rid,choices[n][1])
            state='complete'
            return sid,answer,used
        except Exception as exc:
            if isinstance(exc,sessions.Busy):state='busy'
            elif str(exc)=='cancelled':state='cancelled'
            elif str(exc)=='zaman aşımı':state='timeout'
            raise
        finally:
            elapsed=round(time.monotonic()-start,3)
            result['durations'][n]=elapsed
            tracking.finish(rid,n,state,elapsed,used,sid)
    notify=(options or {}).get('progress')
    def progress(step,text):
        if notify and not options.get('background'):
            try:notify(step,len(peers),text)
            except (OSError,ValueError):pass
    def execute():
        progress(0,f"DUAL {rid} | Başlıyor: "+", ".join(peers))
        with concurrent.futures.ThreadPoolExecutor(len(peers)) as pool:
            jobs={pool.submit(one,n):n for n in peers}
            for step,j in enumerate(concurrent.futures.as_completed(jobs),1):
                n=jobs[j]
                try:result['ids'][n],result['answers'][n],result['reported'][n]=j.result()
                except Exception as e:result['errors'][n]=str(e)
                state='tamamlandı' if n in result['answers'] else 'yanıt alınamadı'
                progress(step,f"{n} {state} | {result['durations'].get(n,'?')} sn")
        if not (options or {}).get('id'):
            import desktop40
            desktop40.after(project,result['ids'].values())
    if (options or {}).get('background'):
        threading.Thread(target=execute,daemon=False).start()
        return dict(run_id=rid,peers=peers,background=True,dispatch_ms=round((time.monotonic()-received)*1000,3))
    execute()
    return result

def exchange(row):
    wd=directory(row['host'],row['peer'],row['project'],row['task'])
    with (wd.parent/(wd.name+'.jsonl')).open(encoding='utf8') as f:
        for line in f:
            if row['run_id'] in line:
                rec=json.loads(line)
                if rec.get('run_id')==row['run_id']:return rec
    return None

def transcript(host,project,task,peer,page):
    wd=directory(host,peer,project,task)
    file=wd.parent/(wd.name+'.jsonl')
    if not file.is_file():return 'Bu görüşmeye ait kayıt bulunamadı.'
    with file.open(encoding='utf8') as f:
        rows=[json.loads(line) for line in f if line.strip()]
    idx=len(rows)-page
    if idx<0:return 'Bu sayfa yok.'
    return json.dumps(dict(turn=idx+1,total=len(rows),**rows[idx]),ensure_ascii=False)
