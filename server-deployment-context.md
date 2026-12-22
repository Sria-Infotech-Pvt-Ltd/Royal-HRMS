# Server Deployment Context --- Hostinger KVM 4

> **Purpose:** This document describes the current production VPS so a
> developer/AI assistant can design and deploy a **new application
> without disturbing the existing CareerBuddy application**.
>
> **Important:** This document intentionally excludes passwords, API
> keys, Django secrets, database credentials, tokens, and `.env` values.

------------------------------------------------------------------------

## 1. Critical deployment rule

### 🔴 DO NOT TOUCH existing production resources

The following belong to the existing application and must not be
deleted, renamed, restarted, reconfigured, or reused without explicit
approval:

-   Existing application directory:
    -   `/var/www/careerbuddy4u/app`
-   Existing Python virtual environment:
    -   `/var/www/careerbuddy4u/app/.venv`
-   Existing Supervisor program:
    -   `careerbuddy_daphne`
-   Existing application port:
    -   `127.0.0.1:8000`
-   Existing MySQL database:
    -   `business_english_lms`
-   Existing Redis:
    -   `127.0.0.1:6379`
-   Existing Nginx site:
    -   `/etc/nginx/sites-available/careerbuddy4u`
-   Existing production domain:
    -   `careerbuddy4u.com`
    -   `www.careerbuddy4u.com`
-   Existing application's `.env`:
    -   `/var/www/careerbuddy4u/app/.env`
-   Existing application logs:
    -   `/var/log/careerbuddy_daphne.err.log`
    -   `/var/log/careerbuddy_daphne.out.log`

### 🟢 New application isolation requirements

The new application should have:

-   A separate application directory
-   A separate Python virtual environment
-   A separate Linux service/process
-   A separate PostgreSQL database
-   A separate PostgreSQL database user
-   A separate local application port
-   A separate Nginx server block
-   A separate domain/subdomain
-   Separate logs
-   Separate environment configuration
-   No dependency on the existing application's `.venv`
-   No dependency on the existing MySQL database
-   No reuse of the existing Redis database unless explicitly designed
    and isolated

Do not deploy the new application into `/var/www/careerbuddy4u/app`.

------------------------------------------------------------------------

# 2. VPS / Hostinger

-   Provider: Hostinger
-   VPS plan: KVM 4
-   Hostname: `srv1795199`
-   Hostinger hostname shown: `srv1795199.hstgr.cloud`
-   IPv4: `2.25.73.246`
-   OS: Ubuntu 24.04.4 LTS
-   Architecture: x86_64
-   Virtualization: KVM
-   Kernel: Linux 6.8.0-124-generic
-   Hardware presented by virtualization: QEMU / AMD EPYC 9354P model

------------------------------------------------------------------------

# 3. Compute resources

From the server inspection:

-   CPU: 4 vCPUs
-   RAM: approximately 15 GiB
-   Current available RAM at inspection: approximately 14 GiB
-   Swap: **0 B / no swap configured**
-   Root filesystem: approximately 193 GB
-   Used disk: approximately 8.7 GB
-   Available disk: approximately 185 GB
-   Root filesystem type: ext4

At inspection time, resource usage was low:

-   CPU: approximately 2%
-   Memory: approximately 10%
-   Disk: approximately 5%

These are point-in-time observations, not capacity guarantees.

------------------------------------------------------------------------

# 4. Existing application

## Application

Existing application appears to be a Python/Django application.

Location:

``` text
/var/www/careerbuddy4u/app
```

Project structure observed includes:

``` text
manage.py
business_english_lms/
accounts_app/
career_app/
employer_portal/
jam_app/
jobs_app/
users/
core/
activities/
templates/
staticfiles/
media/
protected_media/
.venv/
.git/
requirements.txt
```

The project contains multiple Django apps/modules and appears to be a
substantial production application.

## Python environment

Virtual environment:

``` text
/var/www/careerbuddy4u/app/.venv
```

Python:

``` text
3.12.3
```

Installed Django:

``` text
5.2.17
```

Installed Daphne:

``` text
4.2.2
```

Installed Channels:

``` text
4.3.2
```

Installed mysqlclient:

``` text
2.2.8
```

The project's `requirements.txt` declares Django, mysqlclient,
python-decouple, Pillow, Daphne, Channels, requests, PDF/DOCX libraries,
Razorpay, phonenumbers, etc.

## Existing application server

Supervisor configuration shows:

``` text
[program:careerbuddy_daphne]

command=/var/www/careerbuddy4u/app/.venv/bin/daphne -b 127.0.0.1 -p 8000 business_english_lms.asgi:application

directory=/var/www/careerbuddy4u/app

user=www-data

autostart=true
autorestart=true
```

Therefore the existing application is served by Daphne on:

``` text
127.0.0.1:8000
```

Supervisor configuration file:

``` text
/etc/supervisor/conf.d/careerbuddy.conf
```

Supervisor version:

``` text
4.2.5
```

Do not stop/restart/reload this process during new application
deployment.

------------------------------------------------------------------------

# 5. Existing Git repository

The existing application has a Git remote:

``` text
origin  github-careerbuddy:srinivas1543/Career_Buddy_LMS.git
```

This indicates the existing application is associated with a GitHub
repository.

Do not perform `git pull`, `git reset`, `git checkout`, or other
repository-changing operations on the existing production directory
unless explicitly authorized.

------------------------------------------------------------------------

# 6. Existing environment configuration

The existing application has:

``` text
/var/www/careerbuddy4u/app/.env
```

Observed variable names include:

``` text
SECRET_KEY
SARVAM_API_KEY
DEBUG
DB_NAME
DB_USER
DB_PASSWORD
DB_HOST
DB_PORT
EMAIL_BACKEND
EMAIL_HOST
EMAIL_PORT
EMAIL_USE_TLS
EMAIL_USE_SSL
EMAIL_HOST_USER
EMAIL_HOST_PASSWORD
DEFAULT_FROM_EMAIL
ALLOWED_HOSTS
PAYMENT_MODE
RAZORPAY_KEY_ID
RAZORPAY_KEY_SECRET
```

**Secret values are intentionally not included in this document.**

Existing database host was confirmed as:

``` text
DB_HOST=localhost
```

Existing database name was confirmed as:

``` text
DB_NAME=business_english_lms
```

Do not expose or copy the existing `.env` into the new application.

------------------------------------------------------------------------

# 7. Existing database and cache

## MySQL

MySQL is installed and running.

Observed listener:

``` text
127.0.0.1:3306
```

Existing application database:

``` text
business_english_lms
```

The MySQL root account does not permit passwordless login through:

``` text
mysql
```

A password-authenticated MySQL account is therefore used for database
administration/application access.

**Do not reset the MySQL root password.**

**Do not modify or delete `business_english_lms`.**

## Redis

Redis is installed and running.

Observed listeners:

``` text
127.0.0.1:6379
[::1]:6379
```

Redis is therefore local-only based on the observed listeners.

Do not flush, restart, or reconfigure the existing Redis service without
confirming its use by the existing application.

------------------------------------------------------------------------

# 8. PostgreSQL

PostgreSQL is **not currently installed as a systemd service**.

A check of:

``` text
systemctl status postgresql --no-pager
```

returned:

``` text
Unit postgresql.service could not be found.
```

### Planned use

The new application will use **PostgreSQL**, not the existing MySQL
database.

PostgreSQL should be installed and configured only after:

1.  The new application's requirements are reviewed.
2.  A backup/snapshot strategy is confirmed.
3.  Resource impact is considered.
4.  A dedicated database and database user are designed.

Recommended isolation:

``` text
PostgreSQL
├── new_application_database
└── new_application_user
```

Do not use:

``` text
business_english_lms
```

for the new application.

------------------------------------------------------------------------

# 9. Nginx

Nginx is installed and running.

## Enabled sites

`/etc/nginx/sites-enabled/` contains:

``` text
careerbuddy4u -> /etc/nginx/sites-available/careerbuddy4u
default       -> /etc/nginx/sites-available/default
grafana       -> /etc/nginx/sites-available/grafana
```

## Available sites

`/etc/nginx/sites-available/` contains:

``` text
careerbuddy
careerbuddy4u
default
grafana
```

Important observation:

``` text
careerbuddy
```

is present in `sites-available` but was **not observed as an enabled
symlink** in `sites-enabled`.

Do not enable or modify it without investigation.

## Existing CareerBuddy Nginx routing

The existing production configuration contains:

``` text
careerbuddy4u.com
www.careerbuddy4u.com
        ↓
Nginx
        ↓
http://daphne
        ↓
127.0.0.1:8000
```

HTTP:

``` text
port 80
```

redirects to HTTPS.

HTTPS:

``` text
port 443
```

uses Let's Encrypt certificates for:

``` text
careerbuddy4u.com
```

Static files:

``` text
/static/
→ /var/www/careerbuddy4u/app/staticfiles/
```

Media files:

``` text
/media/
→ /var/www/careerbuddy4u/app/media/
```

Nginx also has an internal status endpoint bound to:

``` text
127.0.0.1:8080
```

and restricted to localhost.

### New application Nginx rule

Do not modify the existing CareerBuddy server block.

The new application should receive its own Nginx server block,
preferably using a new domain/subdomain, for example:

``` text
newapp.example.com
```

Nginx should reverse proxy to a **new, unused localhost port**.

The exact port must be selected after checking the final deployment
design.

------------------------------------------------------------------------

# 10. Network / listening ports

Observed listeners include:

     Port Listener/process            Existing purpose
  ------- --------------------------- ----------------------------------
       22 SSH / sshd                  Server administration
       80 Nginx                       HTTP
      443 Nginx                       HTTPS
     8000 Daphne                      Existing CareerBuddy application
     3306 MySQL                       Existing database
     6379 Redis                       Existing cache
     8080 Nginx                       Internal status endpoint
     3000 Grafana                     Monitoring
     3100 Loki                        Logging
     9090 Prometheus                  Monitoring
     9095 Loki                        Logging/API
     9100 Prometheus node exporter    Monitoring
     9104 MySQL exporter              Monitoring
     9113 Nginx Prometheus exporter   Monitoring
     9080 Promtail                    Log collection
    65529 Monarx agent                Security/agent service
    46373 Promtail                    Local/agent-related listener

### Important

The new application must not reuse:

``` text
8000
3306
6379
3000
3100
8080
9090
9095
9100
9104
9113
9080
```

A new localhost port should be selected only after confirming
availability at deployment time.

------------------------------------------------------------------------

# 11. Firewall

Ubuntu UFW is active.

Observed configuration:

``` text
Status: active
Logging: on (low)
Default: deny (incoming)
Default: allow (outgoing)
Default: disabled (routed)
```

Allowed incoming ports:

``` text
22/tcp
80/tcp
443/tcp
```

The same was observed for IPv6.

### Deployment implication

The new application should normally **not expose its application server
port publicly**.

Preferred architecture:

``` text
Internet
   ↓
Nginx :80/:443
   ↓
New application on 127.0.0.1:<new-port>
```

Do not add a public firewall rule for the new application port unless
there is a specific architectural reason.

------------------------------------------------------------------------

# 12. Monitoring infrastructure

The server has an existing monitoring/logging stack.

Observed services include:

``` text
grafana-server
prometheus
loki
promtail
nginx-prometheus-exporter
prometheus-mysql-exporter
prometheus-node-exporter
```

Grafana is listening on:

``` text
*:3000
```

Prometheus:

``` text
*:9090
```

Loki:

``` text
*:3100
*:9095
```

Prometheus node exporter:

``` text
*:9100
```

MySQL exporter:

``` text
*:9104
```

Nginx exporter:

``` text
*:9113
```

Promtail:

``` text
*:9080
```

Although some monitoring services listen on non-local addresses, UFW
currently allows only 22/80/443 inbound.

### New application requirement

Do not disable, remove, reconfigure, or restart the monitoring stack as
part of normal application deployment.

If monitoring integration is desired later, add it carefully without
breaking the existing monitoring system.

------------------------------------------------------------------------

# 13. Security-related services

Observed:

``` text
fail2ban.service
monarx-agent.service
```

Fail2ban is running.

Monarx security agent is running.

Do not disable or remove these services during deployment.

------------------------------------------------------------------------

# 14. `/var/www` structure

Observed:

``` text
/var/www/
├── careerbuddy4u/
│   ├── app/
│   └── html/
└── html/
```

Existing application:

``` text
/var/www/careerbuddy4u/app
```

Existing simple HTML directory:

``` text
/var/www/careerbuddy4u/html/index.html
```

Default web directory:

``` text
/var/www/html
```

### New application

Use a separate directory, for example:

``` text
/var/www/<new-application>
```

Do not place the new application inside:

``` text
/var/www/careerbuddy4u/app
```

------------------------------------------------------------------------

# 15. Linux users

Relevant accounts observed include:

``` text
root
www-data
mysql
redis
prometheus
grafana
```

The existing Django application runs as:

``` text
www-data
```

For the new application, a dedicated Linux user is recommended rather
than using `root`.

The exact user should be created only during the deployment phase.

------------------------------------------------------------------------

# 16. Docker

Docker is **not part of the planned deployment approach** for the new
application.

The new application should use a traditional Linux/Python deployment
unless later requirements explicitly justify another architecture.

------------------------------------------------------------------------

# 17. Cron

The root user's crontab was checked and returned:

``` text
no crontab for root
```

This does not rule out system-wide cron jobs or jobs belonging to other
users.

No cron changes are currently planned.

------------------------------------------------------------------------

# 18. Backups / snapshots

The Hostinger VPS dashboard showed:

``` text
Snapshots & backups: 4
```

A backup/snapshot should be verified before making significant
production changes.

Do not assume that the existence of four backups means the desired
recovery point is usable; verify backup status/recency in Hostinger
before deployment.

------------------------------------------------------------------------

# 19. Existing production architecture summary

``` text
                         INTERNET
                            |
                         Nginx
                     :80 / :443
                            |
              +-------------+-------------+
              |                           |
      careerbuddy4u.com                Grafana
              |                           |
              v                         :3000
       127.0.0.1:8000
              |
           Daphne
              |
           Django
              |
     /var/www/careerbuddy4u/app
              |
       +------+------+
       |             |
     MySQL         Redis
     :3306         :6379
       |             |
business_english_lms local-only
```

------------------------------------------------------------------------

# 20. Target architecture for the new application

The preferred target architecture is:

``` text
                         INTERNET
                            |
                         Nginx
                       :80 / :443
                            |
                     newapp.example.com
                            |
                            v
                  127.0.0.1:<NEW_PORT>
                            |
                   New application server
                  (Gunicorn/Uvicorn/etc.)
                            |
                    New application
                            |
                +-----------+-----------+
                |                       |
           PostgreSQL             Optional Redis
         NEW database             NEW/isolated
```

The exact application server (Gunicorn, Uvicorn, Daphne, etc.) must be
determined from the new application's code/framework.

------------------------------------------------------------------------

# 21. Resource considerations for the new application

Current server capacity observed:

``` text
4 vCPU
~15 GiB RAM
~185 GB free disk
0 swap
```

The existing application and monitoring stack are already running.

Before deployment, assess:

-   Expected PostgreSQL RAM usage
-   Application worker count
-   Background workers
-   Celery/queues if applicable
-   File/media storage requirements
-   Expected traffic
-   Database size
-   Logging volume
-   Monitoring overhead

Do not blindly configure a large number of application workers.

Because swap is currently absent, memory-heavy deployment configurations
should be avoided unless the memory strategy is deliberately reviewed.

------------------------------------------------------------------------

# 22. Known facts vs. things still to determine

## Confirmed

-   Hostinger KVM 4
-   Ubuntu 24.04.4 LTS
-   4 vCPU
-   \~15 GiB RAM
-   \~185 GB free disk at inspection
-   No swap
-   Nginx
-   Supervisor 4.2.5
-   Existing Django application
-   Existing Daphne service
-   Existing MySQL
-   Existing Redis
-   Existing monitoring stack
-   Existing CareerBuddy domain
-   Existing Nginx configuration
-   Existing Supervisor configuration
-   Existing Git repository
-   UFW active with 22/80/443 allowed
-   PostgreSQL service not installed
-   New application should use PostgreSQL
-   Docker is not desired for the new application

## Determine later during new application deployment

-   New application's exact framework/runtime
-   Required Python version
-   Required system packages
-   Application server choice
-   New application port
-   New domain/subdomain
-   PostgreSQL version
-   PostgreSQL database name
-   PostgreSQL database user
-   PostgreSQL authentication method
-   New application's process manager configuration
-   New Nginx server block
-   SSL certificate setup for the new domain
-   Background worker requirements
-   Whether the new application needs Redis
-   Backup strategy for the new database
-   Monitoring integration
-   Production environment variables

------------------------------------------------------------------------

# 23. Rules for an AI/developer assisting with deployment

When using this document to plan deployment:

1.  **Do not modify the existing CareerBuddy application.**
2.  **Do not use `/var/www/careerbuddy4u/app` for the new application.**
3.  **Do not use port 8000 for the new application.**
4.  **Do not use the existing MySQL database.**
5.  **Do not use the existing Redis database without explicit
    isolation/design.**
6.  **Do not modify the existing Supervisor program.**
7.  **Do not replace the existing Nginx configuration.**
8.  **Add a separate Nginx configuration for the new application.**
9.  **Keep the new application's application server bound to localhost
    unless there is a specific reason not to.**
10. **Do not expose a new application port through UFW unless
    necessary.**
11. **Use a dedicated application directory.**
12. **Use a dedicated Python virtual environment.**
13. **Use a dedicated Linux user where practical.**
14. **Use PostgreSQL for the new application.**
15. **Create a separate PostgreSQL database and user.**
16. **Do not expose secrets in deployment documentation or chat.**
17. **Do not restart existing production services merely to deploy the
    new application.**
18. **Do not run destructive cleanup commands such as `rm`,
    `docker system prune`, database drops, etc.**
19. **Before significant production changes, verify a usable Hostinger
    backup/snapshot.**
20. **Test the new application independently before changing DNS.**
21. **If a proposed change could affect the existing application, stop
    and explain the risk before executing it.**

------------------------------------------------------------------------

# 24. Recommended deployment philosophy

The safest approach is:

``` text
AUDIT
  ↓
BACKUP / VERIFY RECOVERY
  ↓
REVIEW NEW APPLICATION
  ↓
DESIGN ISOLATED DEPLOYMENT
  ↓
CREATE NEW USER/DIRECTORY
  ↓
INSTALL ONLY REQUIRED SYSTEM SOFTWARE
  ↓
CREATE POSTGRESQL DATABASE + USER
  ↓
CREATE NEW PYTHON VENV
  ↓
DEPLOY APPLICATION
  ↓
RUN APPLICATION ON UNUSED LOCAL PORT
  ↓
TEST LOCALLY
  ↓
ADD SEPARATE NGINX CONFIG
  ↓
TEST NGINX
  ↓
CONFIGURE HTTPS
  ↓
TEST NEW DOMAIN
  ↓
ONLY THEN CHANGE DNS IF REQUIRED
```

**Never start by changing the existing production Nginx/Supervisor/MySQL
configuration.**

------------------------------------------------------------------------

## Final safety summary

The most important existing production boundary is:

``` text
/var/www/careerbuddy4u/app
        |
        +-- Django
        +-- .venv
        +-- .env
        +-- MySQL: business_english_lms
        +-- Redis
        +-- Daphne: 127.0.0.1:8000
        +-- Supervisor
        +-- Nginx
```

Treat that entire stack as **existing production infrastructure**.

The new application should be built beside it, not inside it.

------------------------------------------------------------------------

# 25. Royal HRMS — DEPLOYED (2026-09-01)

The new application described in sections 20-24 has been deployed.
Everything below is **live production state**, not a plan. Treat this
section's resources with the same "do not touch without a reason" care
given to CareerBuddy's in section 1 — this is now a second real
production app on this VPS, just isolated from the first.

## Isolation summary

-   Application directory: `/var/www/royalhrms/app` (single git
    checkout containing both `backend/` and `frontend/`)
-   Git: `git@github.com:Sriainfotech/Royal-HRMS.git`, branch
    `production` (a stripped-down branch — only `backend/`,
    `frontend/`, `.gitignore`; no docs/CI/editor config). `demo` is
    the full development branch in the same repo.
-   Linux user: `royalhrms` (uid/gid 1000), home `/home/royalhrms`,
    holds the GitHub deploy key (`~/.ssh/id_ed25519`, read-only,
    scoped to this one repo)
-   Python: 3.12.3, venv at `/var/www/royalhrms/app/backend/.venv`
-   Node: 20.20.2 (system-wide via NodeSource, shared across the box —
    no other app currently needs Node)
-   PostgreSQL: database `royalhrms_db`, user `royalhrms_user`
    (password in `backend/.env`'s `DATABASE_URL` only — not recorded
    here). Multi-tenant via `django-tenants` (schema-per-company);
    `migrate_schemas --shared` has been run. No company/tenant schema
    exists yet as of this writing.
-   Redis: same shared instance as CareerBuddy (`127.0.0.1:6379`), but
    **logical DB index 2** (`redis://127.0.0.1:6379/2`) — used for
    Django cache/throttling, Channels layer, and Celery
    broker/result-backend all together. CareerBuddy's Redis usage is
    unaffected (different DB index).
-   Backend `.env`: `/var/www/royalhrms/app/backend/.env`
    (`chmod 600`, owned by `royalhrms`) — same exclusion rule as
    section 6: not reproduced here.

## Processes (Supervisor)

Config file: `/etc/supervisor/conf.d/royalhrms.conf` (separate from
`careerbuddy.conf`, never edit that file for this app).

| Program                    | Command                                                              | Port/role                     |
|-----------------------------|-----------------------------------------------------------------------|--------------------------------|
| `royalhrms_backend`         | `.venv/bin/daphne -b 127.0.0.1 -p 8001 config.asgi:application`      | Django/DRF + Channels, ASGI    |
| `royalhrms_frontend`        | `node_modules/.bin/next start -H 127.0.0.1 -p 3001`                  | Next.js 16 / React 19          |
| `royalhrms_celery_worker`   | `.venv/bin/celery -A config worker -l info --concurrency=2`          | background tasks               |
| `royalhrms_celery_beat`     | `.venv/bin/celery -A config beat -l info`                            | periodic tasks (see below)     |

