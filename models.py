"""Model preferences shared by all DUAL initiators on this Windows account."""
import os,json,re,subprocess
from pathlib import Path
import dual,sessions

LEVELS=('light','standard','heavy')
SLOTS=('default',*LEVELS)
BASE={'claude':(dual.CLAUDE_MODEL,'sonnet',dual.CLAUDE_MODEL,dual.CLAUDE_MODEL),
      'codex':('native','gpt-6.2-sol','native','gpt-6.3-astra'),
      'agy':('native','gemini-4-neon-low','native','gemini-4-neon-high')}
def valid(s):
    return isinstance(s,str) and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:+-]{0,119}',s))

def prefs(peer,slot=None,value=None):
    if peer not in BASE:raise ValueError()
    with sessions._db() as db:
        db.execute('CREATE TABLE IF NOT EXISTS model_preferences(peer TEXT,slot TEXT,value TEXT,PRIMARY KEY(peer,slot))')
        if slot is not None:
            if slot not in SLOTS or not valid(value) or (value=='auto' and slot!='default'):raise ValueError()
            if value=='reset':db.execute('DELETE FROM model_preferences WHERE peer=? AND slot=?',(peer,slot))
            else:db.execute('INSERT OR REPLACE INTO model_preferences VALUES(?,?,?)',(peer,slot,value))
        return dict(zip(SLOTS,BASE[peer]))|dict(db.execute('SELECT slot,value FROM model_preferences WHERE peer=?',(peer,)))

def resolve(peer,options):
    return explain(peer,options)[0]

def explain(peer,options):
    levels=prefs(peer)
    m=options.get('models',{}).get(peer,options.get('model',levels['default']))
    source='explicit' if peer in options.get('models',{}) or 'model' in options else 'default'
    if m=='auto':
        level=options.get('complexity','standard')
        source+=' -> auto -> '+level
        m=levels[level]
    if m=='native':source+=' -> CLI'
    if not valid(m) or m in ('reset','auto'):raise ValueError()
    return m,source

def catalog(peer):
    info={'preferences':prefs(peer)}
    try:
        if peer=='claude':
            info.update(source='CLI aliases and preset, access not verified',models=[dual.CLAUDE_MODEL,'fable','opus','sonnet','haiku'])
        elif peer=='codex':
            path=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')/'models_cache.json'
            data=json.loads(path.read_text('utf-8-sig'))
            info.update(source='local CLI cache, may be stale',models=[m['slug'] for m in data['models'] if m.get('visibility')=='list' and valid(m.get('slug'))])
        else:
            r=subprocess.run([dual.find_exe(peer),'models'],stdin=subprocess.DEVNULL,capture_output=True,timeout=15,check=True,env=dual.child_env(),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            info.update(source='agy models',models=[s.split()[0] for s in dual.decode(r.stdout).splitlines() if s.split() and valid(s.split()[0]) and '-' in s.split()[0]])
    except Exception:info.update(source='unavailable',models=[])
    return info

def reported(d):
    u=d.get('modelUsage')
    if isinstance(u,dict) and u:return [k for k in u if valid(k)]
    for k in ('model','model_id','modelId','model_name'):
        if valid(d.get(k)):return [d[k]]
    for key in ('metadata','usage','response_metadata','responseMetadata'):
        sub=d.get(key)
        if isinstance(sub,dict):
            for field in ('model','model_id','modelId','model_name'):
                if valid(sub.get(field)):return [sub[field]]
    return []

def tool(name,a):
    if not isinstance(a,dict):raise ValueError()
    if name=='dual_models' and set(a)<= {'peer'}:
        return {p:catalog(p) for p in ([a['peer']] if 'peer' in a else dual.AGENTS)}
    if name=='dual_set_model' and set(a)=={'peer','slot','model'} and a['slot'] in SLOTS:
        return prefs(a['peer'],a['slot'],a['model'])
    raise ValueError()
