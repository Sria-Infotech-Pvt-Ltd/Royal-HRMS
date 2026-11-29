#!/usr/bin/env bash
# Brings up a LOCAL preview of AIRA HRMS from a clean checkout: Postgres in Docker (its own throwaway database), the Django backend
# on http://localhost:8000 and the Next.js dev server on http://localhost:3000, with 100 demo employees and a preview admin.
# Never touches backend/.env or a real database: every setting it needs is overridden in the environment of the processes it starts.
#
#   .claude/skills/run-aira-hrms/setup.sh          # from the repo root: set up (first run ~5 min) and start both servers
#   .claude/skills/run-aira-hrms/setup.sh stop     # stop both servers and remove the preview database container
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
WORK=${AIRA_RUN_DIR:-${TMPDIR:-/tmp}/aira-run}
DB_CONTAINER=aira-preview-pg
DB_PORT=55433
ADMIN_EMAIL=preview-admin@example.com
ADMIN_PASSWORD=Preview@12345

# backend/.env is read by config/settings.py, but django-environ never overrides a variable that is already set, so these win.
# DATABASE_URL: .env points at localhost:5432/hrms_dev. REDIS_URL empty: no Redis -> local-memory cache and Celery tasks run inline.
# DEBUG=True: with False, settings.py turns on SECURE_SSL_REDIRECT and every plain-http request gets a 301.
export DATABASE_URL=postgres://aira:aira@localhost:${DB_PORT}/aira_preview DB_SSL_MODE=disable REDIS_URL= DEBUG=True
export SARVAM_API_KEY= PROJECT_BUDGET_API_BASE_URL= PROJECT_BUDGET_API_KEY=

if [ "${1:-}" = "stop" ]; then
  for pidfile in "$WORK"/backend.pid "$WORK"/frontend.pid; do
    [ -f "$pidfile" ] && { pkill -P "$(cat "$pidfile")" 2>/dev/null || true; kill "$(cat "$pidfile")" 2>/dev/null || true; rm -f "$pidfile"; }
  done
  # `next dev` starts its server as a grandchild the pid files do not cover: free the two preview ports as well.
  for port in 8000 3000; do pids=$(lsof -tiTCP:$port -sTCP:LISTEN 2>/dev/null || true); [ -n "$pids" ] && kill $pids 2>/dev/null || true; done
  docker rm -f "$DB_CONTAINER" >/dev/null 2>&1 || true
  echo "stopped"
  exit 0
fi

mkdir -p "$WORK"
echo "==> work dir: $WORK"

echo "==> Python 3.13 venv + backend requirements"
[ -x "$WORK/venv/bin/python" ] || uv venv --python 3.13 "$WORK/venv"
uv pip install --python "$WORK/venv/bin/python" -q -r "$ROOT/backend/requirements.txt"
PY="$WORK/venv/bin/python"

echo "==> frontend packages"
[ -d "$ROOT/frontend/node_modules" ] || (cd "$ROOT/frontend" && npm ci --no-audit --no-fund)

echo "==> playwright-core for the driver (kept out of the project)"
[ -d "$WORK/pw/node_modules/playwright-core" ] || npm i --prefix "$WORK/pw" playwright-core@1.48.2 --no-audit --no-fund >/dev/null

echo "==> Postgres 16 in Docker on port $DB_PORT"
docker info >/dev/null 2>&1 || { echo "Docker is not running: start Docker Desktop (open -a Docker) and run this again." >&2; exit 1; }
docker start "$DB_CONTAINER" >/dev/null 2>&1 || docker run -d --name "$DB_CONTAINER" -e POSTGRES_USER=aira -e POSTGRES_PASSWORD=aira \
  -e POSTGRES_DB=aira_preview -p "$DB_PORT":5432 postgres:16 >/dev/null
for _ in $(seq 1 60); do docker exec "$DB_CONTAINER" pg_isready -U aira >/dev/null 2>&1 && break; sleep 1; done

cd "$ROOT/backend"
echo "==> migrate"
"$PY" manage.py migrate --noinput 2>&1 | grep -v '^Invalid line' | tail -1

echo "==> company + preview admin"
# The logo is the file already on ImageKit (what https://aira.nxsys.in/api/company/public-branding/ returns): only its path is
# recorded, nothing is uploaded.
"$PY" manage.py shell -c "
from django.utils import timezone
from apps.accounts.models import Company, User
company = Company.objects.first() or Company()
company.company_name = 'SRIA INFOTECH PRIVATE LIMITED'
company.portal_url = 'http://localhost:3000'
company.logo.name = 'company/Sria_Logo_3kZ8wrk_T.png'
company.save()
admin = User.objects.filter(email='$ADMIN_EMAIL').first() or User.objects.create_superuser(email='$ADMIN_EMAIL', password='$ADMIN_PASSWORD', full_name='Preview Admin')
admin.account_activated_at = admin.account_activated_at or timezone.now()
admin.save()
" 2>&1 | grep -v '^Invalid line' || true

echo "==> demo workforce (100 @example.com employees; re-running continues where it stopped)"
"$PY" manage.py seed_demo_workforce --confirm-demo-server --skip-payroll --actor-email "$ADMIN_EMAIL" 2>&1 | grep -v '^Invalid line' | tail -2

echo "==> start servers"
# stdin from /dev/null and `exec` in the subshell: otherwise a copy of this script stays attached to the caller's output pipe and
# `setup.sh | tail` never returns.
nohup "$PY" manage.py runserver localhost:8000 > "$WORK/backend.log" 2>&1 < /dev/null &
echo $! > "$WORK/backend.pid"
(cd "$ROOT/frontend" && NEXT_PUBLIC_API_URL=http://localhost:8000 exec nohup npm run dev > "$WORK/frontend.log" 2>&1 < /dev/null) &
echo $! > "$WORK/frontend.pid"

for _ in $(seq 1 90); do
  curl -s -o /dev/null -m 5 http://localhost:8000/api/company/public-branding/ && curl -s -o /dev/null -m 60 http://localhost:3000/login && break
  sleep 2
done
curl -s -o /dev/null -w "backend  %{http_code}  http://localhost:8000/api/company/public-branding/\n" http://localhost:8000/api/company/public-branding/
curl -s -o /dev/null -w "frontend %{http_code}  http://localhost:3000/login\n" -m 60 http://localhost:3000/login
echo "==> ready: http://localhost:3000   sign in as $ADMIN_EMAIL / $ADMIN_PASSWORD   (logs: $WORK/*.log)"