All run as user `royalhrms`. Logs: `/var/log/royalhrms/*.{out,err}.log`
(separate from CareerBuddy's `/var/log/careerbuddy_daphne.*.log`).
Django's own app-level logs (auth, etc.) are separately written to
`backend/logs/` by the app itself.

Celery has real periodic tasks registered (`CELERY_BEAT_SCHEDULE` in
`settings.py`): missing-clockout checks and stale-provisioning sweep
every 5 min, daily absence-alert and birthday-wish jobs. Company
creation via the platform-admin UI runs as an async Celery task
(`apps.tenants.tasks.finish_provisioning_task`) — **the worker must be
running for company provisioning to complete**, it will otherwise sit
at `provisioning_status='pending'` indefinitely.

Reserved ports 8001/3001 should be added to the "must not reuse" list
in section 10 for any future third application on this box.

## Nginx

Two new files, both `careerbuddy4u`'s config untouched:

-   `/etc/nginx/sites-available/royalhrms-api` →
    `server_name api.royalhrms.com`, proxies to `127.0.0.1:8001`,
    serves `/static/` (Django admin CSS/JS only — media uploads go to
    Cloudinary, not local disk) from
    `/var/www/royalhrms/app/backend/staticfiles/`
-   `/etc/nginx/sites-available/royalhrms-frontend` →
    `server_name royalhrms.com www.royalhrms.com`, proxies to
    `127.0.0.1:3001`, serves `/_next/static/` directly from the build
    output

Both are symlinked into `sites-enabled` and were modified in place by
`certbot --nginx` to add the HTTPS server blocks and HTTP→HTTPS
redirect.

**Important app-specific setting:** Django's `SECURE_PROXY_SSL_HEADER`
is set to trust `X-Forwarded-Proto`, and `SECURE_SSL_REDIRECT=True` is
on for non-DEBUG. If either of these two new Nginx configs is ever
rewritten from scratch, `proxy_set_header X-Forwarded-Proto $scheme;`
**must** be preserved on both, or the backend will infinite-redirect
every HTTPS request.

**Important app-specific setting #2 — proxy buffer sizes.** Both
`location /` blocks (in `royalhrms-api` and `royalhrms-frontend`) carry:
```
proxy_buffer_size 16k;
proxy_buffers 4 16k;
proxy_busy_buffers_size 16k;
```
Without these, Nginx's default header buffer is too small for a
**successful** login response — Django/simplejwt sets multiple
`Set-Cookie` headers (access + refresh JWTs) that exceed the default
(~4-8k), and Nginx returns `502 Bad Gateway` with
`upstream sent too big header while reading response header from
upstream` in `/var/log/nginx/error.log`, even though the backend
itself responded fine. This bit both hops: first `royalhrms-api`
reading Daphne's response, then — because the frontend's own
`next.config.ts` rewrite calls `api.royalhrms.com` server-side and
relays the same cookies back through its own response —
`royalhrms-frontend` reading the Next.js response too. **Both** files
need the fix, not just one. If either config is ever rewritten from
scratch, re-add these three lines to its `location /` block, or logins
will silently 502 while every other page load works fine (the failure
only shows up on a request that actually sets auth cookies, so it's
easy to miss in a quick smoke test).

## HTTPS / DNS

-   Domains: `royalhrms.com`, `www.royalhrms.com` (frontend),
    `api.royalhrms.com` (backend) — all A records → `2.25.73.246`
-   Certificate: Let's Encrypt via `certbot --nginx`, covers all three
    names in one cert, registered to `sriainfotech@gmail.com`,
    auto-renewal already scheduled by certbot (separate from whatever
    renews CareerBuddy's cert)

## Known gaps (deliberately deferred, not forgotten)

-   **Cloudinary is unconfigured** — `CLOUDINARY_CLOUD_NAME` /
    `CLOUDINARY_API_KEY` / `CLOUDINARY_API_SECRET` are blank in
    `.env`. The app boots fine (django-environ only errors on a
    *missing* key, not an empty one), but any file upload (profile
    photos, documents, face-recognition images) will fail until real
    credentials are added and `royalhrms_backend` is restarted.
-   `SARVAM_API_KEY` is blank — voice-command features stay disabled
    (fails soft by design, does not block anything else).
-   **Per-tenant email is a genuinely separate setting per company** —
    each company has its own `Settings → SMTP` (backed by
    `apps.accounts.models.SMTPSettings`, one row *inside that company's
    own schema*), used for that company's own OTP/notification emails.
    A brand-new company has none configured yet, so its users will hit
    `RuntimeError: No active SMTP configuration found` on any
    OTP-driven flow (login OTP, forgot-password) until someone
    configures it from inside that company's own dashboard. This is
    expected per-company onboarding, not a deployment bug — don't
    confuse it with the *platform-level* `PlatformSMTPSettings` below.

## Resolved during initial shakedown (2026-09-03) — kept for reference

-   ~~"Production email is not actually wired" (EMAIL_HOST/PORT/USER/
    PASSWORD unused)~~ — **this was a wrong finding, corrected after
    investigation.** Every real email path in this codebase
    (`apps.tenants.utils._get_platform_smtp_connection` for
    platform-level mail, `apps.accounts.utils._get_smtp_connection` for
    per-tenant mail) builds its own explicit SMTP connection from a
    database-stored settings row — neither ever touches Django's global
    `EMAIL_HOST`/`send_mail()`. No settings.py fix was needed or applied.
-   **Company-provisioning welcome email can silently not send** — it's
    deliberately best-effort (a bad platform SMTP config must never
    block company creation), so a misconfigured/unconfigured
    `PlatformSMTPSettings` fails silently with only a log line, not a
    visible error anywhere in the UI. Added `POST
    /api/platform-admin/smtp-settings/test/` + a "Send test email"
    button on the Email Settings page specifically so this can be
    verified without waiting on a real company to be created — pushed
    to `production`/`demo`, see `apps/tenants/views.py`
    `PlatformSMTPTestEmailView`.
-   **Reveal-password modal disappeared instantly** — `CompaniesTable`'s
    own refetch after a successful reveal flipped the parent page back
    into its "loading" branch, which unmounted the whole table
    (destroying the modal holding the one-time password) before an
    admin could read/copy it. Fixed in `companies/page.tsx` — the
    full-page spinner now only shows on the very first load
    (`loading && !companyList`), not on every background refetch.
-   **Login 502'd through Nginx (but only on success)** — see the
    "proxy buffer sizes" note under Nginx above. Cost real time to
    diagnose because every synthetic test (curl with an empty/invalid
    body) got back a small, cookie-free error response and looked
    fine — the bug only manifests on a response that actually sets the
    JWT auth cookies. Worth remembering for the *next* app deployed
    this way: **always smoke-test with a real successful login**, not
    just "does the server respond."
-   A `PlatformAdmin` account and a first company (`DEMO2026`) now
    exist — platform-admin login and one company's login are both
    confirmed working end-to-end as of this entry.

------------------------------------------------------------------------

# 26. Application change log (production support, 2026-09-30 → 2026-10-03)

This section covers **application-level** feature/bug-fix work on top of
the already-deployed stack described above — not infrastructure. It's the
recent slice of an ongoing, longer production-support engagement; only the
work actually carried out in this stretch is logged here, in the order it
happened. Every change listed was validated locally first (isolated Docker
Postgres test DB, project-local venv, real `manage.py test` runs — never
against the production database) before being committed. As of this
entry, everything below is **committed to `production` on GitHub**
(`Sriainfotech/Royal-HRMS`) but — see the Git/deploy-key note at the end of
this section — **not yet pulled onto this server**, pending a deploy-key
fix.

## Asset Management

-   Fixed a real production 404 in "Assign Asset": the frontend was
    passing an employee's human-readable code into a backend route typed
    `<uuid:employee_id>`. One-line frontend fix.
-   Added Asset Category / Asset Type master data (mirrors
    Department/Designation: cascading dropdowns, "Other" category/type
    with free-text capture, quick-add modals). New models
    `AssetCategory`/`AssetType`, migrations `0003`/`0004` (the latter
    seeds default categories/types per tenant schema — confirmed safe via
    this VPS's own Postgres: `apps.assets` is a `TENANT_APP`, so this runs
    once per company schema, not once globally).
-   Added a Send-to-Maintenance / Complete-Maintenance lifecycle:
    `AssetMaintenanceRecord` model + migration `0005`, new views/
    serializers, `active_maintenance` field on the asset serializer,
    frontend action buttons. Kept as a separate history table from
    `AssetAssignment` (an asset can cycle through assign/return and
    repair/complete independently) — verified with an end-to-end test
    that assignment history is never touched by a maintenance cycle.
-   **Production incident during this work:** the three migrations above
    were pulled to this server (code) before `migrate_schemas` had been
    run, so `AssetCategory`/`AssetType` tables didn't exist yet — any
    request touching Asset Category hit `relation "assets_category" does
    not exist`. Fixed by running `.venv/bin/python manage.py
    migrate_schemas` on the server (applies to every tenant schema) —
    confirmed via `showmigrations assets` before and after. No data was
    lost; this was a missing-migration-step issue, not a bad migration.

## Employee Details — field-level editability and protection

Employee ID and Employee Name are now **permanently immutable** through
`EmployeeDetailView.put()` (`backend/apps/accounts/views.py`), regardless
of onboarding status — previously only a front-end convention with no
backend enforcement, and Employee Name was only locked *after* onboarding
completed, not always. A direct API call can no longer change either
field. Also closed the one remaining gap: Django Admin's `UserAdmin` now
has `employee_id`/`full_name` in `readonly_fields` too.

Made genuinely editable (previously either locked or never wired up at
all), for any role already holding `employees.edit` (System Admin, HR
Admin, Branch Admin — same existing branch-scope rules apply, nothing new
introduced):

-   **Date of Birth** — now validates past-date + age 18–80 by calling the
    same validator the onboarding wizard already used
    (`EmployeeProfileSerializer.validate_date_of_birth`), instead of only
    checking date format as before.
-   **Mobile Number** — no longer locked once onboarding completes; now
    validated with the same phone regex used elsewhere
    (`_PHONE_RE_PROFILE`) instead of no format validation at all.
-   **Email** — new capability. Validates format + uniqueness, and reuses
    an existing-but-orphaned helper, `send_email_change_notifications()`
    (`apps/accounts/utils.py`) — sends a confirmation to the new address
    and a security alert to the old one. (Found in passing: a dedicated
    `EmployeeChangeLoginEmailView` is referenced in a docstring elsewhere
    in the codebase but doesn't actually exist — likely removed at some
    point; this fix did not recreate it, just reused the still-working
    notification helper directly in the existing PUT endpoint instead.)
-   **Date of Joining** — no longer locked once onboarding completes,
    same pattern as Mobile Number above.

Frontend: the Employee Details edit form (`frontend/app/dashboard/
employees/_data.ts`, `[id]/page.tsx`) was updated field-by-field to match
— Login Email and Phone switched from `readonly` to real inputs, Date of
Joining likewise, both added to the save payload (previously silently
omitted even though the UI showed them).

## Employee ID format change

Replaced the previous pure-sequential format (`EMP00001`, `EMP00002`, …)
with `PREFIX + date-of-joining(DDMM) + name-initials` (e.g. a company with
prefix `RSS`, employee "Teerdaveni Gedela" joining 3 Aug → `RSS0308TG`) —
`backend/apps/accounts/models.py`, `EmployeeCodeSettings.generate_employee_id()`.

-   **Existing employee IDs are completely untouched** — this only
    affects IDs generated for employees created *after* this change.
-   Collision handling: two people with the same join-date+initials get a
    numeric suffix (`RSS0308RK`, `RSS0308RK2`, …), resolved inside the
    same database lock the old sequence counter used, so two concurrent
    signups can't collide.
-   Single-word names fall back to repeating the one initial twice
    (`"Madonna"` → `MM`) rather than inventing a placeholder character.
-   All three places that generate an employee ID (direct creation,
    onboarding-candidate approval, bulk import) already shared one
    function, so this needed no per-call-site changes.
-   The Employee ID Settings page (`frontend/app/dashboard/settings/
    employee-code/page.tsx`) had its now-meaningless "Digit padding" /
    "Next sequence number" inputs removed from the visible form (the
    backend fields themselves were left alone — still part of the saved
    settings object, just not shown as editable, so the API contract
    didn't change) and the preview rewritten to show the new format with
    example data.
-   Added a **read-only preview tool** (new management command,
    `dry_run_employee_id_conversion`) that computes what every *existing*
    employee's ID *would* look like under the new format, with full
    collision detection — makes zero database writes. This exists purely
    so the old→new mapping can be reviewed before anyone decides whether
    to actually convert existing employees' IDs (that conversion itself
    was explicitly **not** implemented — only investigated and judged
    higher-risk than it's worth, mainly because of dead
    bookmarks/shared links built on the old IDs).

## Leave Type name now editable

Settings → Leave Policy → editing an existing leave type now shows and
lets you change its display name (previously read-only in the Edit modal,
even though the name was editable at creation time) —
`LeavePolicyUpdateSerializer` (`backend/apps/hrms/serializers.py`) gained
a validated `leave_type_label` field, reusing the exact same
character-rule/duplicate-name check the Create flow already used (factored
into one shared `_validate_leave_type_label()` function so the two flows
can't drift apart). The leave type's internal key/slug never changes —
only the display label.

## "Menstrual Leave not showing in Employee Profile" — real root cause

Not a bug in saving, displaying, or caching the policy — all of those
work correctly. The actual gap: an employee's visible leave balances are
driven entirely by `LeaveBalance` rows, which were previously only ever
created (a) when an employee is created, or (b) by the annual Celery
reset (`apps/hrms/tasks.py: reset_annual_leave_balances`). **Adding a new
leave type (e.g. a custom "Menstrual Leave" policy) mid-year never
granted existing employees a balance for it** — nothing re-evaluated
already-existing employees against a brand-new policy; they'd have had to
wait for the next annual reset. (This exact category of gap has bitten
this codebase once before — see migration
`0019_backfill_missing_leave_balances.py`'s own docstring, which patched
a related but different trigger.)

Fixed by adding `_allocate_new_policy_for_existing_employees()`
(`backend/apps/hrms/views/leave.py`), called once, synchronously, right
after a new `LeavePolicy` is created — reuses the existing eligibility
logic (branch/department/designation/minimum-service-period via
`_eligible_for_policy()`, gender via the same single-line check the
employee-creation allocator already used) rather than a second
implementation. Idempotent (`get_or_create`, safe to re-run), and
deliberately not wrapped in one giant transaction so a partial failure
can be retried without re-processing already-done employees. Kept
synchronous (no new Celery task) — creating a leave policy is a rare,
admin-initiated action, not a hot path, and the realistic employee counts
here don't warrant the added complexity.

**Found but not fixed (pre-existing, separate issue):** a custom leave
type's display name can be up to 100 characters, but the column that
actually stores a leave type key on `LeaveBalance`/`LeaveRequest` is
capped at 20 — a long enough custom name (e.g. "Engineering Only Leave")
would crash *any* balance-crediting path with a database error, not just
the new backfill function. Worth its own fix later; out of scope for the
Menstrual Leave issue itself.

## "Managers do not have a reporting manager" blocking unrelated edits

Regression affecting every Manager-role employee: saving *any* field
change on their Employee Details page (even just Date of Birth) failed
with this error. Root cause: `EmployeeDetailView.put()` rejected the
request just because the `reporting_manager_id` key was *present* in the
payload (which it always is — the frontend sends the full form every
save, the same way every other field on that page works), regardless of
whether its value had actually changed. Fixed by moving the role check to
only fire when an actual (non-empty) value is being assigned — mirrors
the equivalent, already-correct check in the employee-creation endpoint.
Managers still cannot be assigned a reporting manager; only the false
rejection on unrelated edits is gone.

## Punch-in taking 2–3 minutes / multiple clicks not helping

Investigated the full Clock In/Out chain (GPS acquisition → geofence
pre-check API call → face-capture modal → punch API call). Confirmed the
backend has no slow external calls anywhere in this path (geofencing is
local Haversine math, face matching is a local embedding-distance
comparison — no third-party API). The concrete, fixed bug:
`ClockInButton.tsx`'s busy/disabled state didn't include the `isLocating`
flag from `useClockWidget`, so the button stayed clickable while GPS +
the geofence pre-check were still running — a repeated click started a
second, fully independent punch flow stacked on top of the first, which
explains "even trying multiple times" making it worse, not better.
One-line fix: `isBusy` now includes `isLocating`. (A secondary,
unconfirmed suspect also noted for later: a synchronous Redis/WebSocket
push sits in the response path after the punch is saved — not touched,
since it needs real production timing data to confirm before acting on
it.)

## Branch Admin "Clock In/Out not showing" — investigated, no code change

Traced the dashboard-resolution logic (`frontend/app/dashboard/page.tsx`)
and confirmed Branch Admin is seeded with `employees.view` and therefore
*should* land on the same `HRDashboard` (and its already-present
`ClockInButton`, inside `HrConsole`) that HR Admin uses — there is no
code path that excludes Branch Admin specifically, and the backend punch
API has no role restriction at all (`IsAuthenticated` only). Likely
explanation for the specific report: the frontend session cookie
(`role`/`permissions`/`can_manage_team`) is set once at login and never
refreshed mid-session — confirmed by tracing every call site of
`saveAuth()` — so an account whose permissions changed or were only
recently granted could be showing a stale dashboard bucket until they log
out and back in. No code was changed for this one; recommended next step
was simply "log out and back in," with a DB-side permission check as the
fallback if that doesn't resolve it.

## Employment Type — investigated only, not implemented

Confirmed "Employee Type" already exists as a UI dropdown in two
employee-creation flows (`AddEmployeeModal.tsx`, `employees/new/
page.tsx`, both offering Permanent/Contract/Intern/Probation) but is
**silently discarded** in both — one flow sends it and the backend never
reads it, the other never sends it at all despite showing it on a review
screen. No `employment_type` field exists anywhere on `User`/
`EmployeeProfile` today. A real field + migration would be needed to
implement this properly; deliberately not done yet, pending a decision on
scope (this was purely an inspection pass).

## Git / deploy-key issue found during this session (unresolved as of this entry)

While trying to deploy the above to this server, `git pull origin
production` started failing with `ERROR: Repository not found`. Traced to:
this server's SSH deploy key (`~/.ssh/id_ed25519`,
`royalhrms-deploy@srv1795199`) authenticates successfully against GitHub,
but is scoped to a *different* repository
(`Sria-Infotech-Pvt-Ltd/Royal-HRMS`) than the one actually in use
(`Sriainfotech/Royal-HRMS` — confirmed as the real one since local
development has used that name throughout). The remote URL on this server
has been corrected back to `git@github.com:Sriainfotech/Royal-HRMS.git`,
but **the deploy key itself still needs to be added to that repo's
Deploy Keys list** (`github.com/Sriainfotech/Royal-HRMS/settings/keys`,
read-only, no write access needed) before `git pull` will work again.
Public key, for whoever does this:
```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICtAGEq4cTLoKEycfWO6O5rsTuCysVO3IQosEEJAR+W3 royalhrms-deploy@srv1795199
```
**As of this entry, the application code above is committed to GitHub but
has not yet been pulled onto this server** — update this note once the
deploy key is added and the pull/build/restart has actually happened.

------------------------------------------------------------------------

# 27. Application change log (production support, 2026-10-07 → 2026-10-08)

Continuation of section 26's ongoing production-support engagement. Every
change below was implemented and test-validated locally first (the same
isolated local Postgres test setup as before — a Docker container on
`localhost:15432`, never the production/Neon-style database) before being
committed. **Deployment status is called out explicitly per item below —
several of these commits are confirmed pushed to GitHub but this document
does not have confirmation that `migrate_schemas` + service restart were
actually run on this server for every one of them.** Treat any item marked
"restart/migration not confirmed" as needing a fresh `showmigrations`
check on the server before assuming it's live.

## Leave request detail — owner-with-approve-permission wrongly blocked

A manager/COO who also holds `leave.approve` got "Permission denied"
re-opening their **own** submitted leave request once it moved past their
own approval to L2/HR. Root cause: `LeaveRequestDetailView._get_request()`
(`backend/apps/hrms/views/leave.py`) only exempted the request owner from
its *first* rejection branch (no-`leave.approve` case); an owner who also
holds `leave.approve` fell into the second branch, which runs
`_can_hr_access_request()` — a check with no reason to recognize someone as
their own l1/l2 approver, since the request is theirs, not one they're
reviewing for someone else. Fixed by making the owner check short-circuit
unconditionally, before either branch. Regression test added. Committed
`0b1af51`. No migration.

## Employee-wise shift timing (SGT/ICT, UK, global default)

New requirement: two additional named shifts — **SGT/ICT 07:30–16:30** and
**UK 12:00–21:00** — assignable per employee, while every employee with no
assignment keeps the existing global **09:00–18:00** fallback byte-for-byte
unchanged.

-   Reused the existing `WorkingHoursPolicy` model (already built, never
    wired in) as the shift catalog instead of creating a duplicate.
-   New `EmployeeShiftAssignment` model + migration `0044`, mirroring the
    established `EmployeeWeeklyOffAssignment` architecture exactly
    (date-ranged, history-preserving, partial-unique "one open assignment
    per employee" DB constraint).
-   New idempotent seed migration `0045` (creates the two named policy rows
    `WH-SGT-ICT`/`WH-UK` — skips if an admin already created a same-named
    row; never touches the existing global settings).
-   New `ShiftCacheService` resolver (`backend/core/cache_service.py`) —
    per-employee effective shift, falling back to the global singleton,
    mirroring `WeeklyOffCacheService`'s own priority-chain pattern.
-   Late-arrival/early-exit checks in `services_attendance.py` now resolve
    the employee's actual shift instead of always reading the global
    config.
-   **Highest-risk area, found and fixed via an independent adversarial
    review before shipping:** the missing-clockout Celery job
    (`services_unpunch.py`) originally computed one global deadline for
    the whole tenant — a UK-shift employee would've been falsely flagged
    "incomplete" around 18:00 while still legitimately working, and an
    SGT/ICT employee's real no-show wouldn't be caught until 18:10 instead
    of ~16:40. Rewritten to resolve each employee's own deadline in one
    bulk query (no N+1). A second, narrower bug (an earlier-review fix)
    was then also fixed: the job's early-exit optimization filtered
    `WorkingHoursPolicy.objects.filter(is_active=True)`, so deactivating a
    policy that was still actively assigned to someone could delay their
    detection — fixed by not filtering that specific floor-calculation
    query by `is_active` (the filter was only ever a cheap optimization
    gate, never the real per-employee decision, so widening it is strictly
    safer).
-   New HR UI: Attendance & Time → **Shift Assignment** tab (employee
    assignment list/bulk-assign/history) with an embedded **Shifts**
    management card (the orphaned `WorkingHoursPolicy` CRUD, wired into a
    UI for the first time) — `frontend/app/dashboard/attendance/
    _components/ShiftAssignmentTab.tsx` / `ShiftMasterCard.tsx`.
-   33 new backend tests (`tests_shift_assignment.py`).

## Daily Clock In/Out limit — exactly 1 IN + 1 OUT per day

New, explicitly confirmed business requirement, **not** a bug fix of the
prior design: the system previously allowed unlimited alternating
Clock-In/Clock-Out cycles per day by design (append-only punch log, no
cap) — this was intentionally replaced with a hard cap of one Clock In and
one Clock Out per employee per attendance day.

-   `PunchService._validate_daily_punch_limit()`
    (`services_attendance.py`) — rejects a 2nd Clock In or Clock Out with a
    specific message for each case ("already clocked in" vs "already
    completed your attendance for today").
-   Race-condition-safe by construction, not just by convention: the
    authoritative check runs inside a `transaction.atomic()` block holding
    `select_for_update()` on the employee's `AttendanceRecord` row for that
    date — safe even for the very first punch of the day because that
    model already has a real `unique_together=('employee','date')`
    constraint (Django's documented `get_or_create()`-under-a-unique-
    constraint retry behavior handles the race). Verified with actual
    concurrent `threading.Thread`s against a real Postgres connection (not
    just reasoned about) — 5 simultaneous Clock-In attempts → exactly 1
    success, 4 clean rejections, 1 punch row.
-   New `day_completed` field on the `/attendance/today/` response; both
    real Clock In/Out UI entry points (`ClockInButton.tsx`,
    `my-attendance/_components/ClockWidget.tsx`) now show "Attendance
    Completed" and disable themselves once both punches exist for the day,
    instead of reverting to a clickable "Clock In".
-   17 new backend tests (`tests_daily_punch_limit.py`).

Shift timing + daily punch limit were committed together: **`326aa01`**.
**Contains migrations `0044`/`0045` — pushed to GitHub and pulled onto this
server (confirmed via a pasted `git pull` transcript), but `migrate_schemas`
+ service restart on this server were not confirmed back in this session.
Run `showmigrations attendance` here before assuming `0044`/`0045` are
live.**

## UK Shift — geofence bypass with GPS still mandatory

Confirmed requirement: UK Shift employees (and only UK Shift employees,
identified by the **immutable** `WorkingHoursPolicy.policy_code='WH-UK'`,
never the editable display name) can clock in/out from anywhere — branch
geofence distance is not enforced for them — but GPS capture/storage stays
mandatory exactly as for everyone else, and HR/Admin can see the actual
captured coordinates.

-   New `_validate_uk_shift_bypass()` in `services_geofencing.py`, called
    from the existing `_validate_office()` path (UK employees stay on the
    normal "office" attendance mode on the frontend — critical, because
    GPS capture itself is only wired up for that mode; routing UK through
    a different mode like `field` would have silently disabled GPS capture
    entirely).
-   `ShiftCacheService._Shift` extended with a `policy_code` field
    (additive, trailing-default, doesn't break any existing caller) so the
    geofence layer can identify UK Shift without duplicating shift
    resolution.
-   HR attendance detail API/UI gained `clock_in/out_latitude/longitude` +
    a plain `maps.google.com/?q=` link (no maps SDK, no API key, no new
    dependency) — this was the first time raw coordinates were exposed to
    HR at all (previously only an inside/outside-geofence boolean + a
    distance figure).
-   13 new backend tests (`tests_uk_shift_geofence.py`).

Committed as **`94c489d`** ("uk shift geotagging"). No migration required
(reused existing `AttendancePunch` columns). **Server restart not
confirmed back in this session.**

## Human-readable punch location (reverse geocoding)

Requirement: show HR an actual place name ("Hyderabad, Telangana, India"),
not just raw coordinates — while never blocking Clock In/Out on a
third-party network call.

-   Confirmed via inspection (and the codebase's own prior documented
    admission, in `apps/hrms/models.py`'s `WorkFromHomeRequest` docstring)
    that this app had **no** geocoding integration of any kind before this.
-   New `AttendancePunch.location_label` field + migration `0047`
    (additive only).
-   New `services_geocoding.py` — OpenStreetMap Nominatim (free, no API
    key, no new pip dependency — reuses `requests`, already a project
    dependency). Pure function, catches every failure mode internally,
    never raises.
-   New `reverse_geocode_punch_task` Celery task, dispatched via
    `transaction.on_commit()` **only after** the punch is already
    committed — a geocoding failure/timeout/rate-limit can never turn a
    successful punch into a failed request (verified with a test that
    forces the mocked geocoder to raise mid-task and confirms the task's
    own outer exception handler still swallows it).
-   HR detail drawer shows the resolved label above the existing
    coordinates/map link, with a graceful "Location name unavailable"
    fallback — coordinates are never removed or replaced.
-   20 new backend tests (`tests_punch_location_geocoding.py`).

Committed by the team as **`a87bd1e`** ("human readable attendance
location"). **Contains migration `0047` — pushed, but `migrate_schemas` +
restart not confirmed back in this session.**

## UK office-vs-outside location label refinement

Follow-up clarification after the above shipped: when a UK Shift
employee's GPS places them genuinely inside their own branch's geofence,
show **"Office – <Branch Name>"** instead of unnecessarily reverse-
geocoding coordinates that are already known to be the office; when
they're actually elsewhere, show the real reverse-geocoded place name
exactly as before. The branch name must never be shown when the employee
is actually elsewhere.

-   `_validate_uk_shift_bypass()` now genuinely computes inside/outside
    status for UK Shift via a newly-extracted shared helper,
    `_match_branch_within_radius()` — the **exact same** Haversine-
    distance-vs-radius algorithm `_validate_office()` already uses for
    real enforcement elsewhere, so the two can never drift apart. The
    result is display-only: `is_allowed` stays unconditionally `True` for
    UK Shift regardless of the outcome.
-   `reverse_geocode_punch_task` now skips the Nominatim call entirely
    (zero HTTP calls) and sets the office label directly when (and only
    when) `is_inside_geofence is True` **and** the employee's shift for
    that punch's own date is `WH-UK`. Every other case — UK-outside,
    UK-with-no-branch-match, and **all** SGT/ICT/default-shift punches
    regardless of their own inside/outside status — falls through to the
    pre-existing unconditional reverse-geocode call, unchanged.
-   Found and fixed one now-superseded test (from the UK Shift geofence
    work above) that had encoded the old "always report not-evaluated"
    assumption — updated with an inline note explaining why, not silently
    changed.
-   13 new tests (`tests_uk_office_location_label.py`); combined regression
    run across all five shift/punch/geofence/location test files together:
    96/96 passing.

Committed as **`30ffd55`** (reused an earlier commit message, "human
readable attendance location" — the actual diff is the office-label
refinement described here, confirmed via `git show`). No migration
required. **Server restart not confirmed back in this session.**

## Unrelated work observed on `production` during this window

Two commits appeared on this branch from elsewhere during this engagement,
not part of the work above — noted here only because they're now part of
this server's deployment history:

-   `65ed18c` — "Speed up face clock-in: preload models, cache weights,
    faster capture"
-   `843f4d8` — "Reduce face clock-in retries: telemetry, live framing
    hints, robust liveness, fill light" (adds `FaceCaptureTelemetry`
    model/migration `0046`, a read-only `face_clockin_report` management
    command, and a `NEXT_PUBLIC_FACE_FLOW_V2=0` frontend kill switch —
    inspected on request and confirmed it does not touch the face-match
    threshold, the low-confidence margin, or the blink-AND-head-turn
    liveness requirement)
-   `1249dbe` — "Speed up face clock-in: preload+warm models at dashboard,
    camera first, screen/camera brightness ramp" — **note:** this touches
    `ClockInButton.tsx` and `my-attendance/_components/ClockWidget.tsx`,
    the same two files the Daily Clock In/Out Limit work above also
    modified (for the `day_completed`/"Attendance Completed" disabled
    state) — worth a manual smoke-test of that disabled state once this is
    live, since it hasn't been specifically re-verified after this other
    commit landed on top.

## Known pre-existing flaky test (not introduced by, or fixed during, this window)

`apps.attendance.tests_face_verification.FaceRegistrationMyStatusTests
.test_returns_latest_request_when_several_exist` is genuinely
nondeterministic — it creates two records back-to-back with no delay and
resolves "latest" via `order_by('-created_at')` with no tiebreaker.
Confirmed flaky by running it in isolation three times with zero code
changes (fail/pass/pass) and by diffing full-suite failure lists against
the unmodified base commit (identical failure set either way). Left
untouched per this engagement's "don't modify unrelated failing tests"
rule — flagging it here so it isn't mistaken for a regression from any of
the work above.

## Outstanding action item for whoever deploys this batch

Run on the server, in this order, before assuming any of the above is
live:
```
cd /var/www/royalhrms/app/backend
git log --oneline -8                          # confirm HEAD matches 30ffd55
.venv/bin/python manage.py showmigrations attendance   # confirm 0044/0045/0047 applied
.venv/bin/python manage.py migrate_schemas             # if any are unapplied
sudo supervisorctl restart royalhrms_backend royalhrms_celery_worker royalhrms_celery_beat
sudo supervisorctl status royalhrms_backend royalhrms_celery_worker royalhrms_celery_beat
```
The Celery worker specifically must be running for the reverse-geocoding
task (human-readable location) to ever populate `location_label` — a
restarted backend alone is not sufficient for that one feature.

---

# 28. Application change log (production support, 2026-10-09)

Continuation of section 27. Same rules: everything implemented and tested
locally first against the isolated Docker Postgres test DB on
`localhost:15432` (never production). **None of the three items below adds
a database migration** — deploying them is pull + frontend rebuild +
backend/frontend restart only. Status per item:

| Item | Commit | Pushed | Deployed on server |
|---|---|---|---|
| Reporting Manager / Approver / Branch HR persistence | `8afc63d` | Yes | Not confirmed |
| Attendance CSV export — Clock In/Out location | `8afc63d` (same commit) | Yes | Not confirmed |
| Notice Period countdown + separation branch scoping | Not yet committed at time of writing | No | No |

## Reporting Manager / Reporting Approver / Branch HR not persisting

Symptom: Employee Profile → Personal tab, Reporting Manager / Reporting
Approver sometimes showed old values after save and reopen.

-   **Root cause 1 (confirmed):** the Approval Matrix tab saves Reporting
    Manager and Branch HR through its own endpoints, then updated only the
    Personal tab's live form values, not its saved baseline. A later
    Cancel restored the stale value on screen, and a later Save of *any*
    unrelated field resent the stale ID and silently reverted the backend
    (the Personal tab PUT always sends every field).
-   **Root cause 2 (found during testing):** the Approval Matrix's
    "Edit Branch HR" never worked — it sent `PATCH /employees/<id>/hr/`,
    but PATCH on that URL is the activate/deactivate handler and always
    returned 400 "is_active field is required." Switched that one editor to
    PUT (which already handles `hr_id` with the same permission, branch and
    validation checks). No backend change.
-   Personal tab Save now re-fetches the employee from the server and
    rebuilds the form from it; a failed re-fetch shows "saved, but could not
    reload" instead of a false save failure.
-   Files: `frontend/app/dashboard/employees/[id]/page.tsx`,
    `.../_components/ApprovalMatrixTab.tsx`, tests in
    `backend/apps/accounts/tests.py` (13 new).
-   Known limitation: two people (or two browser tabs) editing the same
    profile can still overwrite each other — last save wins. Not addressed.

## Attendance CSV export — Clock In / Clock Out location

Attendance & Time → Export CSV gains two columns appended at the end:
`clock_in_location`, `clock_out_location`. All existing columns, values,
filters and permissions unchanged; an exported file still re-imports.

-   Each value comes from the punch behind that exported time: the stored
    `location_label` ("Office – <Branch>" for UK office punches, or the
    geocoded place name), else stored coordinates (`51.507400, -0.127800`),
    else blank. Never the branch name as a guess. A manually edited time
    with no matching punch exports blank.
-   No geocoding at export time — reads stored data only, two extra DB
    queries per export regardless of size. Geocoder labels are guarded
    against spreadsheet formula injection.
-   Files: `backend/apps/attendance/services_hr_ops.py`, tests in
    `backend/apps/attendance/tests_attendance_export_location.py` (16 new).
-   Punches recorded before the human-readable-location feature went live
    have no label, so they export coordinates or blank.

## Notice Period countdown (+ separation branch scoping)

Requirement: HR/Admin initiates an employee's separation; once it is
**fully approved** a notice countdown shows on the employee's dashboard.

-   Built on the existing Separation & Exit workflow and approval chain
    (unchanged). The countdown starts only when the request reaches final
    `approved` status. Pending / stage-2 pending / rejected / cancelled
    requests show no countdown.
-   **No migration:** the approval date is taken from the final approval
    stage's existing `actioned_at`; the confirmed last working day is the
    request's `proposed_last_working_day`, which cannot be edited after
    approval anywhere in the app (not registered in Django admin either).
-   Days remaining = confirmed last working day − today (India date,
    server `TIME_ZONE`). Last working day today → "0 days remaining"; the
    day after → "Notice completed". Employees are **not** deactivated
    automatically.
-   New employee endpoint `GET /api/dashboard/employee/notice-period/` (own
    data only) and an Employee-dashboard **Notice Period** card (hidden when
    there is no approved request).
-   HR and System Admin dashboard **Notice Period** tabs now list employees
    currently serving notice (previously a hard-coded empty list). HR tab is
    limited to the viewer's branch and computed fresh on every load (not
    from the shared 1-hour lifecycle cache). Wrong "Since <date of joining>"
    subtitle removed.
-   Separation detail page keeps "Proposed Last Working Day" and adds
    "Approved On", "Confirmed Last Working Day" and the countdown.
-   **Security fixes in the Separation APIs:** filing on behalf of an
    employee, viewing a request, listing by employee, and all request
    sub-pages (tasks, clearances, documents, activity) are now limited to
    the user's own branch (`settings.edit` holders stay unrestricted). A
    named approver on a request keeps access across branches. New requests
    for inactive employees are blocked.
-   Files: `backend/apps/hrms/services_notice.py` (new),
    `backend/apps/hrms/serializers.py`,
    `backend/apps/hrms/views/separation.py`,
    `backend/apps/hrms/views/separation_workflow.py`,
    `backend/apps/dashboard/views/people.py`, `.../views/__init__.py`,
    `backend/apps/dashboard/urls.py`; frontend `lib/noticePeriod.ts` (new),
    `components/dashboard/employee/EmpNoticePeriodCard.tsx` (new),
    `components/dashboard/NoticePeriodRow.tsx` (new),
    `components/dashboard/EmployeeLifecycleTabs.tsx`,
    `components/dashboard/hr/HrEmployeeLifecycleTabs.tsx`,
    `app/dashboard/_components/EmployeeDashboard.tsx`,
    `app/dashboard/separation/[id]/_components/SeparationDetailsSection.tsx`,
    `lib/api/endpoints.ts`, `types/dashboard.ts`, `types/separation.ts`.
    Tests: `backend/apps/hrms/tests_notice_period.py` (24 new) and
    `frontend/lib/noticePeriod.test.ts` (7 new).
-   Known limitations (accepted for now): HR users who hold `settings.edit`
    still see all branches in the Separation module; a manager in a
    different branch loses access unless named as an approver; UK
    employees' countdown follows the India date (can drop a day early late
    in the UK evening); HR/managers serving notice get no card (Employee
    dashboard only); approved notices cannot be extended or shortened.
-   **Browser check not yet done** at time of writing.

## Test results for this window

-   accounts: 135 run — all new and related tests pass; 6 failures
    (5 profile-photo upload, 1 forgot-password) are pre-existing —
    identical with the new changes removed.
-   attendance: 198 run — all 16 new tests pass; 17 failures (punch,
    face-verification, WFH tests) are pre-existing — identical with the
    export change removed. Worth a separate investigation.
-   hrms + dashboard + notifications: 103/103 pass.
-   Frontend: TypeScript, ESLint and Vitest (108/108) pass.
-   `manage.py check` clean; `makemigrations --check` reports no changes.

## Deploy steps for this batch

After the Notice Period commit is pushed:
```
cd /var/www/royalhrms/app
git pull origin production
cd frontend && npm ci && npm run build
cd ../backend
.venv/bin/python manage.py check
sudo supervisorctl restart royalhrms_backend royalhrms_frontend
sudo supervisorctl status royalhrms_backend royalhrms_frontend royalhrms_celery_worker royalhrms_celery_beat
```
No `migrate_schemas` needed for this batch (section 27's migrations
`0044`/`0045`/`0047` still need confirming if not already done). Do not
restart if `npm run build` fails.

---

# 29. Application change log (production support, 2026-10-10 → 2026-10-13)

Continuation of section 28. Same rules: implemented and tested locally
against the isolated Docker Postgres test DB on `localhost:15432` (never
production). Section 28's Notice Period work was committed afterwards as
`8d43666`.

| Item | Commit(s) | Migration | Pushed | Deployed on server |
|---|---|---|---|---|
| Leave Credits (employee-wise credit management) | `a178600`, `834a0a2` | hrms `0028` | Yes | Yes — `0028` applied during the incident below |
| Attendance CSV import: single employee, date range, preview | `834a0a2` | None | Yes | Not confirmed |
| Fuller punch addresses (building-level geocoding) | `17250bb`, `20b2256` | None | Yes | Not confirmed |
| GPS accuracy warnings (drawer + CSV export) | `af42806` | None | Yes | Not confirmed |
| Manager Reporting Manager / Approver hierarchy | `25c07d0`, `270d34e`, `2d646c7`, `e5eefe5` | None | Yes | Not confirmed |
| ID Card Settings + employee ID card preview/print | `8da4041` | accounts `0100` | Yes | Not confirmed — confirm `0100` applied |
| Company logo 500 fix (+ profile photo filenames) | `a63e0d1` ("id card put") | None | Not confirmed | No |

## Production incident — Leave Credits 500

Employee Profile → Leave Credits returned 500 in production. Root cause:
the code was pulled but migration hrms `0028_leave_credit_transaction` had
not been applied (table missing). Fixed by taking a `pg_dump` backup, then
running `migrate_schemas`. Lesson (same as section 26): **always run
`showmigrations` after a pull.** Before that deploy, `LeaveCreditTransaction`
FKs were changed from `PROTECT` to `CASCADE` so deleting an employee or
balance can't be blocked by credit history.

## Leave Credits (employee-wise credit management, Phase 1)

-   Employee Profile → Leave tab gains a collapsible **Leave Credits**
    section: per leave type, total / used / remaining, plus an append-only
    history of manual adjustments.
-   HR can add or deduct days with a mandatory reason, and reverse a past
    adjustment. Every change locks the `LeaveBalance` row, applies a signed
    delta to `total_days` (never overwrites, never touches `used_days`) and
    writes a `LeaveCreditTransaction` in the same DB transaction. An
    idempotency key prevents double-submits.
-   `LeaveBalance` stays the source of truth for every existing leave
    workflow — nothing else changed.
-   Endpoints: `GET /api/leave/credits/<employee_id>/`,
    `POST .../adjust/`, `POST .../transactions/<txn_id>/reverse/`.
    Requires `leave.approve`, scoped like other approvals (managers → direct
    reports, branch-restricted users → own branch).
-   Files: `backend/apps/hrms/{models.py, services_leave_credit.py,
    views/leave_credits.py, urls.py}`, migration `0028`; frontend
    `employees/[id]/_components/LeaveCreditsSection.tsx`, `LeaveTab.tsx`.
    Tests: `backend/apps/hrms/tests_leave_credits.py`.

## Attendance CSV import — single employee, date range, preview

-   The import modal can now target one employee (picker limited to
    employees the importer may manage), restrict to a date range, and run a
    **preview (dry run)** showing what would be created / updated / skipped
    before anything is written.
-   Rows for other employees or outside the range are skipped and reported,
    never written. The existing all-employees import is unchanged.
-   API: same import endpoint, optional `employee_id`, `date_from`,
    `date_to` (YYYY-MM-DD), `dry_run`.
-   Files: `backend/apps/attendance/{services_hr_ops.py, tasks.py,
    views/hr_attendance.py}`; frontend `attendance/_components/ImportModal.tsx`.
    Tests: `tests_attendance_import.py`.

## Fuller punch addresses + GPS accuracy warnings

-   Reverse geocoding (Celery task `reverse_geocode_punch_task`, Nominatim)
    now requests building-level detail (`zoom=18`) and stores the fullest
    address available: building/place, house number, road, locality
    (incl. hamlet / complex names), city, state, country, postcode —
    trimmed on whole components to the 255-char `location_label`.
    Components Nominatim doesn't return are omitted, never guessed.
-   **Investigated "address too short":** the cause is missing street
    names in OpenStreetMap for those areas (unnamed roads), not the code or
    GPS precision. Google-level detail would need a commercial geocoder —
    **decision pending** (cost + API key).
-   The attendance detail drawer shows each punch's GPS accuracy with a
    level: ≤100 m precise, ≤1,000 m approximate, otherwise very approximate
    (warning). Office punches still show "Office – <Branch>".
-   Attendance CSV export gains `clock_in_gps_accuracy_m` and
    `clock_out_gps_accuracy_m` (appended at the end; file still re-imports).
-   Files: `backend/apps/attendance/{services_geocoding.py,
    location_accuracy.py (new), services_hr.py, services_hr_ops.py}`;
    frontend `AttendanceDetailDrawer.tsx`, `types/attendance.ts`.
-   Only new punches get the fuller address; old labels are not rewritten.
    **The Celery worker must be restarted** for the geocoding change.

## Manager Reporting Manager / Reporting Approver hierarchy

Built up over four commits; the final rule (`e5eefe5`) supersedes the
"COO only" step (`270d34e`):

-   `25c07d0` — saving a Manager no longer fails when their existing
    Reporting Manager is unchanged (pre-existing assignments are kept).
-   Final rule, for employees whose role has `can_manage_team` (Managers):
    Reporting Manager **and** Reporting Approver may each be the **COO**,
    the **Admin Head** (company-level), or **HR / HR Admin / Branch Admin
    of the Manager's own branch**, or None. **System Admin is never
    allowed**, nor the Manager themself, inactive users, other-branch staff
    or peer managers. Other roles are unchanged.
-   Enforced on create, employee edit (PUT), the Approval Matrix
    Reporting Manager edit (PATCH) and the picker lists
    (`GET /api/employees/managers/?manager_approvers=1&branch=`, which also
    returns each person's role). Stored values are kept on unrelated saves;
    a role change to Manager in the same save is checked.
-   Files: `backend/apps/accounts/views.py` (`_manager_reporting_candidates`);
    frontend `lib/reportingManager.ts`, `employees/[id]/page.tsx`,
    `ReportingManagerCard.tsx`. Tests: `ManagerReportingHierarchyTests`
    in `backend/apps/accounts/tests.py`, `frontend/lib/reportingManager.test.ts`.
-   Open: the Approval Matrix stage-1 display is blank when the Reporting
    Manager isn't a Manager-role user; the Approval Matrix RM pop-up does
    not yet use the new list.

## ID Card Settings + employee ID card (accounts migration `0100`)

-   **Settings → ID Card** (`settings.view` to see, `settings.edit` to
    change): upload the approved reference PDF, an authorised
    signature/stamp image, signature caption, terms & conditions (≤6 lines,
    `{company}` placeholder), and toggles for DOB / residential address /
    phone + email. Stored in the new singleton table
    `hrms_id_card_settings`; files go to private Cloudinary storage
    (`<schema>/id_card/`, signed URLs only).
-   The reference PDF is a flattened design export (one person's details
    baked in), so it is **kept for reference only**. Cards are rendered by
    a built-in HTML/CSS front/back template reproducing it (50 × 85 mm, the
    PDF's page size). Logo and website come from Company Info — no
    duplicate logo upload.
-   **Employee Profile → ID Card** (`employees.view` + the same branch
    scope as the profile): front/back preview from real data (User,
    EmployeeProfile, Branch city/address, Company). Missing values are
    listed and left off the card, never invented. Print layouts: card size
    (one face per page) or A4 (both faces with cut guides). Print CSS hides
    the rest of the app; users must set 100% scale and enable background
    graphics. No automatic duplex.
-   API: `GET/PUT /api/settings/id-card/`,
    `GET /api/employees/<employee_id>/id-card/`.
-   Files: `backend/apps/accounts/{views_id_card.py (new), models.py,
    urls.py}`, `core/storage.py`, migration `0100`; frontend
    `settings/id-card/page.tsx`, `employees/[id]/id-card/page.tsx`,
    `components/idcard/IdCardFaces.tsx`, `lib/idCard.ts`. Tests:
    `tests_id_card.py` (11), `lib/idCard.test.ts` (8).
-   **Production browser click-through not yet done.**

## Production incident — Company Info save 500 (`a63e0d1`)

-   Symptom: `PUT /api/settings/company/` → 500 when saving with a new
    logo (Demo Corp tenant). Server log:
    `StringDataRightTruncation: value too long for type character varying(100)`
    in `CompanyRetrieveUpdateView.put` → `serializer.save()`.
-   Root cause: `Company.logo` is `varchar(100)`. The Cloudinary storage
    stores the returned `public_id` = `media/` + `<schema>/company/` +
    original filename + `_xxxxxx` suffix, which exceeded 100 characters.
-   Side effect of the old code: it deleted the old logo from Cloudinary
    **before** saving, so the failed save left the row pointing at a
    deleted file. **Re-upload the Demo Corp logo after deploying.**
-   Fix: `core/storage.py` `_short_upload_name()` — logo and profile photo
    names are now a short random hex name + the original extension, sized
    to fit 100 characters for the longest schema (`tenant_` + 50-char
    company code). The old logo file is deleted only after the DB update
    commits, best-effort (logged, never fails the request). The
    original-filename length limit on the logo upload was removed (the name
    is no longer stored). No migration.
-   Tests: `backend/apps/accounts/tests_upload_names.py` (9; 7 of them fail
    on the old code).
-   Not changed (optional follow-up): the profile photo upload still
    deletes the old photo before saving the new one.

## Unrelated work observed on `production` during this window

-   `0da1c0d` — "Face clock-in: dotted guide frame, staged model loading,
    head-turn-only liveness at clock-in" (from another developer).
    **Note:** clock-in liveness now passes on a head turn alone
    (registration still needs blink + turn) — a security trade-off for
    speed that deserves an explicit sign-off.

## Test results for this window

-   accounts: 176 run — all new tests pass; 6 failures (5 profile-photo
    upload tests needing real Cloudinary, 1 forgot-password) are
    pre-existing.
-   attendance: the 17 pre-existing failures are unchanged (punch service
    ×3, WFH geofence ×1, face verification ×13); all new import /
    geocoding / accuracy tests pass.
-   Frontend: TypeScript, ESLint and Vitest (137/137) pass.
-   `makemigrations --check` clean after `0100`.

## Deploy steps for this batch

```
su - royalhrms
cd /var/www/royalhrms/app
git pull origin production
git log --oneline -3                     # expect a63e0d1 at or near HEAD
cd backend
.venv/bin/python manage.py showmigrations hrms accounts | grep "\[ \]"   # any unapplied?
# Only if something is unapplied (e.g. 0100) — back up first, then migrate:
pg_dump -U royalhrms_user -h localhost -d royalhrms_db -F c -f /home/royalhrms/backup_$(date +%Y%m%d_%H%M%S).dump
.venv/bin/python manage.py migrate_schemas
cd ../frontend && npm ci && npm run build   # stop here if the build fails
exit
# as root:
supervisorctl restart royalhrms_backend royalhrms_frontend royalhrms_celery_worker royalhrms_celery_beat
supervisorctl status | grep royalhrms
```

After deploying: re-upload the Demo Corp logo; click through Settings →
ID Card and Employee Profile → ID Card → Print.

## Open items carried forward

-   Approval Matrix stage-1 display / RM pop-up (see Manager hierarchy).
-   Commercial geocoder decision (fuller addresses).
-   Profile photo: same safe delete order as the logo fix (optional).
-   Sign-off on head-turn-only liveness at face clock-in.
-   Server reboot pending (noted during the server health check).

---

# 30. Application change log (production support, 2026-10-14 → 2026-10-16)

Same rules as before: implemented and tested locally against the isolated
Docker Postgres test DB on `localhost:15432` (never production).

| Item | Commit(s) | Migration | Pushed | Deployed on server |
|---|---|---|---|---|
| ID card reference PDF served through the API | `beff2f1` | None | Yes | Not confirmed — run the Cloudinary read-only check |
| Monthly Leave Management (import + manual entry) | `d2f7a5c`, `574f0a6` | hrms `0029` | Yes | Not confirmed — confirm `0029` applied |
| Monthly Leave Assignments list + edit, collapsible | `f6fc23e`, `3f77c87` | None | Yes | Not confirmed |
| Monthly Leave multi-select + all sections collapsible | `7205661` | None | Yes | Yes (see §31) |
| Phase A — monthly policy settings + dashboard breakdown | `7205661` | hrms `0030` | Yes | Yes (see §31) |
| Phase B — monthly expiry, validation, approval, statement | `7205661` | hrms `0031` | Yes | Yes (see §31) |
| Custom leave types can be applied for (bug fix) | `7205661` | None | Yes | Yes (see §31) |
| Employee Profile → Leave: monthly statement; Annual / Monthly views | `658ca25`, `77579fe` | None | Yes | Yes (see §31) |

_Status column updated 2026-10-27 — these items were "uncommitted" when this
section was first written._

## ID card reference PDF (`beff2f1`)
Cloudinary refused CDN delivery of the authenticated PDF (`401`,
`x-cld-error: deny or ACL failure`). View now calls
`GET /api/settings/id-card/reference-pdf/` (settings.view), which fetches
the file server-side through Cloudinary's signed download API. If that is
also blocked, the only fix is Cloudinary Security → "Allow delivery of PDF
and ZIP files" (account-wide — owner's decision). Possible same issue for
PDF email-template attachments (`apps/accounts/utils.py:623`), unchanged.
Note: `cloudinary_url()` ignores `expires_at`, so signed CDN links never
expire.

## Monthly Leave Management (Settings → Leave Management)
-   Credits are ledger rows (`LeaveCreditTransaction`, `txn_type='monthly_credit'`,
    `month`) applied by difference through `set_monthly_credit()` →
    `apply_adjustment()`: edits apply only the change, 0 removes a month's
    credit, re-imports change nothing, history is append-only, audit logged,
    dashboard cache cleared. Access: `leave.approve` + `_can_manage_leave_credits`
    (no self; managers → direct reports; branch roles → own branch).
-   Import (CSV/XLSX preview + confirm), manual entry, assignments list with
    summary + edit, multi-select bulk entry (`POST /api/leave/monthly-credits/bulk/`,
    each employee revalidated and saved separately), all three sections
    collapsible (collapsed by default).

## Phase A — monthly policy settings + employee dashboard (`hrms 0030`)
-   `LeavePolicy.credit_schedule` (`annual` default | `monthly`) and
    `monthly_carry_forward` (default on), set in Leave Policy → Monthly Credit
    Settings. Yearly carry-forward fields unchanged.
-   Employee dashboard leave-balance response (same endpoint/cache) gains a
    per-type label, the settings, and a recorded month-by-month breakdown.

## Phase B — monthly expiry, validation, approval (`hrms 0031`)
Business rules (approved 2026-10-16):
1.  Only the unused part of a month's **monthly credit** expires, and only for
    Monthly-schedule types with monthly carry-forward off. Opening balances,
    carried-forward days, annual lump and manual adjustments never expire.
2.  Future-month leave uses only credits already recorded for that month plus
    the non-expiring pool.
3.  Leave pending when a month closed is protected; if later rejected,
    cancelled or deleted, that month's expiry is recalculated. Leave booked
    after a month closed never uses that month's (expired) credit.
4.  Policy changes apply from `LeavePolicy.monthly_rules_from` (1st of next
    month, set automatically). Earlier months are never recalculated.
5.  Monthly types are rechecked at approval (balance row locked; refused with
    409 if no longer covered). Annual pending-request validation unchanged
    (see open items).
6.  Dashboard balance cache cleared on approve / reject / cancel / delete for
    all leave types (previously up to 10 min stale after approval).

Implementation: `backend/apps/hrms/services_monthly_statement.py` (one
statement used by dashboard, validation, approval, expiry); expiry written as
append-only `monthly_expiry` ledger rows by difference (idempotent; cannot be
reversed by hand); monthly types get **no annual lump** from joining pro-rata,
policy back-fill, Credit All, the yearly reset or the manual carry-forward run
(yearly carry-forward and caps still apply). New Celery beat task
`sync-monthly-leave-expiry` (daily 00:20 IST, per tenant, catches up missed
days); the 1 Jan reset records December expiry before carrying.
Dashboard shows the statement (carried in, credit, used, pending, expired,
available at month end) and a reconciliation flag.

Cross-tenant cache check: **not** shared — every key is prefixed with the
tenant schema (`core/cache_keys.tenant_aware_key_func`, both cache backends).

## Bug fix — custom leave types could not be applied for
`LeaveRequestCreateSerializer` inherited the model's fixed `LEAVE_TYPE_CHOICES`,
rejecting every custom type (Pink Leave, Menstrual Leave…) before its own
`validate_leave_type()` (which allows active policies) ran. Now an explicit
`CharField`; keys longer than 20 characters (the `LeaveRequest`/`LeaveBalance`
column) get a clear error.

## Migrations for this batch (both additive, tenant schemas)
`hrms 0030`: `ALTER TABLE hrms_leave_policies ADD COLUMN credit_schedule
varchar(10) NOT NULL DEFAULT 'annual'` and `monthly_carry_forward boolean NOT
NULL DEFAULT true` (default then dropped — Django's normal pattern).
`hrms 0031`: `ADD COLUMN monthly_rules_from date NULL`; `monthly_expiry` choice
(no SQL). One small table, constant defaults: no rewrite, no data change.
Rollback while no policy is Monthly: `migrate_schemas hrms 0029`.

## Test results for this batch (local, isolated DB)
-   Monthly Leave + Phase A + Phase B backend tests: all pass (see final report).
-   hrms + dashboard + accounts: 372 run, only the 6 known accounts failures.
-   Full backend suite and frontend (tsc, eslint, vitest): see final report.

## Deploy steps for this batch
```
# as royalhrms
su - royalhrms
cd /var/www/royalhrms/app && git pull origin production
cd backend && .venv/bin/python manage.py showmigrations hrms | tail -4   # expect 0030, 0031 unapplied
# Backup — uses the app's own DATABASE_URL (the old `pg_dump -U royalhrms_user ...`
# form had no password and silently produced 0-byte files every time; see below).
DBURL=$(grep '^DATABASE_URL=' /var/www/royalhrms/app/backend/.env | cut -d= -f2-)
OUT=/home/royalhrms/backup_$(date +%Y%m%d_%H%M%S).dump
pg_dump "$DBURL" -F c -f "$OUT"; echo "pg_dump exit code: $?"; unset DBURL
ls -lh "$OUT"                                                             # several MB, never 0
pg_restore --list "$OUT" | grep "TABLE DATA" | grep -c "tenant_"          # large count = complete
.venv/bin/python manage.py check
.venv/bin/python manage.py migrate_schemas
.venv/bin/python manage.py showmigrations hrms | tail -4                 # all [X]
cd ../frontend && npm ci && npm run build                                # stop if this fails
exit
# as root — Celery beat MUST restart to load the new daily task
supervisorctl restart royalhrms_backend royalhrms_frontend royalhrms_celery_worker royalhrms_celery_beat
supervisorctl status | grep royalhrms
```
After deploy: existing leave types stay Annual — nothing changes until HR sets
a type to Monthly. Smoke test with one test leave type/employee before HR use.

## Open items carried forward
-   Annual leave validation ignores pending requests (two pending can each pass
    against the same yearly balance) — leave unchanged or handle separately.
-   ID card PDF View (Cloudinary check), Demo Corp logo re-upload, ID card
    print click-through.
-   Approval Matrix stage-1 display / RM pop-up; commercial geocoder decision;
    face clock-in liveness sign-off; profile photo safe delete order;
    server reboot pending.

## Backups — finding on 2026-10-16 (important)
Every earlier `pg_dump -U royalhrms_user -h localhost -d royalhrms_db ...` run
(2026-09-21, 10-13, 10-14, 10-16) produced a **0-byte file** — no password was
supplied, so no usable database backup existed until **2026-10-16 07:53 UTC**
(`/home/royalhrms/backup_20261016_075322.dump`, 3.5 MB, verified with
`pg_restore --list`: 245 table-data entries, 232 tenant). Always back up with
the `DATABASE_URL` form above and check the size + `pg_restore --list` before
migrating. No automatic database backup is scheduled on the server; Hostinger
VPS snapshots are the only other recovery point — verify their date.

# 31. Application change log (production support, 2026-10-16 → 2026-10-27)

Same rules as before: built and tested locally against the isolated Docker
Postgres test DB on `localhost:15432`, never production. Production was only
read through read-only `tenant_command shell` checks run by the owner.

"Deployed" = confirmed from server output or a production screenshot. A
screenshot on 2026-10-27 showed the employee dashboard **View all** link, so
everything up to `9a4734d` is live (each deploy pulls all earlier commits).

| Item | Commit(s) | Migration | Pushed | Deployed |
|---|---|---|---|---|
| Profile → Leave: monthly statement; Annual / Monthly views by policy schedule | `658ca25`, `77579fe` | None | Yes | Yes |
| Assets: bulk import (CSV/XLSX) + bulk assign, sample templates | `25eab4e` | None | Yes | Yes |
| Payroll: employee-wise salary components, effective-dated revisions | `35cf87e` | payroll `0019`, `0020` | Yes | Yes (migrations applied) |
| Payroll: Assign/Update CTC modal layout | `ddc82ec` | None | Yes | Yes |
| Assets: current holder (Assignment Details) in Edit Asset | `148ddfd` | None | Yes | Yes |
| Payroll: block ₹0 payslips, server totals, HR payslip view + print, branch-scoped payslip detail | `9712b51` | None | Yes | Yes |
| Payslip layout + employee Raise Query; System Console clock-in | `c8e1194` | None | Yes | Yes |
| Announcement email sent as HTML (+ plain text) | `3ec5b3c` | None | Yes | Yes — Gmail rendering not yet checked |
| Announcements page: collapsible cards | `26f5c71` | None | Yes | Yes |
| Dashboard announcement View modal; banner respects branch/department | `44d95f2` | None | Yes | Yes |
| Employee banner "View all" link; no-branch users never match targeted posts | `9a4734d` | None | Yes | Yes |
| Announcements page open to every signed-in user (route guard + menu) | `eb0ac93` | None | Yes | Not confirmed |
| My Profile: Manager's own Reporting Manager; Work Info reporting fields | `2cbd7cb` | None | Yes | Not confirmed |

## Assets (`25eab4e`, `148ddfd`)
-   **Bulk Import** (Settings → Assets): CSV/XLSX, preview then confirm, 5 MB /
    1,000 rows, every row validated by the normal Add Asset rules, saved one row
    at a time, duplicates reported (re-upload safe). Needs `assets.create`.
-   **Bulk Assign**: Asset Tag + Employee ID, preview then confirm, needs
    `assets.edit`. Rejects unknown/ambiguous Employee IDs, unavailable assets,
    repeated tags, inactive or not-yet-onboarded employees, other branches.
    Already-assigned assets are reported, **never reassigned**. Single and bulk
    assignment share `services_assignment.assign_asset` (row lock, history, audit).
-   **Edit Asset → Assignment Details** (read-only): current holder, dates,
    status. Holder's name/ID shown only to users allowed to see that employee.

## Payroll — employee-wise salary components (`35cf87e`, `ddc82ec`, `9712b51`)
-   Each salary revision now stores its **own copy** of its components
    (`EmployeeSalaryComponent`); editing the shared structure no longer changes
    saved revisions. Older revisions without a copy still use the live structure
    until backfilled.
-   Component **role** (Basic / HRA / Special Allowance / Other) replaces
    exact-name matching; Basic is calculated first; **deduction-type components
    are now subtracted** (they used to be added to gross).
-   Revisions are effective-dated: a future revision no longer skips the
    employee before it starts; **back-dating before the current revision, or
    into finalised payroll, is refused** (no arrears yet). Every revision records
    who saved it and writes an audit entry (`salary_revision_created`).
-   Onboarding approval and employee bulk import create the same component copy.
-   Payslips with ₹0 gross **and** ₹0 net while a CTC is set: shown as a warning
    after processing; **salary transfer confirmation and Mark Paid are refused**.
-   HR payslip view: `/dashboard/payroll/payslips/<id>` (print / Save as PDF).
    `GET /api/payroll/payslips/<id>/` is now branch-scoped (was company-wide).
-   LOP still applies to gross only; deduction components are not prorated.

**Migrations (tenant schemas):** payroll `0019` adds `EmployeeSalaryComponent`,
`SalaryComponent.role`, `EmployeeSalaryConfig.template_structure` /
`created_by`, `EmployeePayslip.other_deductions`; `0020` fills `role` from the
old exact-name rule. Rollback tested locally (drops only the new table/columns;
salary history kept): `migrate_schemas payroll 0018`.

**Backfill (not yet run on production):**
```
# report only — run per tenant, review "skipped" lines before applying
.venv/bin/python manage.py tenant_command backfill_salary_components --schema=<schema>
# then, after review:
.venv/bin/python manage.py tenant_command backfill_salary_components --schema=<schema> --apply
```

**Demo Corp data findings (2026-10-22/23):**
-   "Standard Employee Structure" has one component, `Basic Salary`, role
    Other, **% of Basic 40** → every amount is ₹0. Fix in Settings → Payroll
    Config (add `Basic` % of CTC, deactivate the old one).
-   Anjali sharma's revision (from 2026-10-21) copied that component → next run ₹0.
-   Ravindra malladi's revision (from 2026-10-21) totals **110 % of CTC**.
-   August 2026 cycle is **paid with ₹0** for DEM00026 — unchanged; any arrear
    is a business decision (Payroll → Adjustments).

## Payslips (`c8e1194`)
-   My Payslips: centred layout (≈1180 px, 240 px sidebar, payslip ≤ 820 px),
    months scroll horizontally on mobile, **Print / Save PDF** (A4, payslip only).
-   Employees can **Raise Query** on a sent/acknowledged payslip inside the
    query window; history and HR's reply are shown under the payslip.
-   HR query list and resolve are **branch-scoped** (were company-wide).
    Notifications: HR (branch `payroll.edit` holders + org admins) on raise;
    the employee on resolve.

## Branch Admin — System Console (`c8e1194`)
Cause: Ris `branch_admin` role has **`settings.edit`**; login marks any role
with it as `is_superuser`, so it gets the System Console (which had no clock-in).
Fix: Clock In/Out + "My Attendance Today" added to the System Console. The
permission itself was **not** changed — see open items.

## Announcements (`3ec5b3c`, `26f5c71`, `44d95f2`, `9a4734d`, `eb0ac93`)
-   Email: branded HTML attached as `text/html` with a readable plain-text part;
    the body (typed as plain text) is escaped and keeps its line breaks.
    Deploy needs the **Celery worker** restarted. Emails sent before the fix
    cannot change.
-   Announcements page: cards collapsed to 3 lines, expand/collapse per card,
    ⤢ opens the full view.
-   Dashboard **View** opens the full post in a modal
    (`GET /api/announcements/<id>/`). **View all** opens the Announcements page.
-   Dashboard banner shows the latest eligible pinned post, else the latest
    eligible post. It **used to show the newest post company-wide**, including
    other branches' targeted posts; now same audience rules as the list.
-   Announcements page is self-service: `frontend/proxy.ts` no longer requires
    `announcements.view` (employees were silently redirected to `/dashboard`);
    the menu item is visible to everyone. The backend still shows each user only
    company-wide posts and their own branch/department's; creating, editing and
    deleting still need `announcements.create/edit/delete`.

## My Profile reporting details (`2cbd7cb`)
`MyProfileSerializer` hid the Reporting Manager for every role with
`can_manage_team` (missed when Manager → COO reporting was added in `54c9478`).
Now returned for all roles; Work Info shows Reporting Manager, Reporting
Approver and HR ("Not assigned" when empty). Assignment rules unchanged.

## Test results for this batch (local, isolated DB)
-   assets 86, payroll 86, announcements 22, accounts profile/hierarchy 43 —
    all pass (each batch's final report has the details).
-   Full `apps.accounts` suite (2026-10-27 run): _result pending — add here_.
    Known pre-existing failures there: 6 (profile photo × 5, forgot password × 1),
    same on the previous commit.
-   Frontend: `tsc` and ESLint clean; Vitest 29 files / 206 tests pass.
-   Local tip: the local `.env` sets `REDIS_URL`; run tests with
    `REDIS_URL=""` or every cache call times out (1 h instead of 2 min).

## Deploy notes
-   Only `35cf87e` had migrations (payroll `0019`, `0020`) — already applied.
-   Remaining deploys (`eb0ac93`, `2cbd7cb`): pull, `npm ci && npm run build`,
    restart `royalhrms_backend royalhrms_frontend`. Users must sign in again for
    the new Announcements menu item.

## Open items carried forward
-   **Security — Ris `branch_admin` has `settings.edit`**: company-wide access
    (bypasses branch restrictions everywhere, can open Roles & Permissions).
    Needs an authorization review.
-   **Role permission changes are not audit-logged** (role save logs only name
    and display name) — cannot tell when `settings.edit` was granted.
-   Salary components: run the backfill dry run per tenant; older revisions can
    still be edited in place via `PUT /api/payroll/employee-salary/<id>/`;
    audit entries contain salary amounts (confirm acceptable).
-   Client decisions: does CTC include employer PF/ESI; back-dated revisions and
    arrears; approval workflow for salary changes; LOP on deduction components.
-   Manager reporting hierarchy: Admin Head is company-wide today (confirm);
    no separate "Administrator" role is eligible (confirm role name if needed).
-   `announcements.view` in Roles & Permissions no longer hides the page/menu.
-   Announcement email: verify one real Gmail inbox; optionally re-post Diwali.
-   **`backend/.env.example` was deleted and the deletion was committed in
    `eb0ac93`** (it was removed from the working tree outside the code changes
    and got included when committing). It is only a template (no secrets). To
    restore: `git checkout 9a4734d -- backend/.env.example`, then commit and push.
-   From §30: annual pending-request validation, ID card PDF / logo checks,
    Approval Matrix stage-1 display, geocoder, face liveness, photo delete
    order, server reboot, **no automatic database backup scheduled**.

# 32. Application change log (production support, 2026-10-27 → 2026-11-03)

Same rules as §31: built and tested locally against the isolated Docker
Postgres test DB on `localhost:15432`, never production. Production was only
read through read-only `manage.py shell` checks run by the owner (outputs
recorded below as counts only — no names, emails or bank/UAN/ESIC numbers).

All commits below are on `origin/production` (local branch in sync on
2026-11-03). "Deployed" = confirmed by the owner or a production screenshot.

| Item | Commit(s) | Migration | Pushed | Deployed |
|---|---|---|---|---|
| Employee IDs: first + last-name initials; `convert_employee_ids` command | `6a08efa` | None | Yes | Yes (RIS converted RIS → RSS on 2026-10-28) |
| Manager reporting eligibility by designation | `327c1a1` | None | Yes | Not confirmed |
| Attendance: monthly CSV export | `227abcb` | None | Yes | Not confirmed |
| Attendance: custom date-range export | `0cc4d37` | None | Yes | Not confirmed |
| Company Policy compliance (9 of 10 items) | `aa99d06` | accounts `0101`, attendance `0048`, hrms `0032`, `0033` | Yes | Not confirmed |
| Employee notice period module | `bf288fc` | accounts `0102` | Yes | Yes (owner: "hosted") |
| Notice period bulk import; notice period on employee profile (Employee List) | `60ab66a`, `f47413f` | None | Yes | Not confirmed |
| Document Center: PDF preview HTTP 500 fix | `95fc10a` | None | Yes | Not confirmed |
| Employee ID: per-company format (`RIST0308G`) | `1f1687d` | accounts `0103` | Yes | Not confirmed; RIS conversion **not run yet** |
| Payroll: payslip layouts, display settings, structure import, employee statutory eligibility, audit | `25c76fa` | payroll `0021` | Yes | Not confirmed |

## Attendance export (`227abcb`, `0cc4d37`)
-   Attendance → Export: monthly CSV, then any From–To date range. Same
    permission and branch / team scope as the attendance list.

## Company Policy compliance (`aa99d06`)
Checked against `Company Policy- Updated.pdf`; 9 of 10 items implemented:
missing clock-out rule, late allowance, early-leave allowance, long-leave
notice, policy acknowledgement (Document Center), Company Contact Matrix,
WFH medical proof and WFH daily report. Settings live under Attendance /
Leave settings. **Half-yearly CL is not implemented — waiting for HR.**

## Employee notice period (`bf288fc`, `60ab66a`, `f47413f`)
-   `User.notice_period_days` (0–365, nullable). One field only — used by
    Settings → Notice Period, My Profile → Work Info, Employees → profile
    (Personal tab, read-only) and Separation & Exit (prefill / lock,
    expected last working day). Changes need `employees.edit`, are branch /
    Manager scoped and audit-logged.
-   Settings → Notice Period → **Import** (CSV/XLSX, Employee ID + days):
    preview, confirm, re-validated; blank = skip (never clears); duplicates,
    unknown / out-of-scope / inactive IDs and invalid values are row errors.
    The employee import is unchanged.
-   Employee home dashboard has **no** notice-period card (not requested yet).

## Document Center preview 500 (`95fc10a`)
Cause: the signed file link (2 h) outlived the 15-minute access cookie; a
cookie-less request ran on the public schema → `relation "hrms_documents"
does not exist` → 500. Fix: the signed token carries the company schema;
`Content-Type` from the file name (`application/pdf`, inline); clear 401/404/
502 messages. Also closes a gap where a link from one company could open the
same document number in another. Old links without a schema still work while
the cookie is valid. Open documents need one page reload after deploy.

## Employee ID format (`6a08efa`, `1f1687d`)
-   `EmployeeCodeSettings` is per company (tenant schema). Prefix and the new
    **format** are set in Settings → Employee Code:
    `date_initials` = prefix + DDMM + initials (`RSS0308TG`, default) or
    `first_date_last` = prefix + first initial + DDMM + last initial
    (`RIST0308G`). DEMO2026 and other companies keep the default.
-   `convert_employee_ids` gained `--format`; preview by default, one
    transaction, mapping CSV written before commit, `--revert` restores IDs,
    prefix **and** format.
-   **RIS read-only check (2026-11-02):** prefix `RSS`; 54 users, all active;
    53 `RSS` IDs + 1 blank (onboarding pending); single shape `AAA9999AA`;
    no duplicates; planned conversion = 53 pure reorders, 0 suffixes, 0
    missing data. History: 2026-10-28 bulk conversion RIS → RSS (54), then
    prefix set to `ISS` and back to `RSS` the same day.
-   **RIS conversion — still to run** after `1f1687d` is deployed:
    backup `tenant_ris` → count-only check → preview → `--prefix RIS
    --format first_date_last --apply --mapping-file ~/ris_empid_map_<date>.csv`.
    Keep the mapping CSV safe (contains employee IDs). Tell RIS HR: old
    bookmarks / saved import sheets with `RSS` IDs / ID cards printed since
    2026-10-28 need refreshing.

## Payroll — payslips, structures, eligibility (`25c76fa`)
-   **Payroll Config → Payslip** (new tab): layout Standard / Wage slip;
    UAN and ESIC masked (default) / full / hidden — applied **server-side**;
    always-shown wage-slip deduction rows; stamp image (private storage,
    signed URLs, PNG/JPEG/WebP < 2 MB).
-   **Branch Config:** per-branch layout override and client / principal
    employer name.
-   Payslips save `template`, `adjustment_items` and `identity_snapshot` at
    processing, so issued payslips keep their look; older payslips fall back
    to live details and the Standard layout. Standard layout now itemises
    one-time adjustments; Wage slip shows Actual / Earning (LOP split
    across components for display only), period label, stamp, signatures.
    Net pay is always the stored value.
-   **Salary Structures → Import structures** (create; update only with the
    explicit "Update existing structures" tick, shows employees following
    the structure) and **Assign to employees (import)** (new salary revision
    per row, same CTC; existing revisions never edited).
-   **Statutory eligibility** per employee (Assign/Update CTC): PF / ESI / PT
    "Follow policy" (default, results unchanged) or "Not deducted". Carried
    to the next revision. This is the only part that can change amounts.
-   **Behaviour changes:** employees no longer see **draft** payslips (My
    Payslips, payslip page, voice); opening one's own payslip needs
    `payroll.view_own`.
-   **Audit log** now covers payroll settings, statutory, branch config,
    structures / components, imports, stamp and eligibility changes (salary
    amounts recorded only as "changed").
-   Statutory formulas are **unchanged** (PF / ESIC / PT on full monthly
    amounts; Excel slips use earned wages — compliance review pending).

## Production read-only findings (2026-10-30 → 2026-11-02)
-   Companies: DEMO2026 and RIS, both active, all 10 modules enabled;
    active users 10 and 54.
-   RIS branches: Hyderabad 35, Surat 18, none 1. Some deployed / contract
    staff are recorded as **departments** (e.g. "Technical Deployment",
    "QC/Inspection / HSE Deployment", "Contractual Deployment"). No client /
    principal-employer concept exists; the Orin / Unique Sun Power workers
    from the salary-slip workbook are **not** in Royal HRMS.

## Reports delivered (no code)
-   SaaS subscription / plan architecture assessment (plans should feed the
    existing `Client.enabled_modules`; tables in the public schema).
-   Self-service signup + Razorpay + Platform Admin approval investigation;
    timeline estimate (~10 weeks full scope; 1-week manual-payment or
    reduced-scope options).
-   Salary-slip workbook (6 formats) vs payslip module; final payroll plan
    and decision register (basis for `25c76fa`).

## Test results for this batch (local, isolated DB)
-   Notice period import 11 + related suites: 87 pass.
-   Document Center preview: 10 new; documents / policy / ID card 40 pass.
-   Employee ID format: 14 new; accounts 153 run — 1 known failure
    (forgot password, pre-existing).
-   Payroll + voice + ID card: 879 run, 878 pass — 1 failure
    `test_office_mode_rejected_without_gps` (attendance geofence, not
    touched by this batch; listed in the earlier attendance failures).
-   `apps.tenants`: 11 failures locally, identical on the previous commit
    (local Redis / cache query counts).
-   Frontend: `tsc` and ESLint clean; Vitest 34 files / 241 tests pass.

## Deploy notes
-   Migrations in this batch (all additive, tenant schemas): accounts `0101`,
    `0102`, `0103`; attendance `0048`; hrms `0032`, `0033`; payroll `0021`.
    Back up first, then `.venv/bin/python manage.py migrate_schemas`.
-   Restart `royalhrms_backend royalhrms_frontend`; also
    `royalhrms_celery_worker` for `25c76fa` (payroll models changed).
-   After `25c76fa`: open Payroll Config → Payslip and save once; open an old
    payslip (should look unchanged); process a draft cycle and compare totals
    with the previous run before switching any company / branch to Wage slip.
    Check one real stamp upload (Cloudinary not exercised in tests).

## Open items carried forward
-   **RIS Employee ID conversion** to `RIST0308G` (steps above) — not run.
-   **Half-yearly CL** policy — HR decision; also break deduction, CL notice
    30 days, carry-forward cap.
-   **Payroll decisions:** earned-wage basis for PF / ESIC / PT and rounding
    (compliance advisor); IT Team performance allowance (held back / not paid
    / paid); overtime and extra-day pay (future phase); TDS (out of scope);
    contract workers (branches / client field / separate company).
-   UAN / ESIC still shown in full in the employee profile API
    (`employees.view`) and in ECR / ESIC files — separate decision.
-   SaaS subscriptions / self-service signup: awaiting plan contents, prices,
    payment gateway and approval decisions.
-   Staging environment does not exist yet (needed before signup / payment work).
-   **`backend/.env.example` still missing** (deleted in `eb0ac93`); restore:
    `git checkout 9a4734d -- backend/.env.example`, commit, push.
-   From §31: Ris `branch_admin` has `settings.edit` (security review); role
    permission changes not audit-logged; salary-component backfill dry run;
    **no automatic database backup scheduled**.

---

# 33. Application change log (production support, 2026-11-03)

Same rules as before. Unit tests are mocked (no real Google call from the
dev machine). The Google key is restricted to the Geocoding API and the VPS
IP, so it can only be verified live from this server.

| Item | Commit | Migration | Pushed | Deployed on server |
|---|---|---|---|---|
| Google reverse geocoding for punch locations (Nominatim fallback) | see `git log` | None | Yes | No — needs `.env` key + restart |

## Google Geocoding for attendance punch locations

Why: Nominatim (OpenStreetMap) returns short or missing addresses where OSM
has no street names (§29 open item "Commercial geocoder decision"). The CSV
export and HR drawer only read the stored `AttendancePunch.location_label`,
so changing how the label is produced fixes both.

-   `services_geocoding.reverse_geocode()` now uses the Google Geocoding API
    when `GOOGLE_MAPS_API_KEY` is set; otherwise (or if Google returns
    nothing, errors or is over quota) it uses Nominatim exactly as before.
    Never raises, so a geocoding failure cannot fail a clock-in.
-   Prefers `street_address|premise|subpremise|route`; retries without that
    filter on `ZERO_RESULTS`; skips plus-code-only results; trimmed to 255
    chars. The key is never logged.
-   UK Shift "Office – <Branch>" shortcut, the Celery task, the CSV columns
    and the accuracy warnings are unchanged. Only new punches get the new
    labels; old labels are not rewritten (no backfill command yet).
-   New setting `GOOGLE_MAPS_API_KEY` in `backend/config/settings.py`
    (blank default, like `SARVAM_API_KEY`). No migration, no frontend change.
-   Files: `backend/apps/attendance/services_geocoding.py`,
    `backend/config/settings.py`,
    `backend/apps/attendance/tests_punch_location_geocoding.py` (6 new tests,
    24 in the two geocoding classes pass).

## Google Cloud setup (done by the owner; key value not recorded here)
-   Geocoding API enabled; key restricted to **Geocoding API only** and IP
    `2.25.73.246` (the VPS). Add a temporary IP only for a local test, then
    remove it.
-   Still to confirm: billing linked, daily quota cap (~300/day keeps usage
    inside the free allowance) and a budget alert.
-   The key was pasted into a chat during setup — rotate it if in doubt.

## Findings during local testing
-   Local run with the key loaded returned `REQUEST_DENIED: This IP … not
    authorized` from the developer's own IP — expected with the VPS-only
    restriction; the fallback produced a Nominatim address.
-   A first attempt failed with "API key is invalid" because the `.env` value
    was copied with `<` `>` placeholder brackets. The value must be the bare
    key: no brackets, quotes or spaces.

## Deploy steps for this batch
```
su - royalhrms
cd /var/www/royalhrms/app && git pull origin production
git log --oneline -3
nano backend/.env          # add GOOGLE_MAPS_API_KEY=<bare key>, no quotes/brackets
cd backend && .venv/bin/python manage.py check
exit
# as root — the Celery worker runs the geocoding, so it MUST restart:
supervisorctl restart royalhrms_backend royalhrms_celery_worker
supervisorctl status | grep royalhrms
```
No `migrate_schemas` needed. Verify on the server:
```
cd /var/www/royalhrms/app/backend
.venv/bin/python manage.py shell -c "from apps.attendance.services_geocoding import reverse_geocode as g; print(g(17.4435, 78.3772))"
```
A warning line `Google reverse geocode status=…` means it fell back to
Nominatim. Then clock in once with a test employee and check the label in the
drawer and the CSV export.

## Open items
-   Confirm quota cap + budget alert; optional backfill command for old punches.
-   Google's terms on storing geocoded addresses — confirm acceptable.
-   `git remote` in this checkout points at `Sria-Infotech-Pvt-Ltd/Royal-HRMS`,
    while §26 records `Sriainfotech/Royal-HRMS` as the real repo — confirm
    which one the server's deploy key can read before pulling.

---

# 34. Application change log (SaaS & Subscriptions, 2026-11-03 → 2026-11-04)

Same rules as before: built and tested locally against the isolated Docker
Postgres test DB on `localhost:15432`, never production. Production was only
read through read-only checks run by the owner (counts only, below).

**Status: all of this is uncommitted on local `production`.** On 2026-11-04
the local branch was brought level with `origin/production` (`5a60da30`,
§33) without losing any local change: stash → fast-forward pull → re-apply;
the only conflict was this file (both sides added "§32" — the remote section
became §33). Pre-merge backups (patch + new files) kept outside the repo.

| Item | Migration | Pushed | Deployed |
|---|---|---|---|
| SaaS Priorities 1–3: plans, feature catalogue, manual assignment, module enforcement, legacy backfill | tenants `0012`, `0013` | No | No |
| SaaS Priority 4: website registration API + Platform Admin approval (payment-gateway interface only) | tenants `0014` | No | No |
| Manual payment tracking (payment status, payments, receipts, waiver, provisioning after payment) | tenants `0015` | No | No |
| Plan currency dropdown (9 currencies) | None | No | No |
| SaaS form validation (frontend + backend) | None | No | No |
| SaaS UI fixes (alignment, pagination, tab info icons, payments layout) | None | No | No |

## SaaS Priorities 1–3 — plans and subscriptions
-   Platform Admin → **SaaS & Subscriptions** (new menu): Dashboard,
    Subscription Plans, Customer Subscriptions, Customer Registrations,
    Subscription History.
-   Plans: name, code, price per employee / month, currency, GST (% and
    inclusive flag), billing periods, min / max employees, status
    (draft / active / inactive), published flag, display order, features.
    Seeded (migration `0013`): Starter ₹49, Growth ₹99, Business / Premium
    ₹149 — **active, not published**. Editing a plan never changes existing
    subscriptions (price and features are copied onto the subscription).
-   Feature catalogue (`apps/tenants/modules.py`): core (always on), module
    (real switch in `Client.enabled_modules`), display (shown on the plan
    only) and coming soon (cannot be included). Dependencies are added
    automatically (Payroll → Attendance + Leave; Face ID → Attendance).
-   Assigning a plan writes the company's modules; the API module gate and
    the menus follow it immediately (company cache invalidated, JWT carries
    the modules). Documents / Assets / WFH are only gated when
    `SUBSCRIPTION_ENFORCEMENT=on`.
-   New settings (all safe by default): `SUBSCRIPTION_ENFORCEMENT=off`
    (`off` / `shadow` / `on`), `SUBSCRIPTION_ALLOW_OVERRIDES=False`,
    `PAYMENT_GATEWAY=''`.
-   `manage.py assign_legacy_subscriptions` — preview by default; `--apply`
    gives existing companies (DEMO2026, RIS) a "legacy" subscription that
    keeps their exact current modules. **Not run on production.**

## SaaS Priority 4 — website registration (payment gateway deferred)
-   Public API (`/api/public/plans/`, `/api/public/registrations/`) for the
    company website; Royal HRMS itself has no public signup page.
-   Platform Admin reviews registrations (filters, approve with optional new
    company code, reject with reason / refund status) and gets a bell
    notification.
-   A registration can be approved **only after a verified gateway payment**.
    Only the interface exists (`apps/tenants/payments.py`); no gateway is
    connected (Priority 5 — not approved by the client), so registrations
    stay "Awaiting payment". No route can mark a registration paid.

## Manual payment tracking (migration `0015`)
-   Three independent statuses on a subscription: **Payment** (Pending /
    Paid / Partially paid / Failed / Waived), **Subscription** (Active /
    Inactive), **Provisioning** (Awaiting payment / In progress / Success /
    Failed).
-   **Assigning never marks a subscription paid.** It is saved "Awaiting
    payment": an existing company keeps its current modules, a new company is
    not set up (company row only, new state `awaiting`, ignored by the
    15-minute stale sweep and by `cleanup_failed_tenants`).
-   Payments: amount, method (UPI, bank transfer, NEFT, RTGS, cash, cheque,
    other), date, reference, notes, optional receipt (PDF / JPG / PNG ≤ 5 MB,
    private Cloudinary storage, streamed through the API). Each payment is
    recorded, then **confirmed** (or confirmed in the same step with an
    explicit tick) or **rejected** with a reason. Never edited or deleted.
-   Paid = confirmed payments ≥ amount due. Modules are applied (or the new
    company is provisioned through the existing Celery task) only when
    payment is **Paid or Waived** (waiver needs a reason). Provisioning shows
    Success only after the modules are actually in place.
-   Every change → subscription history + Platform Admin audit log.
-   Plan changes and end-date changes still apply immediately (unchanged).
    Website-approved subscriptions are recorded as Paid (gateway-verified).
-   Existing subscriptions at migration: provisioning Success, payment
    Pending (never assumed paid).

## Currency, validation and UI
-   Plan currency is a dropdown: INR (default), USD, EUR, GBP, AED, SAR, CAD,
    AUD, SGD; backend accepts only these ISO codes. One formatter for all
    SaaS amounts (₹49, $49, €49 …). No conversion; existing INR data and
    subscription price snapshots unchanged.
-   Validation on every SaaS form, in the form (message under the field) and
    in the API: names (letters), plan code, company code (same rule as
    website sign-up — it becomes the schema name), email, phone, GSTIN,
    money (positive, 2 decimals), GST 0–100, employee counts (1–100,000,
    min ≤ max, within the plan's range), real dates in a sane range, end ≥
    start, dropdown values, text lengths.
-   UI: SaaS page padding and header alignment; Plans table badges / buttons;
    Customer Subscriptions gets Payment and Provisioning columns; Payments
    section (amount due / received / balance, history, receipt preview,
    confirm / reject in the status column); receipt remove (✕); disabled
    buttons look disabled in SaaS pages; Subscription History pagination
    (20 per page); ⓘ help tooltips on the five SaaS tabs.

## Bugs found and fixed during testing (before any deploy)
-   Applying a subscription to a company whose schema did not exist yet ran
    the full schema migration inside the web request (django-tenants
    `save()`) — now a queryset update + explicit cache invalidation.
-   `/api/public/` blocked for signed-in users of an inactive subscription.
-   Registration did not keep the plan's features if the plan was edited
    before approval.
-   `sweep_stale_provisioning` used `created_at`: a company that waited for
    payment (or an older failed company being retried) would be marked failed
    within minutes of setup starting — now `updated_at`, and each move to
    pending stamps it.
-   HTTP 500 instead of a message for: negative employee count on Change
    plan, `NaN` / oversized amount due, impossible dates (e.g. 30 Feb).
-   Receipt upload failed ("not a file"): the Platform Admin API client sent
    JSON — upload now sends multipart.
-   Confirm button silently disabled when amount due was unset — it now
    opens the amount-due box.

## Tests (local)
-   Backend SaaS suites (`tests_saas`, `tests_registrations`,
    `tests_saas_regression`, `tests_saas_payments`, `tests_saas_validation`):
    78 pass; with the merged §33 geocoding tests: **117 pass**.
    `manage.py check` clean, `makemigrations --check` = no changes.
-   Earlier local integration run (real schema creation, Redis, JWT,
    middleware): 32 / 32 checks. Celery worker exercised for real on a demo
    company (provisioned after full payment confirmation).
-   Frontend: `tsc` and ESLint clean, Vitest 37 files / 258 tests, `next
    build` succeeds (all `/platform-admin/saas/*` routes).
-   Not tested: real SMTP delivery, a real payment gateway, Cloudinary receipt
    upload from the browser (unit tests use local file storage), staging.

## Production read-only findings (2026-11-04)
-   **DEMO2026 payroll, Aug + Sep 2026** (cycles labelled by `cycle_start`;
    cycles run 25th → 24th): 3 cycles — Aug `78c9a014` (Suryapet, paid,
    1 payslip, confirmed salary transfer), Aug `29717edd` (Khammam HRMS,
    attendance pending, 0), Sep `cba17ee5` (Suryapet, query window open,
    5 payslips); 1 payslip query, 2 manager approvals, 1 transfer batch +
    1 item, 0 adjustments, 0 linked expenses, 16 audit rows, 13
    notifications; no stored payslip PDFs.
-   Owner confirmed it is demo data and asked to delete it. A cleanup script
    was prepared and rehearsed locally (dry run rolls back; apply needs an
    explicit phrase; aborts unless the 3 cycles and all counts match; keeps
    audit history and adds one audit entry). Backup step: `pg_dump -n
    tenant_demo2026`. **Whether it was run on the server is not confirmed.**
-   App note: cancelling a cycle does not hide its payslips from employees
    (My Payslips does not filter cancelled cycles).

## Reports delivered (no code)
-   "Coming soon" modules audit: none can be marked Available. Shifts exist
    (shift master, effective-dated assignment, weekly off) inside Attendance,
    but not roster planning; no training, appraisal / performance, TDS,
    report builder, multi-entity, customer API or custom workflow code.
    `/dashboard/reports` is a static placeholder.

## Local development notes
-   D: drive was full (`ENOSPC`): `frontend/.next` is now a junction to
    `%LOCALAPPDATA%\royalhrms-next-cache` on C:, so the frontend must be
    started with `NODE_PATH=<frontend>\node_modules` (otherwise "Cannot find
    module"). Remove the junction once D: has space.
-   Local DB migrated to the current code; a local-only platform admin and a
    demo company (`PAYDEMO`) exist there. Local email is the in-memory
    backend, so credentials are read via Companies → View credentials.

## Deploy steps (after commit + push; back up first)
```
su - royalhrms
cd /var/www/royalhrms/app && git pull origin production
cd backend && .venv/bin/python manage.py migrate_schemas --shared   # tenants 0012–0015 (public schema)
.venv/bin/python manage.py check
exit
supervisorctl restart royalhrms_backend royalhrms_frontend royalhrms_celery_worker royalhrms_celery_beat
```
-   Leave `SUBSCRIPTION_ENFORCEMENT` unset / `off` and `PAYMENT_GATEWAY`
    empty. Do **not** publish plans until the gateway is approved.
-   Check: Platform Admin → SaaS shows the 3 plans; existing companies show
    "Not assigned" and keep all their modules.
-   Legacy backfill only after approval:
    `manage.py assign_legacy_subscriptions` (preview), then `--apply`.

## Open items
-   Commit + push of all the above; then drop the pre-merge stash.
-   Priority 5 (payment gateway) — deferred until the client approves.
-   Legacy backfill for DEMO2026 / RIS; plan for switching
    `SUBSCRIPTION_ENFORCEMENT` to `shadow` / `on`.
-   Platform Admin sidebar does not collapse on phones (all Platform Admin
    pages are cramped below ~768 px).
-   Companies → Add Company still uses the older, looser company-code check.
-   GST defaults to 18 % for every currency (set 0 manually for non-INR).
-   DEMO2026 Aug / Sep payroll cleanup — confirm whether it was run.
-   Staging environment still missing; `backend/.env.example` still missing.

------------------------------------------------------------------------

# 35. Application change log (production support, 2026-11-04 → 2026-11-10)

Same rules as before: code was built and tested locally against the isolated
Docker Postgres test DB on `localhost:15432`, never production. Production
was only read, through read-only commands run by the owner (counts and
config only; no passwords, tokens or personal data recorded here).

**Status update for §34:** the SaaS work in §34 was committed and pushed on
2026-11-04 (`7bb6624c`, `6c9ad625`) and deployed that day (tenants
migrations `0012`–`0015` ran; the backend restart caused a short outage at
about 17:02 IST — see "Login timeout" below).

| Item | Commit | Migration | Pushed | Deployed |
|---|---|---|---|---|
| SaaS module access fixes + WebSocket notifications (frontend) | `34907afb` | None | Yes | Owner ran the deploy on 2026-11-06 — confirm with `git log --oneline -3` on the server |
| SaaS: amount due recalculated on plan change, "plan edited" notice, effective modules | `b8dedcd3` | None | Yes | Same as above |
| nginx `/ws/` route on the website site | server config only | — | — | **Yes** (2026-11-06, verified) |
| Payroll Phase 1 + Phase 7 (reprocess fix, adjustments import) | uncommitted | None | No | No |
| Payroll Phase 3 (salary setup import) + adjustments branch scoping | uncommitted | None | No | No |
| SaaS end date (calendar months) + Record Payment totals | uncommitted | None | No | No |
| Company Settings → Plan Details tab (read-only) | uncommitted | None | No | No |

## Login timeout on the RIS mobile app (investigated 2026-11-06, no code change)
-   Report: "login taking too long" on the mobile app (5 Nov, 11:04 IST).
-   **Root cause: the app's request never reached the server.** nginx logged
    one request from the Flutter app (`Dart/3.12`) between 10:30 and 12:00
    IST and no login at 11:04. The server was healthy (login ≈ 60 ms through
    nginx, password check 0.23 s, Redis and PostgreSQL normal, load 0.01).
    5 Nov: 234 logins OK, 0 timeouts, 0 `499`, 0 server errors.
-   The §34 deploy (4 Nov ≈ 17:02 IST) caused a short "connection refused"
    window and 26 rate-limited (`429`) logins from people retrying.
-   To pass to the Flutter app developer: sensible timeout + retry, a
    "slow / no internet" message, stop the spinner on every failure,
    double-tap protection; the app calls `/dashboard/` and `/activities/`
    (not API paths) and often sends an expired token before refreshing.
-   Lesson for deploys: build first, restart the backend last, so the
    outage is seconds, not minutes.
-   Side findings: Sarvam text-to-speech returns `402 Payment Required`
    (account needs topping up); login rate limit is 20 / hour per IP and
    company, which a whole office on one connection could hit.

## Real-time notifications — WebSocket 404 (fixed 2026-11-06)
-   Symptom: browsers hit `GET /ws/notifications/` → 404 several times a
    second; the backend log had **0** WebSocket connections and **277,160**
    plain GETs. Live notifications had never worked in production.
-   Root causes:
    1.  `api.royalhrms.com` nginx site has no `Upgrade` / `Connection`
        headers, so the upgrade was stripped and Daphne answered 404.
    2.  The website site (`royalhrms.com`) had no `/ws/` route.
    3.  The frontend opened the socket on `api.royalhrms.com`, but the
        login cookie belongs to `royalhrms.com` only, so the socket would be
        anonymous even with nginx fixed.
-   Fix:
    -   **nginx (done on the server, backup in `/root/royalhrms-frontend.bak-*`):**
        `location /ws/` in `/etc/nginx/sites-available/royalhrms-frontend`
        → `proxy_pass http://127.0.0.1:8001`, HTTP/1.1, `Upgrade` /
        `Connection "upgrade"`, forwarded headers, 3600 s timeouts.
        Verified: `https://royalhrms.com/ws/notifications/` → `403` without
        login (correct — it reaches Daphne).
    -   **Frontend (`34907afb`):** the browser connects to the same host the
        user is on (`wss://royalhrms.com/ws/notifications/`); after repeated
        refusals it stops reconnecting and falls back to the 60-second
        polling. No cookie or security setting changed.
    -   Backend WebSocket tests added (`notifications/tests_websocket.py`):
        auth required, user + company isolation, live delivery.
-   Optional, not done: the same `/ws/` block on the API site (only needed
    by clients that use `api.royalhrms.com`, e.g. the Flutter app).
-   Check after deploy: F12 → Network → WS shows `101`; Daphne log shows
    `WSCONNECT`; the `GET /ws/notifications/ 404` lines stop.

## SaaS module access (`34907afb`)
-   **Bug:** Assets, Documents and WFH were only gated when
    `SUBSCRIPTION_ENFORCEMENT=on` (it is `off` in production), and were
    added to every company's menu, so plans without Assets still showed the
    Assets menu, page and APIs.
-   **Fix:** once a company's plan is applied (paid / waived), the plan
    decides Assets, Documents and WFH exactly — sidebar, Settings cards,
    employee Assets tab, page links and every `/api/assets/` endpoint.
    Companies without a plan keep their current access.
-   Tests: `tenants/tests_saas_access.py`.

## SaaS plan changes (`b8dedcd3`)
-   **Upgrade kept the old amount due.** New shared calculator
    `tenants/pricing.py`; a plan change (upgrade, downgrade, same plan)
    recalculates amount due = price × employees × billing period + GST,
    records it in history and refreshes the payment status (a paid
    subscription that upgrades becomes Partially paid). Refused if the
    employee count or billing period doesn't fit the new plan. The preview
    shows old → new price and amount due.
-   **Plan edits vs existing customers:** the snapshot rule is unchanged
    (editing a plan never changes existing subscriptions). New notice
    "{Plan} was edited after this subscription was assigned" with
    **Review latest plan → Apply latest plan**.
-   Company profile shows the **effective** modules (what login and the API
    gate use). Direct `enabled_modules` edits through the Platform Admin
    company API are refused for companies on a subscription.
-   Existing amounts due are not changed retroactively.
-   Production state read on 2026-11-06 (all provisioning `success`):
    SPARK2026 Growth, DEMO2026 Growth, WROGN2026 Business / Premium,
    NEXA001 Enterprise. NEXA001 holds an older copy of the Enterprise plan
    (fewer modules than Growth) — use **Apply latest plan** if the current
    Enterprise plan should apply. Not changed by us.
-   Tests: `tenants/tests_saas_plan_changes.py` (13). SaaS 103/103, frontend
    264/264 at the time.

## Payroll inspection (2026-11-09, report only)
-   Compared Royal HRMS payroll with the client's IT Team salary register
    (Excel screenshots). **The screenshot data was not imported.**
-   Main differences: PF on full Basic (sheet uses earned Basic); earned
    amounts per component not stored; employer PF 13 %, service charge 4 %,
    Sub Total, Payable Amount and a wages register don't exist; DOJ and
    unpaid leave are not used for proration; no rounding to the rupee.
-   Bugs found: reprocessing reset bonus and reimbursements to 0; editing a
    draft payslip didn't keep statutory figures consistent; adjustments
    import had no preview, partial saves, duplicates on re-upload and no
    branch scope.

## Payroll Phase 1 + Phase 7 (uncommitted, no migration)
-   Reprocessing keeps bonuses and reimbursements (net pay unchanged by a
    reprocess); LOP on a draft payslip is charged on salary components
    only; ESI employee share rechecked when LOP changes; one shared totals
    function. Payslips without bonus / reimbursement are unchanged (tested
    field by field).
-   Adjustments import rebuilt on the salary-structure import pattern:
    server templates (CSV / Excel), preview, all-or-nothing, duplicate and
    re-upload refusal, branch scope, months already sent / paid / processing
    refused, audit log. `.xls` no longer accepted (it never worked —
    `xlrd` is not installed).
-   Files: `payroll/views/cycles.py`, `views/payslips.py`,
    `views/adjustments.py`, `urls.py`, new `services_adjustment_import.py`,
    new tests `tests_reprocess_and_edits.py`, `tests_adjustment_import.py`;
    frontend `AdjustmentImportModal.tsx` (new), `PayrollAdjustments.tsx`,
    `lib/api/endpoints.ts`.

## Payroll Phase 3 — salary setup import (uncommitted, no migration)
-   Payroll → Salary Setup → **Import Salaries**: CSV / Excel templates,
    preview with per-row / per-field errors, all-or-nothing, duplicates
    refused, identical rows reported as "No change", same effective date
    replaced only with an explicit tick, revision history kept, salary
    structures never changed, branch HR limited to their branch.
-   **Security fix:** branch HR can only list, add and delete adjustments
    for their own branch's employees.
-   Files: new `payroll/services_salary_import.py`,
    `services_structure_import.py` (`read_rows(..., keep_other=False)`),
    `views/structures.py`, `urls.py`, new `tests_salary_import.py`; frontend
    `SalarySetupTab.tsx`, `SalaryStructureImportModal.tsx` ("salaries"
    mode), `importModals.test.tsx`.
-   Tests: payroll 159/159; frontend 272/272; browser 15/15 (local).

## SaaS end date + Record Payment (uncommitted, no migration)
-   Owner decisions: calendar-month end date (same day next month, or the
    last day of a shorter month; leap years handled; yearly = +12 months);
    "No end date" stays possible; **expiry is not enforced**; overpayment
    → warn; end date recalculated when the billing period changes; existing
    waived subscriptions **not** backfilled.
-   Assignment form fills the end date automatically; a hand-typed date is
    kept. Website sign-ups use the same function (unchanged results).
-   Payments: server-calculated Subscription amount, Paid (confirmed),
    Awaiting confirmation, Outstanding (and Overpaid when it happens);
    payment amount pre-filled with what is still to collect; the subscription
    amount is calculated on the server if missing and an employee count
    exists; a payment above the outstanding amount needs "Record anyway".
    Default dates use the local date instead of UTC.
-   Production read (2026-11-09): ORBIT2026 monthly 09 Nov → 09 Dec, paid;
    SPARK2026, DEMO2026, WROGN2026, NEXA001 monthly, no end date, waived.
    None of these change with this release. Visible change: recording a
    payment on a waived subscription shows the overpayment warning first.
-   Files: `tenants/pricing.py` (`add_months`, `period_end`),
    `registrations.py`, `billing.py`, `views_saas.py`, `serializers_saas.py`,
    `tests_saas_payments.py` (one assertion reworded), new
    `tests_saas_end_date_payments.py`; frontend
    `AssignSubscriptionModal.tsx`, `PaymentsSection.tsx`, `PaymentFields.tsx`,
    `types/platformAdmin.ts`, new `lib/saasDates.ts` (+ test).

## Company Settings → Plan Details tab (uncommitted, no migration)
-   New tab after Company Information on `/dashboard/settings/company`
    (`?tab=plan` opens it). Visible only with `settings.edit` (System Admin,
    HR Admin); branch admins and employees don't see it and the API returns
    403. **Strictly read-only.**
-   Shows: current plan (description, billing cycle, dates, days left,
    status, payment status, price, employee count, total / paid / awaiting
    confirmation / outstanding; "Waived" never shown as Paid); every module
    with a one-line description, included vs enabled, added / removed /
    dependency and "Activates when payment is confirmed"; other active
    public plans with per-employee price, estimate for the company's
    employee count, extra modules and a comparison; payment history
    (confirmed + awaiting confirmation; rejected hidden; no internal notes).
-   Module descriptions also shown in the Platform Admin plan editor.
-   API: `GET /api/settings/company/plan/` — company taken from the session,
    never from a parameter.
-   Files: `tenants/modules.py` (descriptions), `billing.py`
    (`payment_totals`, shared with the admin serializer),
    `serializers_saas.py`, new `customer_plan.py`, new `views_company.py`,
    `accounts/urls.py`, new `tests_plan_details.py` (14); frontend
    `settings/company/page.tsx`, new `_components/PlanDetailsTab.tsx`, new
    `lib/planDetails.ts` (+ test), new `types/planDetails.ts`,
    `lib/api/endpoints.ts`, `types/platformAdmin.ts`, `PlanEditorModal.tsx`.
-   Tests: backend 14/14 and SaaS / payment / registration modules
    135/135; frontend 293/293, `tsc` + ESLint clean; browser 7/7 (local).

## Email Logs — investigation only (2026-11-09, no code change)
-   "0 emails" is correct: **all six companies have 0 recruitment
    candidates**, and only recruitment actions write to Email Logs.
-   Onboarding and assessment emails **are** sent (Celery worker logs) but
    are never written to Email Logs.
-   **Four companies have no SMTP configured** — NEXA001, ORBIT2026,
    SPARK2026, WROGN2026 — so every email there (welcome, OTP, password
    reset, onboarding, assessments, payslips) fails silently; last seen
    5 Nov 2026. DEMO2026 and RIS have active Gmail SMTP.
-   Older failures, now stopped: Gmail `535` (last 22 Sep), missing
    `provider` column during a deploy (15 Sep), connection closed (2 Oct),
    Gmail `421` (8 Oct).
-   Fix for the four companies is configuration only: Settings → SMTP
    (Gmail needs an App Password). Not done by us.
-   Other weaknesses: Email Logs not limited by branch; subject stored is
    not the real subject; no error reason; **SMTP passwords stored in plain
    text** (`SMTPSettings.password`).

## Test environment notes
-   The full `apps.tenants` suite shows 2 failures and a chain of
    "connection already closed" errors when run as one batch; the same
    happens on an untouched copy of `b8dedcd3`, so it is pre-existing. Run
    the tenants test modules by name.
-   Local-only test data: company `ACCTEST` (payroll on, two branches, a
    "BT Standard" structure, a company HR and a branch HR test user,
    employees BT001 / BT002 / BT101), a paid Starter subscription on
    `TESTCO`, and a local Platform Admin test user. Local DB only.
-   Known display quirk (pre-existing): `formatMoney` drops a trailing zero
    (₹578.2).

## Deploy steps for the uncommitted batch (after commit + push)
No migration and no new package. Commit as three commits (payroll, SaaS
end date / payments, Plan Details).
```
su - royalhrms
cd /var/www/royalhrms/app && git pull origin production && git log --oneline -3
cd frontend && npm run build          # stop if the build fails
exit
# as root — build first, restart last:
sudo supervisorctl restart royalhrms_backend royalhrms_celery_worker royalhrms_celery_beat royalhrms_frontend
sudo supervisorctl status | grep royalhrms
```
-   Check: HR Admin sees Settings → Company → Plan Details; a branch admin
    doesn't; Platform Admin plan editor shows module descriptions; Payroll
    Salary Setup and Adjustments show the import buttons.

## Open items
-   Commit, push and deploy the uncommitted batch above (owner's approval).
-   Confirm the server is on `b8dedcd3` (or later).
-   **Payroll Phase 0 business rules** (import style, month days, PF base,
    employer PF 13 %, monthly bonus, Payable Amount, service charge,
    advance, unpaid leave / DOJ, rounding, bank / UAN in the register,
    interns, meaning of "gross") — Phases 2, 4, 5 and 6 are blocked on them.
-   Payslip edit has no branch check yet (branch HR can edit other
    branches' draft payslips).
-   **Email Logs decisions:** option A (one list with a Type filter) or B
    (separate tab); log all system emails; warn when a company has no SMTP;
    platform SMTP fallback; encrypt SMTP passwords.
-   SMTP setup for NEXA001, ORBIT2026, SPARK2026, WROGN2026.
-   NEXA001: decide whether to **Apply latest plan** (Enterprise).
-   Optional `/ws/` block on the API nginx site for the Flutter app.
-   Flutter app fixes (timeouts, retry, messages) — app developer.
-   Sarvam TTS account top-up (`402`).
-   Payment gateway (Priority 5) — still deferred.
-   Subscription expiry enforcement — not approved; end dates are
    informational only.
-   Carried from §34: legacy backfill decision, `SUBSCRIPTION_ENFORCEMENT`
    plan, Platform Admin mobile layout, Add Company code check, GST default
    for non-INR, DEMO2026 Aug / Sep payroll cleanup confirmation, staging and
    `backend/.env.example` still missing.

------------------------------------------------------------------------

# 36. Server operations log (2026-10-28 → 2026-11-12)

Infrastructure and operations work, not application code. Secrets, passwords
and personal data are not recorded here. Word documents for the client's
deployment team (listed at the end) are kept outside the repo.

## RIS inactive accounts deleted (2026-10-28)
-   After the RIS → RSS conversion (§32), 8 inactive **duplicate** accounts
    (same person re-created with a different email: same name, phone and
    date of joining) and 1 inactive former employee who had never logged in
    were deleted, after HR confirmation.
-   Checked first with Django's deletion `Collector`: only auto-created rows
    (`LeaveBalance`, `EmployeeWeeklyOffAssignment`, one `EmployeeProfile`); no
    attendance, payroll, leave usage or documents; no links on other records
    cleared. Each delete ran in one transaction with an `AuditLog` row
    (`employee_duplicate_accounts_deleted`, `employee_inactive_account_deleted`).
-   Restore points (contain personal data, delete when no longer needed):
    `/root/backups/royalhrms_db_before_delete_dupes_20261028_0653.dump`,
    `/root/backups/royalhrms_db_before_delete_RSS0605PP_20261028_0659.dump`.

## Google Maps key deployed (2026-11-10)
-   `GOOGLE_MAPS_API_KEY` added to `backend/.env` (backup
    `backend/.env.bak_20261110_0726`), `manage.py check` clean,
    `royalhrms_backend` + `royalhrms_celery_worker` restarted. Server was on
    `9970fdb` at the time.
-   First live call returned `REQUEST_DENIED`: the server calls Google over
    **IPv6** (`2a02:4780:75:8f41::1`) and the key allowed only the IPv4
    address. Fixed by adding the IPv6 address to the key's IP restriction;
    re-test returned a Google address with no fallback warning.
-   **Any future IP-restricted API key must list both the IPv4 and the IPv6
    address of this server.**

## Live server inventory (2026-11-12) — corrections to §§2–24
-   **Third application, bito:** `bitojobs.com`, `www.bitojobs.com`; folder
    `/var/www/bito/app/bito-jobs/backend`; Supervisor `bito_daphne`
    (`daphne -b 127.0.0.1 -p 8002 app.main:app`) and `bito_worker`
    (`python -m app.worker`); Linux user `bito`. Its Nginx `server_name` also
    contains the bare IP `2.25.73.246`.
-   **CareerBuddy dev copy:** `dev.careerbuddy4u.com`;
    `/var/www/careerbuddy4u-dev/app`; Supervisor `careerbuddy_daphne_dev`
    (`/usr/local/bin/careerbuddy-daphne-dev.sh`, Daphne on 127.0.0.1:8010).
-   **Docker is installed** (contrary to §16): one container `minio`
    (`quay.io/minio/minio`) published on 0.0.0.0:9000 (API) and :9001
    (console). UFW also allows 9000/9001 (IPv4), and Docker-published ports
    bypass UFW anyway, so **the MinIO console is reachable from the
    internet**. CareerBuddy prod and dev proxy `/storage/` → 127.0.0.1:9000.
-   PostgreSQL is `postgresql@16-main`; MySQL also listens on 127.0.0.1:33060.
-   **Ports to add to the "do not reuse" list (§10):** 3001, 5432, 8001,
    8002, 8010, 9000, 9001, 33060.
-   Exporter service names are `nginx-exporter` and
    `prometheus-mysqld-exporter` (not the names in §12).
-   Certificates (auto-renewed by certbot): careerbuddy4u.com 2026-12-28,
    bitojobs.com 2027-01-05, dev.careerbuddy4u.com 2027-01-26, royalhrms.com
    (+ www, api) 2027-01-29, monitor.careerbuddy4u.com 2027-01-30.
-   Disk 17 GB used of 193 GB; no swap; no scheduled database dumps for any
    application; unattended-upgrades reports a package it could not install.

## Grafana (2026-11-11)
-   `https://monitor.careerbuddy4u.com`, Grafana 13.1.0. Nobody had the admin
    password, so it was reset (backup `/root/backups/grafana_20261111_1703.db`).
    Run the CLI as user `grafana` **from `/usr/share/grafana`** — from `/root`
    it panics with "error getting work directory: permission denied":
    `cd /usr/share/grafana && ... | sudo -u grafana grafana cli --homepath /usr/share/grafana --config /etc/grafana/grafana.ini admin reset-admin-password --password-from-stdin`.
    The password is held by the owner, not recorded.
-   The server and Grafana belong to the client; the client's team gets its
    own Grafana user (organisation role Admin). Full visibility is agreed.

## CareerBuddy-only monitoring (applied 2026-11-12)
-   Backup of all changed files: `/root/backups/cb_metrics_20261112_0909`.
-   `nginx.conf`: `log_format cb_json` (JSON: time, host, ip, method, uri
    **without query string**, status, bytes, `request_time`,
    `upstream_response_time`, user agent) after the shared `access_log` line.
-   `sites-available/careerbuddy4u`, 443 block: its own log
    `/var/log/nginx/careerbuddy4u.access.log cb_json` plus the shared
    `access.log` (kept). `nginx -t` + reload, no downtime.
-   Promtail: new job `careerbuddy_access` (labels `app=careerbuddy`,
    `job=careerbuddy`, `env=production`, `method` extracted). The two shared
    Nginx jobs were relabelled `host=all-sites` — the old `host=careerbuddy4u.com`
    label was wrong, that log contains every site.
-   Grafana dashboard **"CareerBuddy — Production"** (17 panels): visitors,
    requests, logins per minute for `/users/login/` and
    `/employer/accounts/employer/login/`, error rate, response time
    (p95 / average), slowest pages, MySQL, server.
-   Rollback: copy the files back from the backup folder, `nginx -t &&
    systemctl reload nginx`, `systemctl restart promtail`.
-   Not done: process-exporter (per-application CPU/RAM); Loki retention to
    confirm (the logs contain visitor IP addresses).

## CareerBuddy capacity findings (for its pilot — CareerBuddy team's decision)
-   One Daphne process (about 8 threads for normal Django views, about one
    CPU), no Celery or worker, `proxy_read_timeout 86400` on `location /`,
    `client_max_body_size 300M`, Nginx `worker_connections 768`.
-   Recommended before a 500-user pilot: 3–4 Daphne processes on free ports,
    `ASGI_THREADS` 16–32, 4 GB swap, 60–120 s timeout for normal pages, stop
    the dev copy during the pilot, and a load test.

## Documents for the client deployment team (not in the repo)
-   `Server_Architecture_srv1795199_v1.0.docx`,
    `Application_Update_Procedures_v1.0.docx` (Royal HRMS standard procedure;
    CareerBuddy part is a DRAFT for their team to confirm),
    `CareerBuddy_Metrics_Plan_v1.1.docx`, `careerbuddy_production_dashboard.json`.

## Open items
-   MinIO 9000/9001 public exposure; swap; scheduled database backups;
    pending OS updates and reboot; bito answering on the bare IP.
-   CareerBuddy pilot fixes and load test; process-exporter; Loki retention.
-   Delete old dumps in `/root/backups/` once they are no longer needed
    (they contain personal data).

------------------------------------------------------------------------

# 37. Application changes and operations log (2026-11-12 → 2026-11-23)

Production support since §36. Secrets, passwords, face data and personal
data are not recorded here; employees are referred to by employee ID only.

## Commits (branch `production`)
| Commit | Date | Change |
|---|---|---|
| `9b562220` / `7ba855a6` | 11-12 | Training & Learning module (incl. validation fixes, `videos_optional`, migration `training.0003`) |
| `faf5ba7c` | 11-12 | Leave: gender rules enforced (apply check, eligible-only picker, gender on create, HR credit), unused balances auto-removed when a policy's gender narrows, cleanup command |
| `0d1b718e` | 11-12 | Leave: document required/optional follows leave type settings; custom leave type names; gender filter in Manage Leave Credits |
| `36c3abfa` | 11-12 | Leave request details popup uses the shared Modal |
| `79987b44` | 11-13 | Training course: "+ New Assessment" opens the Assessments create form |
| `64673c9d` | 11-16 | Branch Admin: own-branch data only, keeps `settings.edit` and its screens; branch-scoped manager/HR dropdowns; blank branch = no access |
| `366d15db` → `34316209` | 11-16 | Branch Admin dashboard: briefly switched to the HR dashboard, then reverted to the Admin dashboard with every card limited to its own branch |
| `2cd26b8d` | 11-16 | Action Queue on the Branch Admin dashboard (own-branch counts) |
| `06567132` | 11-19 | Org chart: no left-side clipping on smaller screens / browser zoom; My Profile documents open in an in-app preview (the eye button opened `api.royalhrms.com/...` in a new tab, which has no login cookie → 401) |
| `4406a8b3` | 11-23 | Attendance: punch endpoint accepts `source` = `web`, `mobile`, `voice` only (`manual`/`biometric` refused, 422) |
| `2f5f0b64` | 11-23 | Attendance: **mobile punches now require face verification** (no source-based exemption) |

**`4406a8b3` and `2f5f0b64` deployed to production on 2026-11-23** (reported
by the team). Mobile clock-in/out is refused until the updated mobile app is
released. All changes are backend restart only
(`royalhrms_backend`) except `06567132` (frontend build + restart) and the
Training module (migration).

## Pink Leave shown to men — data clean-up (applied on server)
-   `cleanup_gender_ineligible_leave_balances` (TenantCommand, dry run by
    default, `--apply` to delete; skips rows with used days, credit history,
    requests or no gender on the profile).
-   Removed: RIS 19 + 7 wrong-gender balances, DEMO2026 3.
-   **2 balances with credit history were left for HR to reverse manually.**

## Nginx header size
-   `400 Request Header Or Cookie Too Large` on royalhrms.com fixed with
    `large_client_header_buffers 4 32k;` (applied by the server owner).
    Confirm which site file holds it before the next Nginx change.

## Branch Admin rules (agreed with the client)
-   Branch Admin **must keep `settings.edit`** and every screen it had. Only
    the data is limited to its own branch (`core.permissions.is_branch_restricted`,
    `can_edit_settings`; `has_perm(user, 'settings.edit')` is False for
    `can_manage_branch` roles so it no longer means "sees every branch").
-   A Branch Admin with a blank branch sees nobody.

## RIS: Training & Learning not visible
-   `training` is not in RIS `enabled_modules` and RIS has no plan assigned.
    Decision: **do not enable it and do not assign a plan** for now.

## Attendance deletions on request (test punches)
| Date | Company | Employee ID | Deleted | Backup |
|---|---|---|---|---|
| 11-20 | DEMO2026 | `DE0211VK` (zero, not letter O) | 2 punches, 1 daily record (11-20) | **none** — a second run overwrote it with an empty file |
| 11-23 10:56 | RIS | `RISP2309P` | 2 punches, 1 record (11-23) | `/tmp/attendance_backup_RIS_RISP2309P_2026-11-23_20261123_105607.json` |
| 11-23 11:05 | RIS | `RISP2309P` | 2 punches, 1 record (11-23) | `/tmp/attendance_backup_RIS_RISP2309P_2026-11-23_20261123_110505.json` |

-   Script `/tmp/del_att_day.py` (env `CODE`, `EMP`, optional `DAY`,
    `APPLY=1`): one date only, dry run by default, timestamped backup, no
    backup or delete when there is nothing to delete. Deletes only
    `AttendancePunch` and `AttendanceRecord` for that employee and date.
-   **Delete the `/tmp` script and backups once confirmed** (personal data).
-   The `royalhrms` Linux user is **not in sudoers** — run app commands
    directly as `royalhrms`; restarts need root.

## Face verification bypass (investigated and fixed 2026-11-23)
-   **Root cause:** `FaceVerificationService.verify_for_punch` only checked
    `web` and `voice`; `source` came from the client. Mobile sent
    `source=mobile` and no face data, so **any face (or none) was accepted**,
    including one person on another employee's account (reproduced on RIS).
    A browser user could do the same by posting `source=mobile`.
-   Production data, last 90 days: RIS web 2386, voice 68, **mobile 120 (all
    unverified)**, manual 36 (all HR-created); DEMO2026 web 56, voice 24,
    **mobile 12 (unverified)**; no `manual`/`biometric` punch sent through the
    API in any company. Other companies: no punches.
-   Separate finding: web rejections for `RISP2309P` on 11-23 had distances
    0.63–0.69 versus 0.27–0.40 for the employee's genuine web matches (10-27 → 11-07),
    same registration and same code — a different face in front of the camera.
-   **Fix:** `4406a8b3` + `2f5f0b64`. Every self-service punch (web, voice,
    mobile; IN and OUT) needs a matching face when the company's Face ID
    toggle is on; no face → 400, wrong face → 403 and no punch saved. HR
    manual punches are unaffected (created server-side by
    `services_hr_corrections` / `services_invalid_punch`).
-   **Impact:** mobile clock-in/out is refused until the app sends a
    face-api.js 0.22.2 descriptor (tinyFaceDetector 224/0.5, faceLandmark68Net,
    faceRecognitionNet, 128 floats) plus `liveness_passed`, `liveness_score`
    and a new `capture_session_id` per capture. Staff use web meanwhile. A
    prompt for the mobile team's Claude Code was handed over.
-   **Rollback:** `git revert` the two commits, pull, restart
    `royalhrms_backend` (mobile then works again without a face check).
-   Still open: descriptor and liveness are computed on the device (a crafted
    client could submit a forged descriptor); `face_verified` is not shown to
    HR anywhere; `get_client_ip` trusts the first `X-Forwarded-For` entry.

## Authentication / company routing facts (from code review)
-   The company schema is taken **only** from the `royal_access_token` cookie
    (`apps/tenants/middleware.py`). A request with only `Authorization:
    Bearer` runs on the public schema, the user lookup fails and the auth
    class swallows it → 401. The mobile app must therefore send the cookie.

## Live configuration seen 2026-11-20 (read-only)
-   `backend/.env`: `DEBUG=False`, `ALLOWED_HOSTS=api.royalhrms.com,127.0.0.1,localhost`,
    CORS `https://royalhrms.com`, `https://www.royalhrms.com`, CSRF the same
    plus `https://api.royalhrms.com`; database on localhost, **Redis DB 2**.
-   Every readable Nginx site sets `X-Forwarded-Proto $scheme`.
-   `backend/logs/`: `errors.log` about 4.6 MB plus 4 rotated files of 5 MB,
    `voice_commands.log` about 1.4 MB, `auth.log` empty.
-   Nginx also has `risone.2.25.73.246.sslip.io` and
    `api.risone.2.25.73.246.sslip.io` (purpose not confirmed) and a
    `careerbuddy4u-stage` site that `royalhrms` cannot read.

## Staging (not built)
-   **No Royal HRMS staging exists.** Pre-staging and staging verification
    reports are kept outside the repo
    (`D:\RoyalHrms-Production\Staging-1-Pre-Staging-Report.md`,
    `Staging-2-Verification-Report.md`).
-   Key requirements: separate database and DB user, a Redis DB other than 2
    (Celery beat runs leave resets, payroll reminders and birthday emails),
    separate Cloudinary, test SMTP (SMTP settings live in the database per
    company), new `SECRET_KEY` / `FIELD_ENCRYPTION_KEY` / `FIELD_INDEX_HMAC_KEY`,
    `DEBUG=False`, a valid certificate before first use (production HSTS
    covers subdomains).

## Client code handover
-   Clean copy (no git history) pushed to the client's repository
    `Royal-HRMS-Web`, branch `release/v1.0` (an earlier `client-handover`
    branch was to be deleted). Excluded: this file, `frontend/TEAMCONTEXT.md`,
    `frontend/CLAUDE.md`, `frontend/AGENTS.md`, `gen_hyderabad_test_data.py`,
    `seed_dummy_onboarding.py`. Tests were kept.
-   The client copy does **not** contain `06567132`, `4406a8b3` or
    `2f5f0b64`; copy those files into `Royal-HRMS-client` and push if the
    client should have them. A `.env.example` with placeholders is still
    missing.

## Test suite notes
-   Existing failures that also occur on the code before these changes:
    `tests_face_verification` older classes (work-from-home punches now need
    an approved WFH request, so they never reach the face check), `tests` (4),
    `tests_punch_location_geocoding` (5 errors), `tests_uk_office_location_label`
    (11), `tests_uk_shift_geofence` (13); `test_returns_latest_request_when_several_exist`
    is order-dependent (flaky). These suites do not currently test what they
    claim and need a separate clean-up.

## Open items
-   Mobile app: code and 22 new tests done by the mobile team (Info.plist
    camera permission, friendly lookup errors); still to do: move
    `lib/debug/*` demo files out of `lib/`, camera-denied wording, real-device
    tests on DEMO2026, then release. Show `face_verified` to HR.
-   Delete `/tmp/del_att_day.py` and the `/tmp/attendance_backup_*` files.
-   2 Pink Leave balances with credit history for HR to reverse.
-   Purpose of the `risone` sslip hostnames; staging decision.
-   Fix the broken attendance test suites listed above.

---

# 38. Application changes and operations log (2026-11-23 → 2026-12-01)

Production support since §37. Secrets, passwords and personal data are not
recorded here; employees are referred to by employee ID only.

## Commits (branch `production`)
| Commit | Date | Change |
|---|---|---|
| `1350f836` | 11-23 | Tests: 6 stale attendance/voice tests fixed |
| `eca4de18` | 11-28 | Payroll: Update CTC starts from the employee's saved salary amounts (Salary Setup prefill) |
| `3f9bcd11` | 12-01 | **One combined commit**: Payroll approval rules + branch isolation, **Projects & Timesheets**, **Performance / Appraisals**, context-doc edits (details below) |
| `419b148a` | 12-01 | Payroll: Branch Admin manages own branch's approval rule and reassignments; employee pickers send the user id (was the employee code → 404) |
| `3b0ae915` | 12-01 | Payroll: Branch Admin sees their branch fixed in the rule dialog; test for one person as L1 and L2 |
| `aee9564b` | 12-01 | Payroll: no L2 button when the company is L1-only or the cycle is already approved |
| `33f78cb1` | 12-01 | Payroll: Attendance Approval **history with pagination**; follow-ups of the above |

**Deployed** (payroll approval screens in use on production since 12-01).
Confirm all migrations below show `[X]` on the server.

## Migrations in this period
`tenants 0017` (module choices), `hrms 0035–0037` (projects, project
permissions, timesheet attendance checks), `performance 0001–0003`,
`payroll 0022` (approval rules, payroll access scopes, cycle approval
snapshot, approval-row fields). All additive; no data changed. New
permissions (`projects.*`, `timesheets.approve`, performance) are seeded but
**not granted to any role**.

New Celery beat task `performance-daily` (08:10 IST) — `royalhrms_celery_beat`
must be restarted after deploying `3f9bcd11`.

## Payroll — attendance approval and branch isolation
-   **Settings → Approval Rules → Payroll Attendance Approval**: company
    default rule + optional per-branch rules. L1 = reporting manager / role /
    specific employee, condition all or any one; L2 = Branch Admin / role /
    specific employee. The same person may be L1 and L2. Approval rights do
    not need payroll permissions and grant nothing else.
-   A cycle copies the rule when it is **created**; later rule changes never
    touch existing cycles. Cycles created with no rule keep the original
    workflow (every manager-role user in the branch must approve; payroll.edit
    holders give L2). To move a pending cycle to a new rule: cancel it (no
    payslips yet) and run payroll again.
-   Whether L2 is needed still comes from **Payroll Settings → Approval
    levels** (L1 only / L1 + L2); with L1 only the rule's L2 is skipped.
-   Employees with no reporting manager are reviewed at L2; an inactive or
    missing approver blocks the stage until an administrator **reassigns** it
    (reason required, audit `payroll_approver_reassigned`). No administrator
    bypass of L1/L2.
-   **Payroll Branch Access** (per user): own branch (default) / selected
    branches / all branches. System Admin only. Widens payroll only — no
    approval rights, no other module or employee data.
-   **Who manages what**: System Admin — everything. Branch Admin whose role
    holds `settings.edit` — only their own branch's rule (company default is
    read-only for them) and reassignment on their own branch's cycles; never
    payroll branch access.
-   **Branch isolation fixes** (backend): attendance-approval summary and
    daily drill-down limited to the cycle's branch; approve, payslip edit,
    dispatch, expense/referral summaries, payslips, queries, analytics, salary
    transfer and ECR/ESIC all check the user's payroll branch access.
    ECR/ESIC previously refused a Branch Admin's **own** branch (compared a
    non-existent `branch_id`) and allowed company-wide cycles — fixed.
-   **Duplicate payroll prevention**: a branch cycle cannot overlap a
    company-wide cycle and vice versa; processing skips employees already paid
    in another active cycle for an overlapping period.
-   **Attendance lock** after a paid/closed cycle now applies only to that
    cycle's branch (or a company-wide cycle).
-   **Multi-branch processing**: Branch Payroll Status → select branches →
    Process selected; shows which branches are ready, processes only fully
    approved ones after confirmation.
-   **Approvals → Attendance Approval**: approval history (newest first,
    10 per page); past cycles open read-only.

## Projects & Timesheets / Performance (in `3f9bcd11`)
-   Both are SaaS modules, **off for every company** until enabled in Platform
    Admin (`projects`; `performance`, `appraisal`).
-   Projects: project IDs with a company-wide suffix sequence, member
    assignment with dates, daily timesheets (draft / submit / approve / reject
    / return, HR reopen), attendance cross-check with tolerance and
    justification, shift-specific break, overnight shifts, audit history.

## Production support (no code change)
-   RIS company: salary structure "Bonus 8.33%" had no components → salary
    import failed; components added in the UI, Basic/HRA set to fixed by a
    server script (dry run, then `APPLY=1`). 5 auto-created back-dated salary
    revisions (no payslips) found by a read-only check; a retire script was
    provided.
-   DEMO2026: script provided to remove one day's attendance for DEM00028.
-   RIS company address checked read-only from the server shell.

## Behaviour notes for support
-   Payroll list names a cycle by its **start** month, Run Payroll by the
    **end** month (start day 25 → "July 2026" in the list = "August" in Run
    Payroll). "A payroll cycle already exists…" after cancelling usually means
    the other-named cycle is still active.
-   A Branch Admin without `settings.edit` does not see the payroll cards in
    Approval Rules.

## Test results (local, before push)
Payroll + attendance regression 202/202; payroll tests 24/24 (incl. 17 new
branch / rule / scope / history tests); Performance + Projects + SaaS
133/133; frontend tsc + eslint clean, vitest 447/447. Known pre-existing:
attendance geofence suites need the `WH-UK` seed (fail on a kept test DB);
`test_returns_latest_request_when_several_exist` flaky (see §37).

## Rollback
Restore the pre-deploy `pg_dump` and redeploy `eca4de18`. Migration rollback
(`payroll 0021`, `hrms 0034`, `performance zero`, `tenants 0016`) is possible
but `performance zero` drops performance data.

## Open items
-   Confirm on the server: `showmigrations tenants hrms performance payroll`
    all `[X]`, and `royalhrms_celery_beat` restarted (performance-daily).
-   Confirm whether the RIS revision-retire script and the DEMO2026
    attendance script were run.
-   Grant `projects.*` / `timesheets.approve` / performance permissions to
    roles and enable the modules per company when the client is ready.
-   Optional: same month label in the payroll list and Run Payroll.
-   Optional (not built): "apply current approval rule" to a pending cycle.

---

# 39. Application changes log (2026-12-01 → 2026-12-02)

Continues §38. No migrations, no new packages, no production data changed.
Secrets and personal data are not recorded; employees by employee ID only.

## Commits (branch `production`)
| Commit | Change |
|---|---|
| `15d2fdac` | Attendance: users given extra branches in Payroll Branch Access may **view** those branches' attendance (Team Day View, record drawer, CSV export); "All Branches" = own + given branches; the summary cards follow the branch filter |
| `ebe17495` | Payroll Branch Access card opened to Branch Admins with `settings.edit` (incl. their own access) — **reverted in `1357ddc9`** (security) |
| `70fd1afa` | Attendance export: the single-employee search also finds employees of the given branches; test fix for duplicate-payroll prevention (`tests_late_justification`) |
| `1357ddc9` | Payroll: salary warnings and change detection, effective-date correction, Payroll Register export, branch-access hardening, LOP ESI fix (details below) |

**Deploy:** pull, `npm run build`, restart `royalhrms_backend` and `royalhrms_frontend`.
No migration, no Celery restart.

## Attendance (15d2fdac, 70fd1afa)
-   Only for a user with `payroll.view`/`payroll.edit` **and** extra branches in
    Payroll Branch Access. View only: edit, import, approve stay own-branch.
    Covered: Team Day View, record detail, CSV export (incl. employee search).
    Not covered: Employee Month View, OT, Invalid Punches, Un-punches, Late
    Justifications, Weekly Off, Shift Assignment.
-   Open decision: keep this view-only access or remove it (raised 12-02, not
    answered).

## Payroll (1357ddc9)
**Payroll Branch Access**
-   Set / changed / removed by **System Admin only** (`is_company_admin`). A
    Branch Admin, even with `settings.edit`, can't grant it or widen their own.
    Existing assignments were kept (any self-grants made while `ebe17495` was
    live remain — review the list, audit action `payroll_access_scope_changed`).
-   Salary work follows it: Assign CTC, salary history / list, eligibility
    edit, effective-date correction, adjustments, salary and structure-assignment
    imports cover the own branch + given branches (`payroll.edit` still needed).
    Salary Setup lists those employees via `GET /payroll/employee-salary/?scope=employees`.
    Employees, Leave and other modules are not widened.

**Salary missing / changed during a payroll run** (Earnings step)
-   Persistent warnings (from `GET /payroll/cycles/<id>/eligible-employees/` →
    `salary_issues`, open cycles only): *not assigned*, *effective after the
    cycle end*, *no salary structure*, *assigned – Recompute to include*,
    *salary changed since the last computation – Recompute*. Each clears only
    when a Recompute includes / updates the payslip.
-   Root cause of the client issue: payroll uses the revision in force on the
    **cycle end date**; Salary Setup defaults Effective From to today, so a
    salary saved after the period ended was correctly not used. Defaults and
    rules unchanged.
-   Change detection (no migration): payslip CTC / structure vs the revision in
    force, and the cycle's last `payroll_cycle_processed` audit time vs the
    revision's `updated_at` (new revision, date correction, eligibility edit)
    and — for older revisions without component copies — the shared
    structure's components. Not flagged: salary switched off after computation.

**Effective-date correction** (Salary Setup and Employees → Salary tab →
*Correct date*; `PATCH /payroll/employee-salary/<id>/` with `effective_from`,
`reason`)
-   Re-dates the revision in place (amounts, components unchanged). Refused when:
    no reason; same date; before date of joining; another revision between the
    old and new date; the revision was already used in any payslip; the change
    reaches finalised payroll (published / paid / closed). Audit action
    `salary_effective_date_corrected` (old date, new date, reason, user, time).
-   Back-dated revisions and arrears remain unsupported.

**Payroll Register (Excel)** — `GET /payroll/cycles/<id>/register/`; buttons on
the payroll run page and Payroll → Reports
-   One cycle per file, from Payslips Generated / Published / Paid / Closed
    (same access check as ECR: `payroll.view`/`edit` + cycle in the user's
    payroll branches; company-wide cycles need "All branches").
-   Saved payslips only (no recalculation). Columns: employee details + "Employee
    Details Source", working / LOP / paid days, CTC, Basic, HRA, Special, one
    column per other earning component, bonus, reimbursements, additions,
    gross; LOP, PF, ESI, PT, LWF, one column per deduction component, other
    deductions, total; net payable; employer PF / ESI / LWF (not deducted);
    payslip status. Header: company, branch, period, status ("NOT FINAL" before
    publishing), generated time and user. Grand total row, filters, frozen panes.
-   No bank, UAN or ESIC numbers; no Overtime or TDS (not calculated by payroll).
    Text cells are formula-injection safe. Audit action `payroll_register_downloaded`.
-   File: `Payroll_Register_<Branch>_<ddMonYYYY>_to_<ddMonYYYY>.xlsx`.

**Older payslips without saved employee details** (processed before payroll
`0021`)
-   Branch of a branch run = the run's branch; department / designation (and the
    branch of a company-wide run) are current details, flagged: register column
    "Current (not recorded at payroll time)" + header note; payslip API
    `identity_is_current`; note on HR payslip page and My Payslips. Nothing
    backfilled.

**LOP edit on a draft payslip** (Reimbursements & Bonuses step)
-   Employee ESI share now uses the ESI settings of the state the payslip was
    computed for (run's branch → branch saved on the payslip → current branch).
    Missing settings → clear error, nothing saved (was: ESI silently ₹0).
    PF, PT, LWF and employer ESI unchanged; non-draft payslips still refused.

## Decisions recorded
-   Salary component backfill (`backfill_salary_components`): **not to be run**
    on production without a separate impact analysis and approval.
-   Payroll Branch Access: System Admin only.
-   Back-dated revisions / arrears, consolidated multi-cycle exports, Overtime and
    TDS: out of scope.

## Test results (local)
Payroll + attendance 559 tests: 530 OK; 29 errors only in the UK-shift /
geofence suites (`WH-UK` seed missing on a kept test DB) — those 3 files 65/65 OK
on a fresh test DB. New / changed payroll tests 28/28. Frontend tsc + eslint
clean, vitest 447/447 (one file needs `jsdom`, not installed locally).
`makemigrations --check`: no changes.

## Open items
-   System Admin: review Payroll Branch Access entries made by Branch Admins
    while `ebe17495` was live.
-   Decide: keep or remove view-only attendance for Payroll Branch Access branches.
-   Production check (read-only), payslips without saved employee details:
    `EmployeePayslip.objects.filter(identity_snapshot={}).count()`.
-   Production check (read-only), revisions without component copies:
    `tenant_command backfill_salary_components --schema=<schema>` (dry run only).
-   Optional: same month label in the payroll list and Run Payroll (§38).

# 40. Application changes and operations log (2026-12-02 → 2026-12-21)

Continues §39. Compiled 2026-12-21 from git (branch `production`, source of truth
for code) and the two working chats of this period. "Confirmed" = server output was
seen; "not confirmed" = commands were given but no output was pasted — check with
`showmigrations` before relying on it. Secrets and `.env` secret values are not
recorded; employees by employee ID only, candidates not named.

## Commits (branch `production`, in order)
| Commit | Date | Change | Migrations / packages |
|---|---|---|---|
| `3db7a52c` | 12-03 | Payroll salary import: keeps a higher client Annual CTC (note shown), rejects a lower one; Assign CTC refuses a lower CTC; Salary Setup branch filter, server-side counts, 50 per page; §39 of this file | — |
| `e96d6f71` | 12-03 | Searchable people picker (`GET /payroll/approval-rules/people/`) for approval rules L1/L2, Payroll Branch Access, Reassign — no 50-employee cap | — |
| `753dd90d` | 12-07 | New-company onboarding copies GSTIN and address into Company Info (no backfill) | — |
| `916622df` | 12-07 | Payroll per branch: Salary Days Basis (working / calendar / fixed 30) and "Deduct LOP" switch (on); leave LOP, joining/last-day proration and final-month pay only from `lop_rules_from` (empty by default); missing/incomplete attendance warnings | payroll `0023` |
| `acead290` | 12-09 | Announcements: end date / "Show on Dashboard Until", per-user dismiss, "Expired" badge. Payroll attendance-gap gate (blocks the run; HR/Admin override with mandatory reason, audited); attendance/leave/WFH locked from Payslips Published | announcements `0003` |
| `e8651f85` | 12-11 | Payroll automation (automatic cycles + auto close, per company, off by default; private server-side payslip PDF; pending-request gate); training clock-in block (opt-in per course); Projects: assign only Active projects, delete unused projects (audited); MinIO storage for training videos; automatic late clock-in approval requests (approver → Branch Admin fallback, in-app only) | payroll `0024`, training `0004`, `0005`; **boto3 1.44.23** |
| `adacd4d1` `c3d8ac4a` `139b231f` `3e4026a7` | 12-11 | In-app confirmation dialogs instead of browser pop-ups (Projects, Training, Assessments, My Learning); token refresh on onboarding assessments; searchable assessment picker with eligibility reasons; assessment delete refused when it has results / course / attempts / is an active default | — |
| `d2e42608` | 12-12 | HLS streaming for MinIO training videos (flags, off by default), ffprobe duration, Retry, `convert_training_videos_hls` command | training `0006`; **hls.js** |
| `fb3ffc4a` | 12-12 | package-lock: restore vitest's optional `yaml` entry (npm ci on the server's npm 10) | — |
| `86b3d5ca` | 12-14 | Email template categories (add / rename / delete; read-only for `settings.view`) | — |
| `524a3738` | 12-14 | Optimized fast-start H.264 MP4 (≤1080p) is the primary training playback; HLS optional via `TRAINING_VIDEO_OUTPUT` | training `0007` |
| `5b34ea6f` | 12-14 | Training Assign tab: existing assignments shown locked with status; new vs already-assigned preview | — |
| `aa997bd1` | 12-14 | Email Templates list returns all templates (was cut at 20) | — |
| `f0868d27` | 12-15 | Appraisals guided New Template / New Cycle, safe delete of scales and templates; Recruitment Phase 1 status checks, Send/Resend Login fixes | — |
| `f7191553` `131b1aa9` | 12-15 | Onboarding fields; onboarding portal required markers, document/PAN check, Face ID fail-safe, progress, draft save, fresher rule | — |
| `ae5f911c` | 12-15 | Onboarding approval gate on all APIs, approval status fixes, Alternative Email field, Employee Details statutory fixes | accounts `0104`, `0105` |
| `d4cccb45` | 12-16 | Experience records, employee Excel export, alternate email, `employees.view_all` scope (granted only to roles whose branchless users already had company-wide access); onboarding approval keeps its own scope | accounts `0106`, `0107` (backfill), `0108` |
| `eb648b8b` | 12-16 | Interview Done / Selected blocked before the interview has taken place | — |
| `ce9d81d8` | 12-16 | Interview rounds, Schedule Next Interview, Reopen / Reapply, duplicate-email privacy | recruitment `0015` |
| `3b6fe97f` | 12-16 | Onboarding emails always carry a working portal link (`FRONTEND_URL/login?company_code=` fallback; optional Portal URL in Company Info) | accounts `0109` |
| `fad67ea2` | 12-16 | Nominee Details in onboarding and employee profile | accounts `0110` |
| `def3df44` | 12-17 | Payroll-days override (manual / Excel, reason, audit); component-wise earned salary; reconciled totals; negative-net block | payroll `0025` |
| `bca87e8f` | 12-17 | "Scheduled working days" salary basis; Performance Allowance (PA) component role; Total PF column | payroll `0026` |
| `e644a8f2` | 12-18 | PF on Monthly (default) or Earned wages + PF rounding; branch-wise PA withholding / release ledger (off by default) | payroll `0027` |
| `7b55f118` | 12-18 | Separation Phase 1: employment end, access cut-off, Termination / Absconding, `separation_backlog_report`, new permission `separation.terminate` (not assigned) | accounts `0111`, hrms `0038` |
| `04c8b467` | 12-18 | Employment type Full-time / Part-time with effective-dated history, shift-based Part-time attendance, leave eligibility by employment type | accounts `0112` |
| `f836206e` `de30774b` | 12-18 | Assigned shift shown on My Attendance, Employee Profile and My Profile | — |
| `8441f30b` `cb330bf6` | 12-18 | Pre-Payroll Reminder (company-wide, off by default), Send Payroll Reminder button, "Send test email to me" | payroll `0028` |
| `cc4fccd5` | 12-18 | Recruitment: public application forms, shareable links and QR codes (`/apply/<company>/<token>/`, rate limit 20/hour) | recruitment `0016`, notifications `0011`; **qrcode, @types/qrcode** |
| `f4bbdbe7` | 12-18 | package-lock: restore vitest's `yaml` entry again (after qrcode was added) | — |
| `6a1e1741` | 12-18 | Interview Scheduled only through the interview form (status API refuses it without a date); no going back to Pending/Screening once scheduled; Branch Admins manage their own application forms | — |
| `b0d1f7d7` | 12-18 | Permission label: `separation.terminate` shown as "Initiate Employee Termination" | — |
| `df9cb0a3` | 12-18 | Interviewer emails: invitation / updated details / cancellation (Reject, Reopen) / reassignment; candidate cancellation email; queued after commit, duplicate-safe | recruitment `0017` (3 email templates) |
| `8d4e99be` | 12-18 | Application Forms moved to Settings → Modules (route `/dashboard/settings/application-forms`, needs `recruitment.view`); Interview List → Application Links manages links only | — |
| `32154b3b` `59e428da` | 12-18 | Application forms: Multi-select field type, shown as a dropdown with checkboxes | — |

**New packages:** backend `boto3`; frontend `hls.js`, `qrcode`, `@types/qrcode`.
After a package change the server needs `pip install -r requirements.txt` /
`npm ci`. Lockfile rule: if `npm ci` fails with "Missing: yaml … from lock file",
the local npm 11 dropped vitest's optional `yaml` entry — restore it (see
`fb3ffc4a`, `f4bbdbe7`), never run `npm install` on the server.

## Migrations in this period
announcements `0003`; payroll `0023`–`0028`; training `0004`–`0007`;
accounts `0104`–`0112`; hrms `0038`; recruitment `0015`–`0017`;
notifications `0011`. All are additive (new fields/tables, seeds of
templates/permissions, `0107` experience backfill).

Confirmed on the server: training `0003`–`0007`; payroll `0024`, `0025`,
`0027`; accounts `0111` + hrms `0038` (tenant_ris); recruitment `0017` templates
active in all 7 tenants (implies `0015`, `0016`). Not confirmed by output (check
with `.venv/bin/python manage.py showmigrations <app>`): payroll `0023`, `0026`,
`0028`; announcements `0003`; accounts `0104`–`0110`, `0112`; notifications `0011`.

## New server configuration
**`.env` keys added (values not recorded here)** — training video storage:
`TRAINING_VIDEO_STORAGE` (`cloudinary` default / `minio`), `TRAINING_MINIO_VIDEO_MAX_MB`
(500), `MINIO_ENDPOINT_URL`, `MINIO_PUBLIC_URL`, `MINIO_TRAINING_BUCKET`,
`MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`, `MINIO_REGION`, `MINIO_SIGNED_URL_TTL_SECONDS`
(1800); conversion: `TRAINING_HLS_CONVERT`, `TRAINING_HLS_PLAYBACK` (both default
off), `TRAINING_VIDEO_OUTPUT` (`mp4` default / `hls`), `TRAINING_HLS_QUEUE`
(`training_video`), `FFMPEG_BIN`, `FFPROBE_BIN`, `TRAINING_HLS_FFMPEG_THREADS`,
`TRAINING_HLS_NICE`, `TRAINING_HLS_TMP_DIR`, `TRAINING_HLS_MIN_FREE_MB`,
`TRAINING_HLS_MAX_ATTEMPTS`; separation: `AUTO_SEPARATION_ALLOWED` (default off).

**Live state seen:** `TRAINING_VIDEO_STORAGE=minio` (since 12-11, backup
`.env.bak-2026-12-11-1011`), `TRAINING_HLS_PLAYBACK=True`, `TRAINING_VIDEO_OUTPUT`
not set (= mp4). `TRAINING_HLS_CONVERT` was set to True on 12-14 (backup
`.env.bak-2026-12-14-hlsconvert`), but the restart afterwards was not confirmed and
a later check in the other chat still read False — **verify the live value**.
`AUTO_SEPARATION_ALLOWED` is False. `FRONTEND_URL=https://royalhrms.com`.

**MinIO:** on 127.0.0.1:9000 (API) / 9001 (console); bucket check "bucket OK";
uploaded training videos only, under `<tenant schema>/training/videos/`; everything
else stays on Cloudinary. Incomplete-multipart cleanup after 1 day was approved but
the `mc ilm` rule was **not** applied.

**Supervisor (all in `/etc/supervisor/conf.d/royalhrms.conf`)** — full RoyalHRMS
program list now:

| Program | Purpose | Logs (`/var/log/royalhrms/`) |
|---|---|---|
| `royalhrms_backend` | Daphne, 127.0.0.1:8001 | `backend.{out,err}.log` |
| `royalhrms_frontend` | Next.js | `frontend.{out,err}.log` |
| `royalhrms_celery_worker` | default queue | `celery_worker.{out,err}.log` |
| `royalhrms_celery_beat` | scheduler | `celery_beat.{out,err}.log` |
| `royalhrms_celery_video` (new) | `nice -n 19 … celery -Q training_video --concurrency=1`, `ROYALHRMS_VIDEO_WORKER=1`, `stopwaitsecs=3600` | `celery_video.{out,err}.log` |
| `royalhrms_upload` (new) | Gunicorn 127.0.0.1:8015, 2 sync workers, timeout 900 — training-material uploads | `upload.{out,err}.log` |

Nginx sends the training-material upload endpoint to 8015 with a 520 MB body
limit and 900 s timeout (as stated by the user; config not pasted). Port 8003
belongs to CareerBuddy. FFmpeg 6.1.1 installed; ~148 GB free (12-14). Restart
RoyalHRMS programs by name — **never `supervisorctl restart all`** (other
applications run on this server).

**New Celery beat jobs** (`config/settings.py`; need `royalhrms_celery_beat` restart):
| Job | Schedule (IST) | Effect |
|---|---|---|
| `process-due-separations` | daily 00:05 | separates employees past their approved last working day — does nothing while `AUTO_SEPARATION_ALLOWED` is off |
| `create-scheduled-payroll-cycles` | daily 00:45 | automatic payroll cycles (companies that turned it on) |
| `close-scheduled-payroll-cycles` | hourly :20 | closes Paid cycles after the payslip query window |
| `send-prepayroll-reminders` | every 15 min | Pre-Payroll Reminder (off by default) |
| `training-hls-recover` | every 10 min | re-queues lost video conversions (only with `TRAINING_HLS_CONVERT` on) |

Throttle added: `public_application` 20/hour.

## Production operations (confirmed by output unless stated)
-   **12-03** tenant_ris: `appraisal`, `performance`, `projects` added to
    `enabled_modules` directly (no plan assigned — RIS has none). User reported
    done; no output pasted.
-   **12-07** tenant_ris: two login emails changed (System Admin account and
    Branch Admin RISP2309P) with `/home/royalhrms/update_employee_emails.py`;
    passwords unchanged; DB backup first
    (`/home/royalhrms/backup_before_email_change_20261207_092808.dump`). 13 other
    employees waiting for new addresses.
-   **12-11** deploy of `e8651f85` (+ `139b231f`, `3e4026a7`): `git pull` was
    blocked by edits made directly on the server (MaterialsEditor.tsx,
    trainingComponents.test.tsx, my-learning page) — backed up to
    `/home/royalhrms/server-edits-<timestamp>` and reset; tree clean since 12-14.
    MinIO switched on (above); `royalhrms_upload` running. Before this the user
    restore-tested a fresh DB backup (7 tenant schemas); daily PostgreSQL backups
    run at 02:00 IST; Supervisor, Nginx and `.env` configs were backed up.
-   **12-11** tenant_ris: 5 assessments × 10 questions imported (70 % pass,
    2 attempts, no time limit; "VERIFY PASSED"); import script was a one-off in
    `/tmp/assessment_import`, not committed.
-   **12-11** read-only: tenant_ris attendance settings 09:30–18:30, 10-min grace,
    45-min break, full day 8 h, every 4 late marks → half-day LOP; attendance
    correction rule = Branch Admin for L1 and L2. A missing late request for
    RISM1112G was a clock-in before the deploy, not a bug.
-   **12-12** tenant_ris: new role `cmd` ("Chairman & Managing Director (CMD)"),
    copy of COO's 41 permissions, assigned to RISR0105R via shell; audit entries
    written.
-   **12-12** HLS deploy: first `npm ci` failed on the lockfile → `fb3ffc4a`, then
    build OK; training `0006` applied.
-   **12-14** deploys of `86b3d5ca` and `524a3738` (training `0007`), all six
    programs restarted. Video conversions in tenant_ris (originals kept, progress
    rows untouched): Skill Up (`--reconvert`, 110.7 MB → 11.2 MB; its HLS copy
    ~49.5 MB kept), Code of Conduct, POSH, Security Policies, Do's & Don'ts (rerun
    under `nohup` after an SSH drop). The proposed `TRAINING_VIDEO_OUTPUT=hls` was
    not applied.
-   **12-16** read-only: `portal_url` empty in all 7 tenants; `portal_invite`
    active everywhere.
-   **12-17** deploy of `def3df44` (payroll `0024`, `0025`), backend, frontend,
    worker, beat restarted. `bca87e8f`: frontend build seen; restarts first failed
    because of wrong program names (`royalhrms-backend`, `royalhrms:*`).
-   **12-17** read-only payroll review tenant_ris: Hyderabad had no branch config
    and no Telangana statutory config; Surat config edited three times on 12-17 by
    a Branch Admin (employer PF 12 % → 13 %); Hyderabad November cycle at
    payslips_generated (32 payslips), not transferred, untouched. tenant_ris
    casual and menstrual leave (and tenant_demo2026 menstrual, maternity) are
    restricted to Full-time.
-   **12-18** deploy of `e644a8f2`: payroll `0027` in tenant_ris; existing cycles
    unchanged. HR configured through the UI: `lop_rules_from` = 2026-11-01;
    Hyderabad scheduled working days, LOP on, component-wise, round up, PF on
    monthly wages, PA withholding off; Surat calendar days, LOP on, component-wise,
    **PA withholding on by mistake** (user said corrected; not re-checked); a
    Telangana statutory config (ESI on, PT off, LWF off; screenshot only).
-   **12-18** separation migrations applied in tenant_ris; no role holds
    `separation.terminate`. One Surat employee's last working day moved from
    30 Oct to 21 Dec (reactivation seen only on a screenshot).
-   **12-18** recruitment deploys: recruitment `0017` templates active in all 7
    tenants; backend, frontend, worker, beat restarted. Application forms exist
    only in tenant_demo2026 (2 forms, 2 links); tenant_nexa001 has Recruitment
    disabled. One tenant_demo2026 candidate is at Interview Scheduled with no
    interview date — HR to correct via Edit (no automatic change).
-   Deploys not confirmed by output: `e96d6f71`, `753dd90d`, `916622df`,
    `aa997bd1`, `5b34ea6f`, `f0868d27`, `131b1aa9`, `ae5f911c`, `d4cccb45`,
    `eb648b8b`, `3b6fe97f`, `fad67ea2`, `04c8b467`, `8441f30b`, `cb330bf6`,
    `8d4e99be`, `32154b3b`, `59e428da` (the user saw several of these working).

## Problems hit and how to avoid them
-   `royalhrms` has no sudo: run `manage.py`, `git`, `npm` as royalhrms; only
    `supervisorctl` as root. Root `git` gives "dubious ownership". A script once ran
    `manage.py` as root — check for root-owned files under the app directory.
-   No `python` or `venv/` on the server: use `backend/.venv/bin/python`.
-   `tenant_command --schema=` takes the full schema name (`tenant_ris`, not `ris`).
-   Program names use underscores (`royalhrms_backend`, …); placeholders such as
    `<VENV>` must not be pasted literally.
-   Don't edit files on the server — they block `git pull`.
-   Long one-off jobs (video conversion) must run under `nohup`/`screen`.
-   Training video buffering for far-away viewers came from ~315 ms round trip;
    optimized MP4 fixed it for the user. TCP BBR was proposed, not applied.
-   Ubuntu "System restart required" banner since 12-14 — reboot not scheduled.

## Decisions recorded
-   RIS: no subscription plan; modules added directly.
-   Payroll: `lop_rules_from` per company (no hardcoded date); LOP switch per
    branch; automatic payroll off by default, never auto Mark Paid, close only
    after Paid, cancelled cycles never recreated; attendance gap = audited
    override, never auto-absent / auto-LOP; PF/ESI/PT and ESIC export unchanged;
    PF stays calculated by payroll (import "PF 13 %" column removed). Hyderabad:
    scheduled working days (Sundays excluded); Surat: calendar days; rules from
    2026-11-01. Do not recompute Hyderabad November, change attendance / weekly-off
    records or start bank transfers; no Earned-wages PF, PA withholding or PT slabs
    before the consultant confirms. PA mapped per employee via Assign CTC
    (effective 2026-11-01), shared structure unchanged.
-   Announcements: existing posts get no automatic expiry.
-   Late clock-in requests: approver first, Branch Admin fallback, in-app only,
    employee clock-ins only.
-   Project deletion: only projects with no recorded hours; System Admin or
    non-branch-limited `projects.manage`.
-   Training: clock-in block opt-in per course, after the due date, no exemptions;
    MinIO 500 MB, 30-min signed URLs, MP4 (H.264/AAC) only, no Replace Video, no
    direct-to-MinIO uploads; optimized MP4 primary, HLS optional; HLS files not to
    be deleted without approval.
-   Onboarding: no Aadhaar number field; employee scope "Option B".
-   Separation: `AUTO_SEPARATION_ALLOWED` stays off until final-month payroll
    proration (Payroll 1a/1b) is built and verified; `separation.terminate` not
    granted to any role yet.
-   Part-time: available to all companies; leave-policy changes only after client
    confirmation.
-   Recruitment: one candidate per email (no DB uniqueness yet); public API never
    reveals whether an email is registered; Application Forms under Settings,
    links under Interview List; Branch Admins (Recruitment → Edit) manage only the
    forms they created; interviewer and cancellation emails as in `df9cb0a3`;
    bulk import emails left as a separate task.

## Open items
-   Verify the live `TRAINING_HLS_CONVERT` value and restart `royalhrms_backend`,
    `royalhrms_celery_video` if it was changed; apply the MinIO multipart-cleanup
    rule; Skill Up HLS copy cleanup awaits approval.
-   Fix detected video durations shown to HR (POSH, Security Policies,
    Do's & Don'ts).
-   Run `showmigrations` for the "not confirmed" migrations above in all tenants.
-   HR: re-check Surat PA withholding is off; Hyderabad November on hold (Saturday
    schedule for 35 employees on Sat+Sun weekly off from 2026-11-02, PA mapping for
    31 employees, 3 eligible employees without salary, 1 deactivated employee with
    a November payslip); consultant sign-off on 13 % employer PF (Surat,
    Hyderabad), PF on earned Basic and rounding, Telangana PT, PA withholding.
-   tenant_ris August 2026 cycle still `attendance_pending`; November cycle did not
    use the approval rules.
-   Separation: HR to press "Separate Employee" for the Surat employee on or after
    2026-12-22; their November / December attendance is missing.
-   13 tenant_ris employee emails still waiting for new addresses.
-   Pre-Payroll Reminder: keep disabled; test with "Send test email to me".
-   tenant_demo2026: correct the candidate at Interview Scheduled with no date.
-   Recruitment: bulk-import interview emails (separate task); duplicate-email check
    before adding DB uniqueness.
-   RIS minimum full-day hours read 8.00 on 12-11 and 7.50 on 12-17 — confirm which
    is intended and who changed it.
-   Decide: hide expired announcements from employees; keep or remove view-only
    attendance for Payroll Branch Access (§39); which role gets
    `separation.terminate`; tenant_ris Part-time eligibility for casual / menstrual
    leave.
-   Six other screens still have the 50-employee picker cap; optional DejaVu font
    for ₹ in PDFs; review the `0108` "kept for" output.
-   Schedule the OS reboot (CareerBuddy and other apps share the server — plan it
    with their owners).
