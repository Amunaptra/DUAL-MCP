import subprocess,uuid,datetime,json
import dual,persistent,sessions

def clean(s):
    return ''.join(c for c in s if c.isprintable() or c in '\n\t')

def main():
    with sessions._db() as db:
        rows=db.execute('SELECT host,peer,project,task,sid,updated FROM sessions WHERE sid IS NOT NULL ORDER BY updated DESC').fetchall()
    if not rows:return print('Henüz kayıt yok.')
    for i,(h,n,p,t,s,u) in enumerate(rows,1):
        print(i,datetime.datetime.fromtimestamp(u).strftime('%d.%m %H:%M'),clean(f'{p} | {t} | {h} -> {n}'))
    k=input('Oturum numarası (Enter ile çık) ').strip()
    if not k.isdecimal() or not 1<=int(k)<=len(rows):return
    h,n,p,t,s,u=rows[int(k)-1]
    sid=str(uuid.UUID(s))
    print(sid)
    choice=input('Enter = oku, T = terminalde sürdür'+(', D = Claude Desktop ile aç' if n=='claude' else '')+' ').strip().lower()
    wd=persistent.directory(h,n,p,t)
    if not choice:
        with (wd.parent/(wd.name+'.jsonl')).open(encoding='utf8') as f:
            for line in f:
                r=json.loads(line)
                print('Model',clean(str(r.get('requested','?'))), 'CLI', clean(str(r.get('reported') or '?')))
                print(clean(f"\n{r['time']}\n{h} > {r['question']}\n{n} > {r['answer']}"))
        return
    if choice=='d' and n=='claude':args=['--desktop','--resume',sid]
    elif choice=='t':args={'claude':['--resume',sid],'codex':['resume',sid],'agy':['--conversation',sid]}[n]
    else:return
    subprocess.run([dual.find_exe(n),*args],cwd=wd,check=True)
if __name__=='__main__':
    try:main()
    except Exception as e:print('Açılamadı.',type(e).__name__)
