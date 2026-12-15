#!/usr/bin/env bash
# Render build step. Frontend assets are committed in apps/api/app/static,
# so this only needs Node when you want to rebuild the UI on the server.
set -euo pipefail
python -m pip install --upgrade pip
pip install -r requirements.txt
