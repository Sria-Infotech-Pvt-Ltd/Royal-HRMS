# Recurring 401 in Aira HRMS: investigation notes

Branch `fix/auth-401-root-cause` (worktree `C:/aira-401-wt`), cut from `feature/payroll-engine` at `69408ee6`. Local only.
Updated after every step. Never put tokens, cookie values or personal data in this file.

## Symptom
Local dev (backend :8000, frontend :3000): the dashboard sometimes shows continuous 401s, including `POST /api/token/refresh/`.
Seen after switching users in one browser, after leaving a tab open a long time, and after a backend restart.

## Already fixed or ruled out before this branch
- Stale-cookie login (fixed by logging in again).
- Oversized `Authorization` header duplicating the access token (`912c5138`).
- `proxy.ts` bouncing a reload to `/dashboard` once the access cookie expired (`69408ee6`).

## Auth facts (read from code)
- httpOnly `aira_access_token` (15 min) and `aira_refresh_token` (7 days; 12 h and a session cookie when "Remember me" is off).
- Refresh rotates: the presented token is blacklisted, a new pair is returned (`ROTATE_REFRESH_TOKENS`, `BLACKLIST_AFTER_ROTATION`).
- Cookies are shared by every tab of one browser on `localhost`. `/api/*` goes through the Next.js rewrite to Django.
- Django swallows every token error and answers a bare 401 (`CookieJWTAuthentication.authenticate`), so the log never said why.

## Hypotheses (status)
| # | Idea | Status | Evidence |
|---|---|---|---|
| 1 | Two refreshes use the same token; the loser logs the user out | PROVEN possible, but not the main cause | Backend: the second use of a rotated token is refused (`reason=already_rotated`, test). Browser: in-tab `inFlightRefresh` and cross-tab `navigator.locks` + 4 s marker already serialise (existing `clientApiRefresh.test.ts`) |
| 2 | Daphne restarts after rotating but before the browser gets the cookie | OPEN (cannot be closed without changing rotation) | Old token is blacklisted in the DB before the response leaves; a killed response leaves the browser holding a dead token. Only fix is a short grace window for the old token = weakens blacklisting: NOT done, needs your decision. Now visible as `reason=already_rotated` in the log |
| 3 | The 4 s "refreshed elsewhere" marker skips a needed refresh / ignores a user change | DISPROVEN as a 401 cause | After a user switch the marker only skips a refresh for 4 s, and the cookies are the other user's valid ones, so the retry succeeds. Left unchanged |
| 4 | A tab shows user A while the cookies belong to user B | PROVEN (code + failing test) | Nothing noticed the change. FIXED: the keep-alive hook reloads the tab when the shared user cookie's userId differs from the one the tab loaded with |
| 5 | After a failed refresh some callers bypass the "session expired" flag | PROVEN (failing test) | Keep-alive/notification refresh swallowed a 401, so the session was never marked dead. FIXED: a rejected quiet refresh ends the session once; later quiet calls make no request |
| 6 | A restart or Redis changes the signing key or session cutoff | DISPROVEN for 401s | Signing key is `SECRET_KEY` from `.env` (restart-stable), blacklist is in the DB. The cutoff is cache-only: losing it can only make revoked sessions valid again, never reject valid ones |

## Extra leads found while reading (not in the original list)
- A. `_intentionalLogout` (set by `markIntentionalLogout()` on logout) is never reset. Login only calls `resetSessionExpired()`.
  After "log out, then log in as someone else" in the same tab (soft navigation, module state survives) the flag stays true:
  the keep-alive never renews, and `dispatchSessionExpired` no longer raises the "session expired" event. Result: a dead
  session with continuous 401s and no redirect to `/login`. PROVEN (failing test). FIXED: `resetSessionExpired()` (called by login) also clears the flag.
- B. Once the session is known dead, ordinary requests are still sent and answered 401 until the redirect finishes. Not blocking
  them at the client: public requests on /login would break. Refresh calls do stop (interceptor and quiet path).

## Log
- Step 0: worktree and notes created. Static read of `clientApi.ts`, `useSessionKeepAlive.ts`, `useFetch.ts`,
  `views/auth.py`, `authentication.py`, `tokens.py`, `services_session.py`.
- Step 1: wrote failing-first tests (`lib/clientApiSessionEnd.test.ts`, 3 cases in `hooks/useSessionKeepAlive.test.tsx`,
  `backend/apps/accounts/tests_refresh_rejection_log.py`). 5 frontend tests failed before the fix.
- Step 2: fixes in `lib/clientApi.ts` (reset clears intentional-logout flag; quiet refresh ends a rejected session once and stops),
  `hooks/useSessionKeepAlive.ts` (reload on user change), `views/auth.py` (permanent log line
  `Token refresh rejected: reason=no_refresh_cookie|already_rotated|expired|invalid`, never the token or user).
  One older test (quiet refresh "never ends the session") was rewritten: it encoded the behaviour that caused the bug.
- Step 3: `npx vitest run lib hooks` 1022 pass, `tsc --noEmit` clean. Backend new tests 5/5. Full `apps.accounts` suite: see Log below.
- TEMP-401-DEBUG logging: none present on this branch (removed earlier on request).
- Step 4: full `apps.accounts` suite: 1416 tests, 2 failures, both in `tests_my_skills` (a document-error message now reads
  "certificate: Only PDF..." instead of "Only PDF..."). Unrelated to auth (file not touched here); not fixed in this branch.
  Frontend `vitest run lib hooks`: 1022 pass. Not run: the full backend suite outside `apps.accounts`, the headless two-user browser
  repro (needs a test account; hypotheses 1/4/5 were proved with unit tests on the real interceptor instead).
