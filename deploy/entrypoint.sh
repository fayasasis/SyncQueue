#!/bin/sh
set -e

echo "waiting for database..."
python - <<'PY'
import sys, time
import django
django.setup()
from django.db import connection
for attempt in range(60):
    try:
        connection.ensure_connection()
        sys.exit(0)
    except Exception as exc:  # noqa: BLE001
        print(f"db not ready ({exc.__class__.__name__}), retrying...", flush=True)
        time.sleep(2)
sys.exit("database never became reachable")
PY

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  python manage.py migrate --noinput
  python manage.py createcachetable
fi

if [ "${RUN_COLLECTSTATIC:-0}" = "1" ]; then
  python manage.py collectstatic --noinput --verbosity 0
fi

exec "$@"
