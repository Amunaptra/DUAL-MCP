@echo off
setlocal
cd /d "%~dp0" || exit /b 1
py -3 -c "import sys;sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if not errorlevel 1 goto usepy
python -c "import sys;sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if not errorlevel 1 goto usepython
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" goto localpy
if not exist "%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe" goto missing
echo Python 3.13 kuruluyor...
"%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe" install --id Python.Python.3.13 --exact --source winget --scope user --no-upgrade --silent
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" goto localpy
:missing
echo Python 3.11+ ve WinGet gerekli. https://aka.ms/getwinget
echo Kurulum tamamlandiysa KUR.cmd dosyasini tekrar acin.
pause
exit /b 1
:localpy
"%LOCALAPPDATA%\Programs\Python\Python313\python.exe" -B register.py
goto done
:usepy
py -3 -B register.py
goto done
:usepython
python -B register.py
:done
pause
