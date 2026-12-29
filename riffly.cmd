@echo off
setlocal
set "RIFFLY_PY=%~dp0.lab\mcp-venv\Scripts\python.exe"
if not exist "%RIFFLY_PY%" (
  echo Riffly control environment missing. See docs/cli-mcp.md. 1>&2
  exit /b 1
)
"%RIFFLY_PY%" "%~dp0riffly.py" %*
exit /b %errorlevel%
