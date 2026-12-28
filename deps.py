import os,subprocess
from pathlib import Path
import dual
PACKAGES={'claude':'Anthropic.ClaudeCode','codex':'OpenAI.Codex','agy':'Google.AntigravityCLI'}

def check(name):
    exe=dual.find_exe(name)
    p=subprocess.run([exe,'--version'],stdin=subprocess.DEVNULL,capture_output=True,timeout=20,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode: raise RuntimeError('Sürüm denetimi başarısız')
    return (p.stdout or p.stderr).decode('utf8','replace').strip()[:100]

def ensure():
    errors={}
    winget=Path(os.environ['LOCALAPPDATA'])/'Microsoft/WindowsApps/winget.exe'
    for name,pkg in PACKAGES.items():
        try:
            try: dual.find_exe(name)
            except dual.DualError:
                print('Kuruluyor',pkg,flush=True)
                if not winget.is_file(): raise RuntimeError('Microsoft App Installer (WinGet) eksik. https://aka.ms/getwinget')
                r=subprocess.run([str(winget),'install','--id',pkg,'--exact','--source','winget','--scope','user','--no-upgrade','--silent'],timeout=600)
                try: dual.find_exe(name)
                except dual.DualError: raise RuntimeError(f'WinGet kodu {r.returncode}. {name}.exe bulunamadı. KUR.cmd tekrar denenebilir.')
            print(pkg,check(name),flush=True)
        except (OSError,RuntimeError,dual.DualError,subprocess.TimeoutExpired) as e:
            errors[name]=str(e)
            print(pkg,'UYARI',str(e),flush=True)
    return errors
