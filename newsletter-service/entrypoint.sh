#!/usr/bin/env bash
set -euo pipefail

# Apply database migrations, then launch the server.
echo "Running database migrations..."
alembic upgrade head

echo "Starting server..."
# --forwarded-allow-ips="*" trusts the platform's proxy so X-Forwarded-For is
# honored and request.client.host reflects the real client IP (needed for
# per-client rate limiting behind DigitalOcean's load balancer).
# No --access-logfile: that disables uvicorn's default access log (raw IP + full
# request line, which would leak tokens). We emit our own hashed access log via
# access_log_middleware instead. --error-logfile stays for startup/errors.
exec gunicorn app.main:app \
  --worker-class uvicorn.workers.UvicornWorker \
  --workers "${WEB_CONCURRENCY:-2}" \
  --bind "0.0.0.0:${PORT:-8000}" \
  --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-*}" \
  --error-logfile -
