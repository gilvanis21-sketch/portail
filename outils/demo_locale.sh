#!/usr/bin/env bash
# Lance le Portail sur le poste, sans base ni cache : utile pour verifier en
# dix secondes que le code tourne avant de le conteneuriser.
#
#   outils/demo_locale.sh          # http://localhost:8000
set -euo pipefail

readonly RACINE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RACINE"

if [[ ! -d venv ]]; then
  python3 -m venv venv
  ./venv/bin/pip install --quiet -r requirements.txt
fi

export INSTANCE="${INSTANCE:-portail-local}"
unset DATABASE_URL REDIS_URL          # mode demonstration : SQLite local
echo "Portail sur http://localhost:8000  (instance ${INSTANCE}, base SQLite)"
exec ./venv/bin/gunicorn --bind 0.0.0.0:8000 --workers 2 portail:app
