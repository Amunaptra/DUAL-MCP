"""Cross-process consultation status. No message bodies or operating system PIDs in this table."""
import contextlib,json,re,time,uuid,sqlite3
import sessions,dual

@contextlib.contextmanager
def db():
    with sessions._db() as c:
        c.row_factory=sqlite3.Row
        c.execute("""CREATE TABLE IF NOT EXISTS runs18(
         run_id TEXT, host TEXT, peer TEXT, project TEXT, task TEXT, started REAL,
         timeout_s INTEGER, model TEXT, source TEXT, state TEXT DEFAULT 'queued',
         seconds REAL, reported TEXT, sid TEXT, PRIMARY KEY(run_id,peer))""")
        c.execute("CREATE TABLE IF NOT EXISTS timings20(run_id TEXT,peer TEXT,launched REAL, PRIMARY KEY(run_id,peer))")
        yield c

def launched(rid,peer,stamp):
    with db() as c:c.execute("INSERT OR REPLACE INTO timings20 VALUES(?,?,?)",(rid,peer,stamp))

def start(host,project,task,choices,timeout,rid=None):
    rid=rid or uuid.uuid4().hex
    with db() as c:
        c.execute("DELETE FROM runs18 WHERE started<?",(time.time()-30*86400,))
        c.execute('DELETE FROM timings20 WHERE run_id NOT IN (SELECT run_id FROM runs18)')
        for peer,(model,source) in choices.items():
            c.execute("INSERT INTO runs18(run_id,host,peer,project,task,started,timeout_s,model,source) VALUES (?,?,?,?,?,?,?,?,?)",
                      (rid,host,peer,project,task,time.time(),timeout,model,source))
    return rid

def check(rid,peer,phase=None):
    with db() as c:
        if phase:
            c.execute("UPDATE runs18 SET state=? WHERE run_id=? AND peer=? AND state IN ('queued','running')",(phase,rid,peer))
        row=c.execute('SELECT state FROM runs18 WHERE run_id=? AND peer=?',(rid,peer)).fetchone()
        if not row or row[0]=='stopping':raise dual.DualError('cancelled')

def finish(rid,peer,state,elapsed,used=None,sid=None):
    with db() as c:
        c.execute('UPDATE runs18 SET state=?,seconds=?,reported=?,sid=? WHERE run_id=? AND peer=?',
                  (state,round(elapsed,3),json.dumps(used or []),sid,rid,peer))
        import team60
        r=c.execute('SELECT project,task,host,model FROM runs18 WHERE run_id=? AND peer=?',(rid,peer)).fetchone()
        if r:team60.event(c,r['project'],r['task'],r['host'],rid,'peer_result',peer=peer,state=state,seconds=round(elapsed,3),requested=r['model'],reported=used or [],session_id=sid)

def status(host,a,cancel=False):
    rid=a.get('run_id')
    if 'run_id' in a or cancel:
        if not isinstance(rid,str) or not re.fullmatch('[a-f0-9]{32}',rid):raise ValueError()
    sql='host=?'
    args=[host]
    for k in ('run_id','project','peer'):
        if k in a:
            if not isinstance(a[k],str) or not a[k].strip():raise ValueError()
            sql+=' AND '+k+'=?'
            args.append(a[k])
    with db() as c:
        c.execute("""UPDATE runs18 SET state='interrupted' WHERE seconds IS NULL
          AND started+timeout_s+90<? AND state!='interrupted'""",(time.time(),))
        if cancel:
            count=c.execute("UPDATE runs18 SET state='stopping' WHERE "+sql+" AND state IN ('running','queued')",args).rowcount
            return {'stop_requested':count}
        rows=c.execute("SELECT * FROM runs18 WHERE "+sql+" ORDER BY seconds IS NULL AND state!='interrupted' DESC, started DESC LIMIT 40",args)
        results=[]
        for row in rows:
            d=dict(row)
            moment=c.execute("SELECT launched FROM timings20 WHERE run_id=? AND peer=?",(d['run_id'],d['peer'])).fetchone()
            d['process_started_at']=moment[0] if moment else None
            d['reported']=json.loads(d['reported'] or '[]')
            if d['seconds'] is None and d['state']!='interrupted':d['seconds']=round(max(0,time.time()-d['started']),2)
            results.append(d)
    return results

def health():
    result={}
    for peer in dual.AGENTS:
        try:dual.find_exe(peer);result[peer]='found'
        except dual.DualError:result[peer]='missing'
    with db() as c:c.execute('SELECT 1')
    return dict(version='0.6.0',cli=result,storage='ok',login='not checked',quota='not checked')
