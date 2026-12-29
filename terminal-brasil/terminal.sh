#!/bin/sh
set -e
cd "$(dirname "$0")"
if [ ! -f .venv/pronto ]; then
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Falta o Python 3.11 ou mais novo."; exit 1; }
  echo "Primeira vez: instalando as bibliotecas. Só acontece agora."
  python3 -m venv .venv
  .venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt
  touch .venv/pronto
fi
exec .venv/bin/python terminal.py
