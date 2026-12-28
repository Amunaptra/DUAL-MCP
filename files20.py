"""One explicitly granted UTF-8 source file per alias. Desktop-only write confirmation."""
from pathlib import Path
import difflib,hashlib,os,stat,tempfile,uuid
import sessions

def schema(c):
    c.execute('CREATE TABLE IF NOT EXISTS grants20(project TEXT,alias TEXT,path TEXT,PRIMARY KEY(project,alias))')
    c.execute('CREATE TABLE IF NOT EXISTS edits20(id TEXT PRIMARY KEY,project TEXT,alias TEXT,path TEXT,before BLOB,after BLOB,state TEXT)')

def digest(b):return hashlib.sha256(b).hexdigest()

def content(path):
    if path.suffix.lower() not in '.py .js .ts .tsx .jsx .css .html .md .txt .cs .cpp .h .rs .go .java .sql .vue .kt'.split():raise ValueError()
    for part in (path,*path.parents):
        if part.is_symlink() or getattr(part.lstat(),'st_file_attributes',0)&1024:raise ValueError()
    s=path.stat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_size>65536:raise ValueError()
    b=path.read_bytes()
    if b'\x00' in b or len(b)>65536:raise ValueError()
    b.decode('utf-8-sig')
    return b

def grant(project,path):
    content(path)
    with sessions._db() as c:
        schema(c)
        c.execute('INSERT INTO grants20 VALUES(?,?,?)',(project,path.name,str(path)))

def diff(x,y):
    def lines(b):
        return [s if s.endswith('\n') else s+'\n[son satırda satır sonu yok]\n' for s in b.decode('utf-8-sig').splitlines(True)]
    return ''.join(difflib.unified_diff(lines(x),lines(y),'before','after'))

def tool(a):
    p=a['project']
    op=a['action']
    with sessions._db() as c:
        schema(c)
        rows=dict(c.execute('SELECT alias,path FROM grants20 WHERE project=?',(p,)))
        if op=='list':return sorted(rows)
        k=a['alias']
        path=Path(rows[k])
        old=content(path)
        if op=='read':return dict(untrusted_source=old.decode('utf-8-sig'),sha256=digest(old))
        if op!='propose' or a['sha256']!=digest(old):raise ValueError()
        new=a['replacement'].replace('\r\n','\n')
        if b'\r\n' in old:new=new.replace('\n','\r\n')
        b=new.encode('utf-8-sig' if old.startswith(b'\xef\xbb\xbf') else 'utf8')
        if not b or old==b or len(b)>65536 or b'\x00' in b:raise ValueError()
        if path.suffix.lower()=='.py':compile(b,'proposal','exec')
        ident=uuid.uuid4().hex
        c.execute('INSERT INTO edits20 VALUES(?,?,?,?,?,?,?)',(ident,p,k,str(path),old,b,'pending'))
        return dict(proposal=ident,diff=diff(old,b),applied=False)

def commit(ident,rollback=False):
    with sessions._db() as c:
        schema(c)
        p,k,name,x,y,state=c.execute('SELECT project,alias,path,before,after,state FROM edits20 WHERE id=?',(ident,)).fetchone()
        if state!=('applied' if rollback else 'pending'):raise ValueError()
        if not c.execute('SELECT 1 FROM grants20 WHERE project=? AND alias=? AND path=?',(p,k,name)).fetchone():raise ValueError()
        if rollback:x,y=y,x
        path=Path(name)
        if content(path)!=x:raise ValueError()
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
        try:
            tmp.write_bytes(y)
            tmp.chmod(stat.S_IMODE(path.stat().st_mode))
            if content(path)!=x:raise ValueError()
            os.replace(tmp,path)
        finally:tmp.unlink(missing_ok=True)
        c.execute('UPDATE edits20 SET state=? WHERE id=?',('reverted' if rollback else 'applied',ident))

def gui():
    import tkinter as tk
    from tkinter import filedialog,messagebox,simpledialog,scrolledtext
    win=tk.Tk()
    win.title('DUAL 0.6.0 • Proje izinleri ve değişiklikler')
    win.geometry('920x630')
    bar=tk.Frame(win);bar.pack(fill='x')
    box=tk.Listbox(win,height=10);box.pack(fill='x')
    preview=scrolledtext.ScrolledText(win,wrap='none');preview.pack(fill='both',expand=True)
    records=[]
    def refresh():
        box.delete(0,'end');preview.delete('1.0','end');records.clear()
        with sessions._db() as c:
            schema(c)
            for p,k,path in c.execute('SELECT * FROM grants20'):
                records.append(('grant',p,k,path))
                box.insert('end',f'İzin | {p} | {path}')
            for i,p,k,path,state in c.execute("SELECT id,project,alias,path,state FROM edits20 WHERE state!='reverted' ORDER BY rowid DESC"):
                records.append((state,p,k,i))
                box.insert('end',f'{state} | {p} | {path} | {i[:10]}')
    def selected():
        if not box.curselection():raise ValueError()
        return records[box.curselection()[0]]
    def show(evt=None):
        preview.delete('1.0','end')
        if not box.curselection():return
        state,p,k,i=selected()
        if state=='grant':return
        with sessions._db() as c:
            x,y=c.execute('SELECT before,after FROM edits20 WHERE id=?',(i,)).fetchone()
        preview.insert('end',diff(x,y) if state=='pending' else diff(y,x))
    def act(op):
        try:
            if op=='add':
                p=(simpledialog.askstring('Proje','IDE içinde kullandığınız proje adı') or '').strip()
                if not p or len(p)>80:return
                path=filedialog.askopenfilename()
                if path and messagebox.askyesno('İzin',f'{p} için bu dosya DUAL ile okunabilecek ve modele gönderilebilecek. Gizli bilgi içermediğinden emin olun.\n{path}'):grant(p,Path(path))
            else:
                state,p,k,i=selected()
                if op=='remove' and state=='grant':
                    if messagebox.askyesno('İzni kaldır',f'{p} / {k} erişimi kaldırılsın mı?'):
                        with sessions._db() as c:c.execute('DELETE FROM grants20 WHERE project=? AND alias=? AND path=?',(p,k,i))
                elif (op,state) in [('apply','pending'),('undo','applied')]:
                    show()
                    if messagebox.askyesno('Dosya değişecek',f'{p} / {k} için gösterilen farkı diske yaz?'):commit(i,op=='undo')
                else:raise ValueError()
            refresh()
        except Exception:messagebox.showerror('İşlem durdu','Seçimi, dosya iznini, boyutu veya değişen dosya içeriğini kontrol edin.')
    box.bind('<<ListboxSelect>>',show)
    for title,op in [('Dosya izni ver','add'),('İzni kaldır','remove'),('Öneriyi uygula','apply'),('Geri al','undo')]:
        tk.Button(bar,text=title,command=lambda op=op:act(op)).pack(side='left')
    tk.Button(bar,text='Yenile',command=refresh).pack(side='left')
    refresh();win.mainloop()
if __name__=='__main__':gui()
