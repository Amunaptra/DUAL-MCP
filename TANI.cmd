@echo off
setlocal
echo DUAL 0.4.1 - Salt okunur erisim kontrolu
"%SystemRoot%\System32\whoami.exe"
for %%V in (0.3.0 0.4.0 0.4.1) do (
 echo ==== %%V ====
 "%SystemRoot%\System32\icacls.exe" "%LOCALAPPDATA%\DUAL-MCP\%%V"
 type "%LOCALAPPDATA%\DUAL-MCP\%%V\bridge.py" >nul
 if errorlevel 1 (echo bridge.py OKUNAMADI) else (echo bridge.py OK)
)
pause
