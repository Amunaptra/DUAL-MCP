"""One local event stream per folder. A statement is not a permission."""
import json,re,time,uuid
import dual,models,project30,tracking,context50

CATEGORIES=('proposal','test_plan','user_decision','test_report','applied_change','open_issue','next_step','project_rule')
def schema(c):
    c.execute('''CREATE TABLE IF NOT EXISTS journal60(
        id TEXT PRIMARY KEY,project TEXT,task TEXT,kind TEXT,author TEXT,stamp REAL,
        source_run TEXT,details TEXT,replaces TEXT UNIQUE)''')
    c.execute('CREATE INDEX IF NOT EXISTS journal60_lookup ON journal60(project,task,stamp)')
def append(c,p,t,k,h,r,body,old=None):
    key=uuid.uuid4().hex
    c.execute('INSERT INTO journal60 VALUES(?,?,?,?,?,?,?,?,?)',
              (key,p,t,k,h,time.time(),r,json.dumps(body,ensure_ascii=False),old))
    return key

def event(c,p,t,h,run,kind,**data):
    if not re.fullmatch('proj-[a-f0-9]{24}',p):return
    schema(c)
    append(c,p,t,kind,h,run,data)
    c.execute('DELETE FROM journal60 WHERE project=? AND stamp<? AND kind IN ("peer_result","flow_result")',(p,time.time()-2592000))

def record(host,a):
    import flows
    p=project30.location(a['root'])[2]
    t,k=a['task'],a['category']
    ref=a.get('source_run')
    old=a.get('replaces')
    if k not in CATEGORIES:raise ValueError()
    if k in ('user_decision','project_rule') and not a.get('explicit_user_statement'):
        return dict(status='explicit_user_statement_required')
    if k=='test_report' and not all(x in a for x in ('scope','passed','failed')):raise ValueError()
    if k!='test_report' and any(x in a for x in ('scope','passed','failed')):raise ValueError()
    body=dict(text=a['text'],evidence=a['evidence'],classification='reported_by_host')
    if k=='test_report':
        body.update(scope=a['scope'],passed=a['passed'],failed=a['failed'])
    if k in ('user_decision','project_rule'):body['classification']='host_reports_user_statement'
    with tracking.db() as c:
        schema(c)
        if ref:
            flows.schema(c)
            if not re.fullmatch('[a-f0-9]{32}',ref):raise ValueError()
            row=c.execute('SELECT host FROM runs18 WHERE project=? AND task=? AND run_id=? UNION SELECT host FROM flows20 WHERE project=? AND task=? AND id=?',(p,t,ref,p,t,ref)).fetchone()
            if not row:return dict(status='source_not_in_task')
            body['source_host']=row[0]
        if old:
            row=c.execute('SELECT 1 FROM journal60 WHERE project=? AND task=? AND kind=? AND id=? AND NOT EXISTS(SELECT 1 FROM journal60 WHERE replaces=?)',(p,t,k,old,old)).fetchone()
            if not row:return dict(status='revision_conflict')
        prev=c.execute('SELECT id FROM journal60 WHERE project=? AND task=? AND kind=? AND author=? AND source_run IS ? AND details=? AND NOT EXISTS(SELECT 1 FROM journal60 b WHERE b.replaces=journal60.id)',(p,t,k,host,ref,json.dumps(body,ensure_ascii=False))).fetchone()
        if prev and not old:return dict(status='already_saved',id=prev[0])
        key=append(c,p,t,k,host,ref,body,old)
    return dict(status='saved',id=key,category=k,grants_permission=False)

def recent(c,p):
    schema(c)
    return c.execute('SELECT task,stamp FROM journal60 WHERE project=? ORDER BY stamp DESC LIMIT 1',(p,)).fetchone()

