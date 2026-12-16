# Smart Geo: local test backend and demo script

Audience: the people who run a throwaway backend so the mobile app can be tried end to end. Everything here uses synthetic `@example.com` people and a throwaway database. Never point this at production or at a real employee database. There is no staging server.

Status: written from the code, not yet run start to finish on a clean machine. If a step fails, report the exact step and message.

## 0. Rules
- Throwaway database only. Never use `hrms_dev` or any real database for this.
- Never put a real person's data, a real Firebase key or a real password in it.
- Switch the device-token setting on for this test backend only.
- Use `localhost`, not `127.0.0.1`.
- The backend code must be checked out on the Smart Geo branch (`feature/payroll-engine`). That branch is not on a shared remote yet, so the owner gives it to you as a branch or zip.

## 1. Start the backend
The repo already has a helper that starts a throwaway database and 100 demo employees without touching `backend/.env`: `.claude/skills/run-aira-hrms/setup.sh` (see `SKILL.md` next to it for prerequisites: Docker, uv, Node, Chrome). It exports its own database settings and starts the server on `localhost:8000`.

Export the Smart Geo identifiers BEFORE running it (the helper does not override variables that are already set):

```bash
export AUTO_ATTENDANCE_PROJECT_ID=local-dev
export AUTO_ATTENDANCE_ENVIRONMENT=emulator
export AUTO_ATTENDANCE_APP_ID=local.dev.app
export AUTO_ATTENDANCE_DEVICE_TOKEN_ENABLED=true
.claude/skills/run-aira-hrms/setup.sh
```

Expected end of output: `backend 200`, `frontend 200`, `==> ready`. Stop it later with `.claude/skills/run-aira-hrms/setup.sh stop`.

The app's debug build must use the same three values: it takes `projectId` and `environment` from `config/`, and its debug app id is `local.dev.app`.

## 2. Let the phone reach it
The debug build allows plain http only to `localhost` and `10.0.2.2`. Debug-mode Django accepts only the host names `localhost`, `127.0.0.1` and `[::1]`, so `10.0.2.2` is refused unless you add it. Use one of:

- **Recommended (emulator and USB phone):** `adb reverse tcp:8000 tcp:8000`, then the app uses `http://localhost:8000/`. Run it again after each emulator restart.
- **Emulator only:** also export `ALLOWED_HOSTS=localhost,10.0.2.2` before step 1, then the app uses `http://10.0.2.2:8000/`.

The app builds `<host>/api/attendance/auto/`. Quick check from the computer: `curl -s http://localhost:8000/api/attendance/auto/config/` should answer `401` (it needs a sign-in), not "connection refused".

## 2b. Sharing your backend with a phone on another machine (secure tunnel)

Use this when the mobile developer is not on the same computer. A tunnel tool gives your local backend a temporary https address; the app uses that address instead of `localhost`. https needs no cleartext exception.

**Before opening any tunnel**
- The throwaway database must hold only synthetic `@example.com` people. Never tunnel a real database.
- The helper creates a demo admin whose password is written in `.claude/skills/run-aira-hrms/SKILL.md`. Anyone who learns the tunnel address and reads that file could sign in as a superuser. Change that admin's password (and the demo employee's) to new values before the tunnel is opened, or delete the demo admin once step 3 is done.
- Open the tunnel only while testing, and close it when you stop. The address is the only protection, so do not post it anywhere public.

**Steps**
1. Install a tunnel tool you trust (a Cloudflare- or ngrok-style tunnel to `http://localhost:8000`) and start it first. It prints an https address such as `https://something.example-tunnel.net`.
2. Debug-mode Django only accepts `localhost`, `127.0.0.1` and `[::1]` as host names, so add the tunnel's host name. Start (or restart) the backend with it:
   `export ALLOWED_HOSTS=localhost,<tunnel-host-name-without-https>` (then the exports and `setup.sh` from step 1).
   Free tunnels often give a new host name each session, so repeat this whenever the address changes.
3. Check from any machine: `curl -s https://<tunnel-address>/api/attendance/auto/config/` should answer `401`, not an error page.
4. Give the mobile developer the https address (not any password). The app's debug build takes it as its backend address (the mobile team adds a debug-only way to set this).
5. Stop the tunnel when testing ends.

The app still signs in with the normal AIRA login of the demo employee, and enrolment still needs a one-time code from step 4.

## 3. Create the demo setup (one time)
Run this in the backend's Django shell, in the same environment as step 1 (for the helper's environment: `cd backend && <venv python> manage.py shell`, with the same exports). Replace the placeholders. The branch coordinates are where the emulator's mock location will be.

```python
from datetime import timedelta
from django.utils import timezone
from apps.accounts.models import User
from apps.branch.models import Branch
from apps.auto_attendance.models import AutoAttendanceSettings, EmployeeAutoEligibility
from apps.auto_attendance.services import device_lifecycle, rules
from apps.auto_attendance.services.eligibility import set_eligibility

admin = User.objects.get(email='preview-admin@example.com')   # created by the helper
employee = User.objects.filter(email__endswith='@example.com', is_superuser=False, is_active=True).first()

# 1. switch the feature on
config = AutoAttendanceSettings.load(); config.is_enabled = True; config.save()

# 2. a branch with an office geofence (live values are on the branch)
branch = employee.branch_fk or Branch.objects.first()
branch.geofencing_enabled = True
branch.latitude = 17.4400        # your demo office
branch.longitude = 78.3489
branch.allowed_radius_meters = 150
branch.save()

# 3. the employee, enabled for Smart Geo. Backdate the start so ordinary events are not flagged as boundary cases.
row = set_eligibility(employee, is_enabled=True, branch=branch, changed_by=admin, reason='demo setup')
EmployeeAutoEligibility.objects.filter(pk=row.pk).update(effective_from=timezone.now() - timedelta(days=30))

# 4. a password so the app can sign in as this employee (choose your own, do not reuse a real one)
employee.set_password('<choose-a-demo-password>')
employee.account_activated_at = employee.account_activated_at or timezone.now()
employee.save()
print('employee:', employee.email, '| branch:', branch.pk)
```

