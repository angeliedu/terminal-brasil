@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\pronto" goto abrir
set "PY=py -3"
py -3 --version >nul 2>&1 || set "PY=python"
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>nul
if errorlevel 1 (
  echo Falta o Python 3.11 ou mais novo. Instale em https://www.python.org/downloads/ e rode de novo.
  pause
  exit /b 1
)
echo Primeira vez: instalando as bibliotecas. So acontece agora.
%PY% -m venv .venv || goto erro
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt || goto erro
echo ok> ".venv\pronto"
:abrir
".venv\Scripts\python.exe" terminal.py
exit /b
:erro
echo A instalacao falhou. A mensagem acima diz o motivo.
pause
exit /b 1
