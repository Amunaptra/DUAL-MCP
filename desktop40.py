"""One project inbox across launchers. Never modify a vendor's history."""
import os,json,uuid,subprocess
from collections import deque
import dual,persistent,sessions,project30

def inbox(a):
    project=project30.location(a['root'])[2]
    action=a['action']
    with sessions._db() as db:
        db.execute('CREATE TABLE IF NOT EXISTS desktop40(project TEXT PRIMARY KEY,root TEXT)')
        if action=='enable':db.execute('INSERT OR REPLACE INTO desktop40 VALUES(?,?)',(project,a['root']))
        if action=='disable':db.execute('DELETE FROM desktop40 WHERE project=?',(project,))
        enabled=bool(db.execute('SELECT 1 FROM desktop40 WHERE project=?',(project,)).fetchone())
        if action in ('enable','disable'):return dict(project=project,auto_open=enabled)
        rows=db.execute('SELECT host,peer,task,sid,updated,lease FROM sessions WHERE project=? AND sid IS NOT NULL ORDER BY updated DESC',(project,)).fetchall()
    if action=='list':
        offset=(a.get('page',1)-1)*30
        return dict(project=project,auto_open=enabled,total=len(rows),sessions=[
            dict(host=h,peer=p,task=t,session_id=s,updated=u,busy=bool(lock))
            for h,p,t,s,u,lock in rows[offset:offset+30]])
    if not a.get('session_id'):return dict(status='session_id_required',project=project)
    sid=str(uuid.UUID(a['session_id']))
    matches=[r for r in rows if r[3]==sid]
    if len(matches)!=1:
        if action=='last':return dict(status='session_not_in_project',project=project)
        raise ValueError()
    host,peer,task,_,_,lease=matches[0]
    wd=persistent.directory(host,peer,project,task)
    data=dict(project=project,host=host,peer=peer,task=task,session_id=sid)
    if action=='read':
        page=a.get('page',1)
        tail=deque(maxlen=page)
        with wd.with_suffix('.jsonl').open(encoding='utf8') as f:
            for line in f:
                if line.strip():tail.append(line)
        if len(tail)<page:return dict(data,found=False)
        row=json.loads(tail[0])
        return dict(data,found=True,page=page,run_id=row.get('run_id'),time=row.get('time'),untrusted_answer=row['answer'])
    if action=='last':
        with sessions._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS launches42(project TEXT,sid TEXT,result TEXT,PRIMARY KEY(project,sid))')
            last=db.execute('SELECT result FROM launches42 WHERE project=? AND sid=?',(project,sid)).fetchone()
        return json.loads(last[0]) if last else dict(data,status='no_launch_record')
    if action!='open':raise ValueError()
    result=launch(peer,sid,wd,data,lease)
    import time
    result['attempted_at']=time.time()
    try:
        with sessions._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS launches42(project TEXT,sid TEXT,result TEXT,PRIMARY KEY(project,sid))')
            db.execute('INSERT OR REPLACE INTO launches42 VALUES(?,?,?)',(project,sid,json.dumps(result)))
    except Exception:result['record_failed']=True
    return result

def launch(peer,sid,wd,data,lease):
    if lease:return dict(data,status='busy')
    if peer=='agy':return dict(data,status='use_read_in_this_chat',terminal_resume='agy --conversation '+sid)
    try:
        if peer=='codex':
            os.startfile('codex://threads/'+sid)
        elif peer=='claude':
            exe=dual.find_exe('claude')
            data.update(launcher='claude_console',folder=wd.name)
            if not wd.is_dir():return dict(data,status='working_folder_missing')
            options={}
            if os.name=='nt':
                si=subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow=subprocess.SW_HIDE
                options.update(startupinfo=si,creationflags=subprocess.CREATE_NEW_CONSOLE)
            else:
                options.update(stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            # Do not attach the MCP stdio pipes to the desktop launcher.
            proc=subprocess.Popen([exe,'--desktop','--resume',sid],cwd=wd,close_fds=True,**options)
            try:code=proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                import threading
                threading.Thread(target=proc.wait,daemon=True).start()
                return dict(data,status='launch_pending_not_verified')
            data['exit_code']=code
            if code:return dict(data,status='launch_failed_use_read',reason='cli_exit')
        else:raise ValueError()
    except (OSError,subprocess.SubprocessError,dual.DualError,AttributeError) as err:
        if peer=='claude':data.update(reason=type(err).__name__,os_code=getattr(err,'winerror',None) or getattr(err,'errno',None))
        return dict(data,status='launch_failed_use_read')
    return dict(data,status='launch_requested_not_verified')

def after(project,ids):
    # Open only the sessions from this completed job, never every project session.
    try:
        if not project.startswith('proj-') or not ids:return
        with sessions._db() as db:
            row=db.execute('SELECT root FROM desktop40 WHERE project=?',(project,)).fetchone()
        if not row or project30.location(row[0])[2]!=project:return
        for sid in set(ids):
            if not sid:continue
            try:inbox(dict(root=row[0],action='open',session_id=sid))
            except Exception:continue
    except Exception:
        # A desktop integration must never change a review verdict.
        return

def open_run(host,a):
    import tracking
    project30.location(a['root'])
    key=a['legacy_project']
    if key.strip()!=key or key.startswith('proj-'):raise ValueError()
    records=tracking.status(host,dict(run_id=a['run_id']))
    if not records or any(r['project']!=key for r in records):
        return dict(status='legacy_run_mismatch')
    if any(r['state']!='complete' for r in records):return dict(status='run_not_complete')
    jobs=[]
    with sessions._db() as db:
        for r in records:
            peer,task=r['peer'],r['task']
            sid=str(uuid.UUID(r['sid']))
            row=db.execute('SELECT sid,lease FROM sessions WHERE host=? AND peer=? AND project=? AND task=?',(host,peer,key,task)).fetchone()
            if not row or row[0]!=sid or row[1]:return dict(status='busy_or_session_changed')
            jobs.append((peer,sid,persistent.directory(host,peer,key,task)))
    return dict(run_id=a['run_id'],legacy_project=key,results=[
        launch(peer,sid,wd,dict(peer=peer,session_id=sid),False) for peer,sid,wd in jobs])
