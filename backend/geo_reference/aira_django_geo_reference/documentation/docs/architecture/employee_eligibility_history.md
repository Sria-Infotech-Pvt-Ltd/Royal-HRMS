# Employee eligibility history (Task 7.4.1)

Goal: let the server answer **"was this employee eligible to record attendance at the ORIGINAL detection time?"**. Before this task only the
*current* `isActive` flag existed, so an employee deactivated while their device was offline could keep recording and, after reactivation, have
those events accepted. This is the foundation for the daily attendance calculation (Task 7.4.2); no calculation is implemented here.

## Audit findings (before the change)

* `createEmployee` is a durable, resumable state machine keyed by `requestId` (reservation → Auth user **disabled** → profile → Auth enable → complete). Auth and Firestore cannot share a transaction, so every step is idempotent and the Auth account is enabled last (fail-closed).
* `setEmployeeActive` flipped `users/{uid}.isActive` in a transaction but kept **no history**. Ordering: deactivate = Firestore first, then Auth disable, then token revocation; activate = Auth enable first, then Firestore. It did not re-check that the administrator was still active, and opposing concurrent requests could leave Auth and the profile disagreeing (the confirmation read then reported a misleading `provisioning_incomplete`).
* `ingestAttendanceEvents` judged an event against the **current** profile (request-level) and the historical **office**, never historical employee eligibility. Time-dependent rules (e.g. `TOO_OLD`) ran **before** the idempotent create-or-compare, so a retry of an already-committed event could be turned into a rejection later.
* The request size limit counted JSON **characters**, not bytes.

## Schema (server-only)

```
employee_eligibility/{uid}                        head: uid, currentVersion, currentIsActive, firstEffectiveAt, provenance, updatedAt
employee_eligibility/{uid}/transitions/v000001    one IMMUTABLE document per ELIGIBILITY change:
    uid, version, isActive (new state), previousIsActive (null for the first), effectiveAt (server Timestamp),
    cause, changedBy, operationId
```

* **Only eligibility changes** create a transition. A name edit never does; a repeated request for the current state never does.
* `version` is monotonic (1, 2, 3 …) and the document id is derived from it, so two concurrent writers cannot both create the same version; the loser's transaction retries and re-reads.
* `changedBy`: the administrator uid, or `system:migration`. `operationId`: the provisioning `requestId`, or a status-change identity — the idempotent identity of the operation.
* **Provenance** says how far the history can be trusted:
  * `PROVISIONED` — created by `createEmployee`; complete from the creation of the account.
  * `BASELINE` — verified only **from the first transition**; everything earlier is **UNKNOWN** and is never assumed to be active. Used by the migration and by the first status change of an employee that predates history.
* An efficient lookup: the chain per employee is small (bounded to 2000), so it is loaded once per ingestion request, **validated** (consecutive versions, non-decreasing time, linked previous/new states, head agreement) and evaluated in memory.
* Firestore rules: **no client can read or write** `employee_eligibility` or its `transitions` (employees, administrators, anonymous). Administrators change status only through the trusted `setEmployeeActive` function. (Rules tests 39–41.)

## Effective timestamp policy (corrected in Task 7.5)

**What `effectiveAt` is — precisely.** It is a **clock reading of the Cloud Functions instance (`new Date()`), taken INSIDE the transaction callback, immediately BEFORE the Firestore commit**. It is **not** Firestore's commit timestamp and not a client value. A Firestore transaction callback may run more than once on contention; each run re-reads the clock, so the stored value comes from the attempt that actually committed. The profile flip, the new transition and the head all commit **atomically** in that one transaction.

Two moments therefore exist, a few milliseconds apart in the normal case (longer under contention):
1. **`effectiveAt`** — the instant the *historical* policy uses. A transition is effective **from `effectiveAt`, inclusive** when judging an event's original detection time (ingestion and the daily calculation).
2. **the commit** — the instant *authorization* changes: rules, callables and ingestion's "currently active" check see the new profile only after the commit.

