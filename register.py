"""Install only our stdio tools, using provider-owned registration commands."""
import uuid,json,os,shutil,subprocess,sys,tempfile,tomllib
from pathlib import Path
import dual,deps,agy_config
NAME='dual_peers'
BASE=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'DUAL-MCP'/'0.6.0'
SRC=Path(__file__).resolve().parent
FILES=['team60.py','context50.py','desktop40.py','project30.py','check_mcp.py','KONTROL.cmd','agy_config.py','work.py','files20.py','PROJE.cmd','flows.py','tracking.py','models.py','persistent.py','sessions.py','OTURUMLAR.cmd','open_sessions.py','dual.py','bridge.py','deps.py','register.py','KALDIR.cmd','OKU.txt']
def locations():
    home=Path.home()
    return {'codex':Path(os.getenv('CODEX_HOME') or home/'.codex')/'config.toml',
        'claude':Path(os.environ['CLAUDE_CONFIG_DIR'])/'.claude.json' if os.getenv('CLAUDE_CONFIG_DIR') else home/'.claude.json',
        'agy':home/'.gemini/config/mcp_config.json'}
def entries(host):
    p=locations()[host]
    if not p.exists():return {}
    if host=='agy':return agy_config.parse(agy_config.read(p))[0].get('mcpServers',{})
    raw=p.read_text('utf-8-sig')
    if host=='codex':return tomllib.loads(raw).get('mcp_servers',{})
    return json.loads(raw).get('mcpServers',{})
def arguments(host):
    return (['-I','-B','-u'] if BASE.name in ('0.2.1','0.2.2','0.3.0','0.4.0','0.4.1','0.4.2','0.4.3','0.5.0','0.6.0') else [])+[str(BASE/'bridge.py'),host]
def ours(record,host):
    return isinstance(record,dict) and record.get('args')==arguments(host) and Path(record.get('command','')).name.lower() in ('python.exe','python','python3')
def command(host,remove):
    cli=[dual.find_exe(host),'mcp']
    scope=['--scope','user'] if host=='claude' else []
    if remove:return cli+['remove',*scope,NAME]
    extras=[]
    if host=='codex' and os.getenv('CLAUDE_CONFIG_DIR'):
        extras=['--env','CLAUDE_CONFIG_DIR='+os.environ['CLAUDE_CONFIG_DIR']]
    return cli+['add',*scope,*extras,NAME,'--',sys.executable,*arguments(host)]
def agy_edit(before,remove):
    path=locations()['agy']
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.is_symlink():raise RuntimeError('Bağlantılı yapılandırma değiştirilmedi.')
    raw=agy_config.read(path)
    data,_=agy_config.parse(raw)
    servers=data.setdefault('mcpServers',{})
    if servers!=before:raise RuntimeError('Ayarlar değişti, işlem durdu.')
    if remove: del servers[NAME]
    else: servers[NAME]=dict(command=sys.executable,args=arguments('agy'))
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
        tmp=Path(out.name)
        out.write((json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode())
    try:
        if (path.read_bytes() if path.exists() else None)!=raw:raise RuntimeError('Ayarlar değişti, işlem durdu.')
        if raw is not None:
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix='DUAL-oncesi-',suffix='.bak',delete=False) as b:b.write(raw)
            if Path(b.name).read_bytes()!=raw or agy_config.read(path)!=raw:raise RuntimeError('Yedek veya profil değişti.')
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def change(host,remove=False,*,cwd=None,expected=None):
    before=entries(host)
    if expected is not None and before.get(NAME)!=expected:raise RuntimeError('Profil değişti.')
    if NAME in before:
        if not ours(before[NAME],host):raise RuntimeError('Aynı adla başka kayıt var. Değiştirilmedi.')
        if not remove:return 'Zaten kayıtlı'
    elif remove:return 'Kayıt yok'
    if host=="agy":agy_edit(before,remove)
    else:
        result=subprocess.run(command(host,remove),cwd=cwd or BASE,timeout=60,stdin=subprocess.DEVNULL,capture_output=True)
        if result.returncode:raise RuntimeError('MCP işlemi başarısız, kod '+str(result.returncode))
    after=entries(host)
    if any(after.get(k)!=v for k,v in before.items() if k!=NAME):raise RuntimeError('Diğer MCP kayıtlarında fark saptandı. Ayarları kontrol edin.')
    if remove:
        if NAME in after:raise RuntimeError('Kaldırma doğrulanamadı.')
        return 'Kayıt kaldırıldı'
    if not ours(after.get(NAME),host):raise RuntimeError('Kayıt doğrulanamadı. Profil yolunu kontrol edin.')
    return 'Eklendi ve doğrulandı'