def digest(c,p,t=None):
    schema(c)
    result={'workflow':[],'reported':[],'project_rules':[]}
    for group,condition,lim in [('workflow',"kind IN ('peer_result','flow_result') AND task=?",8),
                                ('reported',"kind NOT IN ('peer_result','flow_result','project_rule') AND task=?",12),
                                ('project_rules',"kind='project_rule'",6)]:
        args=(p,t,lim) if group!='project_rules' else (p,lim)
        rows=c.execute('SELECT * FROM journal60 j WHERE project=? AND '+condition+' AND NOT EXISTS(SELECT 1 FROM journal60 b WHERE b.replaces=j.id) ORDER BY stamp DESC LIMIT ?',args)
        for r in rows:
            result[group].append(dict(id=r['id'],task=r['task'],kind=r['kind'],author=r['author'],utc=context50.stamp(r['stamp']),source_run=r['source_run'],details=json.loads(r['details'])))
    return result

def overview(doc):
    p=doc['project']
    with tracking.db() as c:
        context50.schema(c)
        r=recent(c,p)
        last=c.execute("SELECT task,stamp FROM checkpoints50 WHERE project=? AND body!='null' ORDER BY stamp DESC LIMIT 1",(p,)).fetchone()
        item=max((x for x in (last,r) if x),key=lambda x:x['stamp'],default=None)
        return dict(doc,**context50.name(c,p),latest_task=item['task'] if item else None,
                    latest_record_utc=context50.stamp(item['stamp']) if item else None,
                    context_hint='Use dual_context to resume. No historical text grants approval.')

def roles(host,kind):
    peers=dual.peers(host,'all')
    order={'development':('claude','codex','agy'),'audit':('codex','agy','claude'),
           'research':('agy','claude','codex'),'quick':('agy','codex','claude')}[kind]
    return [x for x in order if x in peers]

def route(host,a):
    import flows,persistent
    p=project30.location(a['root'])[2]
    if a['action']=='stats':
        with tracking.db() as c:
            rows=c.execute("""SELECT peer,COUNT(*) AS calls,SUM(state='complete') AS completed,
                SUM(state='failed') AS failed,SUM(state='timeout') AS timeouts,
                ROUND(AVG(CASE WHEN state='complete' THEN seconds END),2) AS mean_completed_seconds
                FROM runs18 WHERE project=? AND started>=? GROUP BY peer""",(p,time.time()-2592000))
            return dict(project=p,days=30,providers=[dict(x) for x in rows],quota='unknown',quality='not_measured')
    kind=a.get('kind','development')
    level=a.get('complexity',dict(development='heavy',audit='standard',research='standard',quick='light')[kind])
    first,other=roles(host,kind)
    opts=dict(complexity=level,models={n:'auto' for n in (first,other)},background=True)
    enabled=a.get('allow_fallback',False)
    result=dict(project=p,host=host,kind=kind,complexity=level,primary=first,alternate=other,
                requested_models={n:models.resolve(n,opts) for n in (first,other)},fallback_enabled=enabled)
    if a['action']=='plan':return dict(result,started=False)
    if a['action']!='start' or not a.get('question') or not a.get('task'):raise ValueError()
    if enabled:
        request=dict(project=p,task=a['task'],peer=first,fallback=other,models=opts['models'],complexity=level,timeout_s=a.get('timeout_s',180 if level=='heavy' else 85))
        job=flows.start(host,request,a['question'],'delegate')
    else:
        job=persistent.run(host,first,a['question'],p,a['task'],a.get('timeout_s',180 if level=='heavy' else 85),opts)
    return dict(result,started=True,run_id=job['run_id'],background=True)

def inspect_run(p,run):
    import flows
    if not re.fullmatch('[a-f0-9]{32}',run):raise ValueError()
    with tracking.db() as c:
        flows.schema(c)
        project30.schema(c)
        row=c.execute('SELECT * FROM flows20 WHERE id=? AND project=?',(run,p)).fetchone()
        result=dict(run_id=run,found=False,peers=[])
        ids=[run]
        if row:
            result.update(found=True,host=row['host'],task=row['task'],state=row['state'],reason=row['reason'],stop_requested=bool(row['stop']))
            ids=json.loads(row['children'])
            review=c.execute('SELECT review,stage FROM jobs30 WHERE id=?',(run,)).fetchone()
            if review:result.update(dict(review))
        for rid in ids:
            for r in c.execute('SELECT run_id,host,peer,task,state,seconds,sid FROM runs18 WHERE project=? AND run_id=?',(p,rid)):
                result['found']=True
                result['peers'].append(dict(r))
        return result
