@echo off
setlocal
cd /d "%~dp0" || exit /b 1
py -3 -c "import sys;sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if not errorlevel 1 goto usepy
python -c "import sys;sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if not errorlevel 1 goto usepython
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" goto localpy
echo Python 3.11+ gerekli.
pause
exit /b 1
:localpy
"%LOCALAPPDATA%\Programs\Python\Python313\python.exe" -B register.py --remove
goto done
:usepy
py -3 -B register.py --remove
goto done
:usepython
python -B register.py --remove
:done
pause