Consequences, stated rather than hidden: an event detected in the tiny window between `effectiveAt` and the commit is judged by the history (inactive from `effectiveAt`) although the profile still said "active" for a moment — harmless, because that window is milliseconds and the ±10-minute clock tolerance flags anything near a transition for review (`ELIGIBILITY_TRANSITION_NEARBY`) rather than rejecting it. The clock reading is also subject to the (small, NTP-disciplined) difference between the Functions instance clock and Firestore's, which is why nothing near a transition is ever treated as certain. The Auth enable/disable/revoke steps harden the state but do not define it. (Earlier text called `effectiveAt` "the commit of the transaction": that was imprecise.)

## Provisioning integration

`ensureProfile` creates the profile **and** the initial record (`PROVISIONED`, active or inactive as requested) in **one** transaction, so a profile never exists without history. The Auth account is still disabled at that point (it is enabled only after), so nobody can sign in — and therefore nobody can record attendance — before the history starts. A retried or resumed request finds the profile and appends nothing (no duplicate). A failure before the profile exists creates no eligibility. `cleanupStaleProvisioning` removes the profile **and** its history when it abandons a provisioning, so no misleading active eligibility survives. Employee id uniqueness and the admin session are unchanged. A legacy profile that already exists without history is **not** back-filled by a retry (that is the migration's job and would otherwise fabricate history).

## Activation and deactivation

`setEmployeeActive` flips the profile and appends the transition atomically, and **re-checks inside that transaction** that the calling administrator is still an active administrator (a deactivated admin cannot complete a change). Safe Auth ordering is preserved. Behaviour:

* Repeated unchanged request: no write, no transition.
* Partial Auth failure after the profile commit: the employee is already blocked (fail-closed); one transition exists; the retry converges and appends nothing. Activation whose Auth step fails first changes nothing.
* Token-revocation failure or an uncertain response: retry the same call; every step is idempotent.
* **Concurrent opposing requests** serialize on the profile transaction (monotonic versions). The request that finishes second brings Auth in line with the **latest** committed profile state; the superseded caller gets `status_superseded`, and an unsettled confirmation is reported as `status_incomplete` (retry converges). No state where history, profile and Auth permanently disagree was observed in the tests.
* A legacy employee without history gets a `BASELINE` transition at their first status change (verified from that instant, earlier time unknown).

## Migration of existing employees

`migrateEligibility` (utility `build/src/scripts/migrate_employee_eligibility.js`) records, for each employee without history, **only the state they have right now** as a `BASELINE`. It never assumes continuous activity, invents past transitions, or overwrites existing history; a record that disagrees with the profile is **reported as inconsistent and left untouched**; admins are skipped; a second run changes nothing. It refuses any non-`demo-*` project, non-local Firestore host and any credentials, **with no override of any kind**: it cannot run against production from this repository. Output is counts only.
**Future production procedure (not done, needs explicit approval):** deploy the functions and rules first; take a Firestore export; run the migration from an operator-controlled environment with an explicit, reviewed production variant; verify the counts (every employee has a head, `inconsistent = 0`); only then enable ingestion that depends on history. Until a head exists, ingestion answers **retryable** (`ELIGIBILITY_HISTORY_UNAVAILABLE`), so deploy order cannot lose events.

## Attendance eligibility policy (ingestion)

Evaluated at the **original `detectedAtMs`**, after the timestamp policy and before the office policy:

| History says | Result | Why |
|---|---|---|
| Known active period | accepted, no flag | normal |
| Known inactive period | **rejected** `EMPLOYEE_INELIGIBLE_AT_DETECTION` | must never become attendance |
| Before verified history (`BASELINE`) | accepted, **FLAGGED** `UNVERIFIED_EMPLOYEE_ELIGIBILITY` | unknown ≠ ineligible; retained for review |
| Within ±10 min (the existing clock-skew tolerance) of any transition | accepted, **FLAGGED** `ELIGIBILITY_TRANSITION_NEARBY` | device clocks are untrusted; drift must not reject legitimate work |
| No history yet | **retryable** `ELIGIBILITY_HISTORY_UNAVAILABLE` | migration pending: fail safe |
| Chain not self-consistent / head disagrees with the profile | **retryable** `ELIGIBILITY_HISTORY_INCONSISTENT` | never guess |
| Employee currently inactive | blocked at the request level (existing policy, unchanged) | events stay on the device |
| Reactivated employee | queued events are judged by their **original** time | an event recorded while inactive stays ineligible even though the employee is active now |

**Reject vs retain-as-flagged (decision).** Known-ineligible events are **rejected** (terminal, kept on the device as `REJECTED`, never retried or deleted), consistent with the existing `OFFICE_INACTIVE_AT_DETECTION` precedent. Consequences: `attendance_events` contains only ACCEPTED or FLAGGED events (7.4.2 never has to filter an "ineligible" status); the server stores no record of the rejected event (privacy, simplicity) — an administrator cannot see it, which is the price; and a wrong verdict is only reachable through the history itself (the tolerance protects against clock drift, and an administrator mistake would need a future, controlled review workflow). `UNVERIFIED_EMPLOYEE_ELIGIBILITY` and `ELIGIBILITY_TRANSITION_NEARBY` mean "accepted, review", never "confirmed".

## Idempotency

The ingestion service now answers an event it **already holds** from that record **before** any time- or history-dependent rule: same owner + same content hash → `alreadyAccepted` with the **original** `receivedAt`; different content → `EVENT_CONTENT_CONFLICT`; another owner → `EVENT_ID_CONFLICT`. So an identical retry never becomes a rejection because history was initialized later, because the history changed, or because the clock moved on (`TOO_OLD`). The create-or-compare transaction still decides races. Previously accepted documents are never modified.

## Previously accepted events (for Task 7.4.2)

Events accepted **before** history existed carry no eligibility flags and their eligibility is **unknown** to the daily calculation, whatever the history now says. Task 7.4.2 must treat an accepted event with no eligibility evidence as *unverified* (for example by comparing `detectedAt` with `firstEffectiveAt`/`provenance`, or by an explicit marker added by a controlled back-fill), and must not silently upgrade it to verified. Nothing was rewritten in this task.

## Outstanding delivery fixes (from 7.3.3)

* Request size is now measured in **UTF-8 bytes** on both sides (server `Buffer.byteLength`, native builder budget 120 000 bytes of the 128 KiB limit); multi-byte text can no longer slip under a character count.
* A fuzz test proves malformed response entries can never produce `Accepted`, `AlreadyAccepted` or a terminal verdict; only a well-formed entry naming the event's own uuid can.
* The AVD guard test now proves an **uncertain identity blocks a mutating command immediately** (unreadable name before the command → nothing runs). The runner's identity watcher tolerating a few unreadable reads applies only to aborting a running Flutter test, never to issuing a command.
* The production upload gate (`PRODUCTION_UPLOADS_ENABLED = false`) is unchanged.

## Testing and honesty notes

Backend tests run against the real Auth, Firestore and Functions emulators; partial-failure tests use the existing **failpoint seam** (a controlled injected exception at a named step), which simulates the *effect* of a crash at that step — it is **not** a real infrastructure outage. Android integration tests exercise the real app, native queue, WorkManager and callables; where server history is edited (to place an event inside a known inactive period or before a baseline) that is explicit privileged test setup.

## Requirements for Task 7.4.2 (daily calculation)

Use `attendance_events` only (ACCEPTED and FLAGGED, distinguished); honour the eligibility flags; treat events accepted before history existed as unverified; handle INITIAL_PRESENCE, a missing CHECK_OUT, late delivery and stale/unverified office versions; work in the office timezone; remain server-side and idempotent.