def stage():
    if BASE.exists():
        if any((BASE/f).read_bytes()!=(SRC/f).read_bytes() for f in FILES):
            raise RuntimeError('Hedefte farklı dosya bulundu. Üzerine yazılmadı.')
        return
    BASE.parent.mkdir(exist_ok=True,parents=True)
    # A direct sibling inherits the normal per-user parent permissions on Windows.
    d=BASE.with_name('.stage-'+uuid.uuid4().hex)
    d.mkdir(mode=0o777 if os.name=='nt' else 0o700)
    try:
        for f in FILES:
            shutil.copyfile(SRC/f,d/f)
            if (d/f).read_bytes()!=(SRC/f).read_bytes():raise RuntimeError('Kopya dogrulanamadi.')
        d.rename(BASE)
    except BaseException:
        shutil.rmtree(d,ignore_errors=True)
        raise

def elevated():
    if os.name!='nt':return False
    import ctypes
    return bool(ctypes.windll.shell32.IsUserAnAdmin())
def install(host):
    global BASE
    current=BASE
    old=current.with_name('0.5.0')
    record=entries(host).get(NAME)
    if not record or ours(record,host):return change(host)
    try:
        BASE=old
        for version in ('0.4.3','0.4.2','0.4.1','0.4.0','0.3.0','0.2.2','0.2.1','0.2.0','0.1.8','0.1.7','0.1.6','0.1.5'):
            if ours(record,host):break
            old=current.with_name(version)
            BASE=old
        if not ours(record,host) or set(record)-{'command','args','type','env'} or record.get('type','stdio')!='stdio' or record.get('env',{})!=({'CLAUDE_CONFIG_DIR':os.environ['CLAUDE_CONFIG_DIR']} if host=='codex' and os.getenv('CLAUDE_CONFIG_DIR') else {}):
            raise RuntimeError('Farklı kayıt bulundu. Değiştirilmedi.')
        if host=='agy':
            before=entries(host)
            if before.get(NAME)!=record:raise RuntimeError('Profil değişti.')
            BASE=current
            agy_edit(before,False)
            if not ours(entries(host).get(NAME),host):raise RuntimeError('Kayıt doğrulanamadı.')
            return 'Güncellendi ve doğrulandı'
        # Only match old registration data. Never stat or enter an inaccessible legacy directory.
        change(host,True,cwd=current,expected=record)
        BASE=current
        try:return change(host)
        except Exception:
            if NAME not in entries(host):
                BASE=old
                change(host,cwd=current)
            raise
    finally:BASE=current

def main(remove=False):
    errors=[]
    if not remove:
        if elevated():
            print('DURDU. Yonetici penceresini kapatin. KUR.cmd dosyasina normal kullanici olarak cift tiklayin.')
            return 1
        try:stage()
        except (OSError,RuntimeError) as e:
            print('DURDU. MCP kayitlari degismedi.',str(e))
            return 1
        import check_mcp
        for host in locations():
            if not check_mcp.probe(sys.executable,arguments(host),host,BASE.name):
                print('DURDU. MCP kayitlari degistirilmedi.')
                return 1
        errors=list(deps.ensure())
        if 'codex' not in errors:
            if not check_mcp.client(dual.find_exe('codex'),sys.executable,arguments('codex')):
                print('Codex on testi tamamlanamadi. Mevcut MCP kayitlari korunuyor.')
                return 1
    for host in locations():
        if host in errors:continue
        try:
            print(host,change(host,True) if remove else install(host))
            if not remove:
                record=entries(host)[NAME]
                if not check_mcp.probe(record['command'],record['args'],host,BASE.name):errors.append(host)
                else:print('KAYIT OK',host,BASE.name,'30 tools')
        except Exception as exc:
            print(host,'UYARI',str(exc)[:240]);errors.append(host)
    print('Eksik işlem var.' if errors else 'Tamamlandı.','Uygulamaları yeniden başlatın.')
    print('Klasör:',BASE)
    return int(bool(errors))
if __name__=='__main__':sys.exit(main('--remove' in sys.argv))
