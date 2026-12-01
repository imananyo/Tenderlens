# Running Tenderlens 24×7

Tenderlens only collects data while it is running. On a laptop that means: not while the PC is off or asleep.
Two ways to keep it running.

## A. This PC (free, what is set up now)

- Database: PostgreSQL 17 (portable, per-user) — binaries `%LOCALAPPDATA%\Tenderlens\pgsql`, data `%LOCALAPPDATA%\Tenderlens\pgdata`,
  `localhost:5433` only. Managed by `scripts\postgres.ps1 init|start|stop|status`. Credentials live only in the git-ignored `.env`
  (`DATABASE_URL`) and `%LOCALAPPDATA%\Tenderlens\postgres-superuser.txt`.
- `Start Tenderlens.cmd` / `scripts\start.ps1` starts PostgreSQL, the API (with the scheduler) and the web app.
  `scripts\stop.ps1 -All` also stops background jobs and PostgreSQL.
- Start automatically at sign-in: `powershell -ExecutionPolicy Bypass -File scripts\autostart.ps1 enable` (adds `Tenderlens.cmd` to
  your Startup folder; `disable` removes it). To keep collecting while the lid is closed, set Windows *Power & battery → Screen and
  sleep → When plugged in, put my device to sleep after → Never*.
- Previous SQLite database (kept as a backup): `%LOCALAPPDATA%\Tenderlens\data\tenderlens-before-postgres-2026-11-29.db`.

Schedule (in-process scheduler, Asia/Kolkata): GeM new bids hourly · GeM results hourly (resumable scan, 120 days) · NIC portals every
2 h · World Bank every 6 h · full GeM re-read + cancelled list 01:30 · status refresh and deadline reminders hourly · alert digests 09:00.

## B. A server (always on) — needs an account you choose

Any Linux VM with Docker works (2 vCPU / 4 GB RAM / 40 GB disk is enough to start; an India region keeps latency to GeM low).
Choosing the provider, paying for it and creating the account are your decisions — Tenderlens does not do that for you.

```bash
git clone <your repo> tenderlens && cd tenderlens
cp .env.example .env                     # set SECRET_KEY, POSTGRES_PASSWORD, ADMIN_EMAIL/ADMIN_PASSWORD, SMTP_* for email alerts
docker compose up -d --build             # db, redis, api, worker, beat, web
docker compose logs -f beat worker       # ingestion runs appear here
```

- Put a reverse proxy with HTTPS (Caddy or nginx + Let's Encrypt) in front of `web:3410`; do not expose 8410 or 5432 publicly.
- The Celery beat schedule mirrors the local scheduler (every enabled source on its own interval, `gem-reconcile` at 01:30).
  Run a single `worker` container: job locks are files in the shared `/data` volume and use process IDs.
- Backups: `docker compose exec db pg_dump -U tenderlens -Fc tenderlens > tenderlens-$(date +%F).dump` (schedule it with cron).

### Moving this PC's data to the server

```powershell
# on this PC
$env:PGPASSWORD = (Get-Content "$env:LOCALAPPDATA\Tenderlens\postgres-superuser.txt")
& "$env:LOCALAPPDATA\Tenderlens\pgsql\bin\pg_dump.exe" -h localhost -p 5433 -U postgres -Fc tenderlens -f tenderlens.dump
```
```bash
# on the server (after `docker compose up -d db`)
docker compose cp tenderlens.dump db:/tmp/ && docker compose exec db pg_restore -U tenderlens -d tenderlens --clean --no-owner /tmp/tenderlens.dump
docker compose up -d
```

Status: the Docker stack has not been run on this machine (Docker is not installed here). The local PostgreSQL path (A) is verified:
the full test suite passes on PostgreSQL and the live data was migrated with matching row counts in all 39 tables.
