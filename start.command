#!/bin/zsh
set -eu
cd "${0:A:h}"
if [[ ! -x .venv/bin/python ]]; then
  /usr/bin/python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import fastapi, uvicorn, httpx, dotenv' 2>/dev/null; then
  .venv/bin/python -m pip install -r assistant/requirements.txt
fi
exec .venv/bin/python -m uvicorn main:app --app-dir assistant --host 127.0.0.1 --port 8765