The employee signs in to the app with the normal AIRA login (the app's existing sign-in), using that email and password.

Optional demo rules (each can be skipped):
```python
rules.update_rules(admin, {'consent_required': True})    # shows the consent screen
```
Leave the live-mode and face switches OFF. Leave `push_reminders_enabled` OFF (no Firebase key is needed here).

## 4. Give the phone an enrolment code (each time you enrol)
```python
print(device_lifecycle.open_enrollment(employee, admin, window_hours=1, reason='demo')['enrollmentCode'])
```
Give that one-time code to the person using the app. It works for one hour and once. Never put it in chat or logs.

## 5. Demo script (what you should see)
Follow in order. For each step, "see" is the expected result.

1. **Sign in** as the demo employee. See: the Home page with a Smart Geo card.
2. **Card before setup.** See: the card says the phone is not registered, and, if consent is required, the consent step comes first. The setup page opens once on its own.
3. **Consent and permissions.** See: the consent page with the marked placeholder wording and a draft banner (a release build refuses to offer consent on placeholder wording; use a debug build). Accept, then the explanation, then the foreground location request, then the "Allow all the time" explanation and the background request.
4. **Enrol the phone** with the code from step 4. See: the phone becomes registered. Check on the server: `GET /api/attendance/auto/device/status/` shows `state: "active"` and a `registrationGeneration` of 1 (or higher). `attestation.status` will be `NOT_CONFIGURED` or `FAILED`: that is expected on an emulator, because no app identity or Google roots are set. It never blocks (mode `record`).
5. **Monitoring starts.** See: the card changes to a "waiting for arrival" state. (It starts only when the feature is enabled, consent is granted, the device is active and both location permissions are held.)
6. **Arrive.** Set the emulator location inside the fence: Extended controls > Location, or `adb emu geo fix 78.3489 17.4400`. See: after a short delay an arrival event is created on the phone and uploaded.
7. **Check the server received it.** `GET /api/attendance/auto/timeline/?date=<today>` (as the employee) lists a `CHECK_IN` event. As admin, `GET .../admin/employees/<id>/evidence/` shows the same with the location.
8. **Leave.** Move the emulator outside the fence (`adb emu geo fix 78.5000 17.5000`). See: a `CHECK_OUT` event.
9. **Today and summaries.** `GET .../today/` and `GET .../summaries/` show the day with seconds worked. (Summaries are calculated in the background; with the helper's setup they run inline, so allow a few seconds.)
10. **Offline.** Turn the network off in the emulator, cross the fence, turn it back on. See: the events upload afterwards and appear once.
11. **Recovery.** In the app, "Corrections and approvals": ask for a missed arrival. See: the request is pending. Sign in as the employee's approver (or use `POST .../recovery/<id>/decision/` as the approver) and approve. See: the day's summary is recalculated.
12. **Withdraw consent.** See: monitoring stops at once on the phone and the server later answers `CONSENT_REQUIRED` for uploads. Queued events are held, not sent.
13. **Sign out.** See: the queue, geofence and push address are cleared on the phone.

## 6. What this demo cannot show yet
- **The daily face check and official attendance.** The face check is built behind an OFF flag, and live mode needs it. You will see the shadow-mode summary only, not official punches.
- **Push reminders.** They need the real package name and a Firebase key on the server.
- **Real attestation.** It needs the real package, signing digest and Google roots (`ATTESTATION_SETUP.md`).
- **A release build.** It refuses placeholder consent wording on purpose.

## 7. Reset and stop
- Reset one employee's device: `POST /api/attendance/auto/admin/employees/<id>/device/revoke/` as the admin, or in the shell open a new enrolment code (step 4).
- Start over completely: `.claude/skills/run-aira-hrms/setup.sh stop`, delete the helper's database container, run step 1 again.
- Stop: `.claude/skills/run-aira-hrms/setup.sh stop`. The data was synthetic and lives only in that throwaway database.

## 8. If something fails
- `config/` answers `NOT_CONFIGURED`: the three `AUTO_ATTENDANCE_*` values were not exported before the server started.
- `config/` answers `NOT_ENABLED`: step 3 (employee) did not run, or ran in another database.
- `BRANCH_GEOFENCE_NOT_CONFIGURED`: the branch has no coordinates or radius, or geofencing is off.
- `DEVICE_TOKEN_DISABLED` (503): `AUTO_ATTENDANCE_DEVICE_TOKEN_ENABLED` was not set before the server started.
- HTTP 400 "invalid host": `10.0.2.2` without the `ALLOWED_HOSTS` setting; use `adb reverse`.
- Events accepted but flagged as boundary cases: the employee's start date was not backdated (step 3, item 3).
