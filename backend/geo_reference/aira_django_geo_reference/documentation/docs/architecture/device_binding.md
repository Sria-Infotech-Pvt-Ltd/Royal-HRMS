# Single-device employee binding (Task 13): architecture and authorization contract

Status: design agreed by the main agent; implemented behind a per-employee switch. **Nothing here is deployed to the live project.**

## 1. Why Firestore rules alone cannot do this (and what we do instead)

Firestore rules cannot verify an Android Keystore signature, and Firebase **custom claims set with `setCustomUserClaims` belong to the user, not to a device**:
every phone that signs in with the same email/password would receive them. So a per-user claim cannot identify a device.

Chosen design: **server-mediated, device-scoped session**.

1. The phone holds a non-exportable EC P-256 key in Android Keystore (alias `geo_attendance_device_key_v1`, hardware-backed/StrongBox when available, otherwise software-backed; `setUserAuthenticationRequired(false)`, never exported).
2. After the normal Firebase sign-in the app proves possession of that key to a server callable (challenge-response).
3. The server decides (register / already registered / other device registered). Only for an **authorized device** it mints a Firebase **custom token with developer claims** `{ dev: <key fingerprint>, dv: <authVersion> }` for that uid. Developer claims of a custom token exist only on the session created from that token, so they are device-scoped.
4. The app signs in with that custom token. Firestore rules and callables require, for employees whose binding is enforced, `token.dev == registry.active.fingerprint && token.dv == registry.authVersion && registry.status == 'active'`, checked **live against the registry document** (so a revocation takes effect on the next request, not after the 1-hour token expiry).
5. A phone that only has the password has a valid Firebase session **without** `dev`: rules/callables deny all employee attendance data and uploads. It can call only the device-workflow callables.

### Limitations (honest)
- A stolen **live ID/refresh token of the authorized phone** (needs that phone compromised) can be replayed elsewhere until revoked. Per-request signing (DPoP-style) would close this; phase 2 (ingest batches signed by the Keystore key in the native worker) is recommended, not part of this task.
- The public key sent by a client is trusted only through proof of possession of the matching private key; a rooted device with a software keystore can generate keys at will (hardware attestation of the key (`KeyInfo`/key attestation chain) is recorded as `attested: true|false` when available, but is not required for approval in this task).
- Factory reset / uninstall destroys the key: the phone is then a **new, unregistered device** and must go through an administrator-approved device change (or admin-opened enrollment). This is intentional.
- Enrollment windows (admin-controlled enrollment) are first-claim-wins within the window; someone with the employee's password who authenticates first would take it. Admins should open the window only when the employee is ready.
- App Check is not enforced (no Play Integrity yet) and is **not** a substitute; it is reviewed in the report only.
- Admins are not subject to the device policy (unchanged).

## 2. Data model (all written only by Cloud Functions via the Admin SDK; clients never write)

`employee_devices/{uid}` – the registry (existence = binding configured for that employee):
```
enforced: bool                 // false => employee behaves exactly as today (migration switch)
status: 'unenrolled' | 'active' | 'revoked'
authVersion: int               // increments on every registration/replacement/revocation
enrollment: { mode: 'first_use' | 'admin_window', opensAt, expiresAt, openedBy } | null
active: { fingerprint, publicKey(b64 SPKI), manufacturer, model, androidVersion, appVersion,
          registeredAt, lastAuthenticatedAt, attested, registeredVia: 'first_use'|'admin_approval'|'admin_enrollment' } | null
createdAt, updatedAt
```
`employee_devices/{uid}/periods/{n}` – authorization history: `{ fingerprint, authVersion, effectiveFrom, revokedAt|null, revokedReason, metadata }` (server timestamps only).
`device_challenges/{id}` – `{ uid, nonce, createdAt, expiresAt(+5 min), usedAt|null }` single use.
`device_change_requests/{id}` – `{ uid, status: pending|approved|rejected|cancelled, existingFingerprint, authVersionAtRequest, requested:{fingerprint, publicKey, manufacturer, model, androidVersion, appVersion, attested}, reason, createdAt, decidedAt, decidedBy, decisionReason }`; at most one `pending` per uid.
`device_audit/{uid}/events/{id}` – immutable audit: `{ type, atServer, byUid|null, byRole, fingerprintShort, details }` types: `enforcement_enabled, registered, authenticated_blocked, change_requested, change_cancelled, change_approved, change_rejected, revoked, enrollment_opened, enrollment_consumed, late_upload_flagged`.

Rules: admin may read all of the above; employees read nothing here directly (device info reaches a restricted employee only through the callable result, after credential + proof verification). No client writes anywhere.

Attendance data rules (employee reads of `attendance_events`, `daily_attendance`, `office/main`, and every employee callable) gain `deviceOk(uid)`:
`!exists(registry) || !registry.enforced || (isDeviceSession && token.dev == registry.active.fingerprint && token.dv == registry.authVersion && registry.status == 'active')`. Employees with **no registry document (all existing employees)** are completely unaffected.

## 3. Callables (region asia-south1, all require Firebase auth)

Employee device workflow (allowed for a session without `dev`; employees only, role `employee` and active):
- `beginDeviceAuth()` → `{ challengeId, nonce, expiresAtMs }`. Rate limit: 10/5 min per uid.
- `completeDeviceAuth({ challengeId, publicKey, signature, metadata:{manufacturer,model,androidVersion,appVersion}, attested? })`
  Signed payload (UTF-8, `\n` separated): `geo-attendance-device-auth-v1\n<uid>\n<challengeId>\n<nonce>\n<fingerprint>\n<appId>` with ECDSA/SHA-256; server recomputes fingerprint = lowercase hex SHA-256 of the SPKI DER and uses its own value; challenge must exist, belong to uid, be unexpired and unused (marked used in the same transaction).
  Result:
  - `{ state:'authorized', customToken, authVersion, device:{...own} , firstRegistration:bool }`
  - `{ state:'restricted', reason:'OTHER_DEVICE_REGISTERED'|'DEVICE_REVOKED_ENROLLMENT_REQUIRED'|'ENROLLMENT_CLOSED', registeredDevice:{manufacturer,model,registeredAt}|null, pendingRequest:{id,status,createdAt}|null }`
  - `{ state:'unrestricted' }` when the employee has no registry doc or `enforced=false` (no custom token; behaves as today).
  Registration is a Firestore transaction on the registry doc (first-use enrollment only when `status in ('unenrolled')` and mode allows; never overwrites an active device).
- `requestDeviceChange({ challengeId, publicKey, signature, metadata, reason? })` – requires fresh proof of possession (same signature scheme, action string `...-change-v1`), creates the single pending request (error `ALREADY_PENDING`), rate limit 3/day.
- `cancelDeviceChange({ requestId })` – owner of the request only, via proof-less credential session (cancels own pending).
- `getDeviceChangeStatus({})` → latest request status (credential session).

Administrator (role `admin`):
- `adminEnableDeviceBinding({ uid, enrollmentMode: 'first_use'|'admin_window', windowHours? })` – migration switch per employee (creates registry, `enforced:true`).
- `adminReviewDeviceChange({ requestId, decision:'approve'|'reject', reason })` – approve: single transaction → close current period, open new period for the **requested** fingerprint, `authVersion++`, `active` = requested device, request approved; reject: request rejected.
- `adminRevokeDevice({ uid, reason })` – transaction: close period, `status:'revoked'`, `authVersion++`, `active:null` (enrollment required: admin must call `adminOpenEnrollment`; nobody can claim by themselves).
- `adminOpenEnrollment({ uid, windowHours (1..72) })` – opens `admin_window`; first successful proof within the window registers and consumes it.
- `adminChangeRegisteredDevice({ uid, reason })` – convenience = revoke + open enrollment (explicit "Change Registered Device").
- `adminGetEmployeeDevice({ uid })`, `adminListDeviceHistory({ uid })`, `adminListPendingDeviceChanges()` (reads are also allowed directly by rules; callables provide shaped results).
Every state change writes `device_audit` in the same transaction with admin uid, server time and reason (reason required, 3..300 chars).

Attendance ingestion (`ingestAttendanceEvents`): after `requireActiveEmployee`, call `assertDeviceAuthorized(uid, token)`; unenforced employees pass unchanged.
- Authorized device: unchanged behaviour.
- **Revoked / replaced device** (its fingerprint appears in `periods` with `revokedAt`) or restricted: new attendance is **rejected** (`DEVICE_NOT_AUTHORIZED`) except the *late-flush rule*: an event whose `detectedAt` is earlier than that period's `revokedAt` (server time) is accepted **flagged** `LATE_UPLOAD_AFTER_DEVICE_REVOCATION` and `validationStatus FLAGGED` (never verified; day goes to review). The client timestamp is never trusted as proof: flagged records are only ever reviewable evidence, and events after `revokedAt` are always rejected. Native: on a `DEVICE_NOT_AUTHORIZED` outcome the sync engine **parks** rows (no deletion, no fabricated check-out) and monitoring stops (`DEVICE_REVOKED` state).

## 4. Native and app flow

- Native (Kotlin) plugin `DeviceIdentityPlugin` (channel `geo_attendance/device_identity`): `getPublicKey` (creates the key if missing; returns SPKI base64, fingerprint, `attested`), `sign(payload)` (ECDSA SHA-256, non-exportable key), `getMetadata` (manufacturer, model, release, app version name/code; nothing else: no IMEI/MAC/Android ID/advertising ID), `deleteKey` (debug/test only). Missing key after reinstall → new key → new device.
- Dart: `DeviceAuthService.authenticateDevice()` runs after Firebase credential sign-in and before the dashboard: begin → sign → complete → if `authorized` sign in with the custom token (`signInWithCustomToken`), force token refresh; if `restricted` AuthBloc enters `AuthDeviceRestricted` (no monitoring, no uploads, no dashboard); `unrestricted` proceeds as today. The same check runs on session restoration (cold start) and on resume (cheap `getIdTokenResult` check of the `dev` claim vs `begin/complete` when missing/expired).
- Restricted UI: title **Device not registered**; message **Your account is already registered with another device. Only your registered device can access Geo Attendance.**; registered device manufacturer/model (only after credential + proof verification); **Request Device Change** and **Back to Login**; request status (pending/approved/rejected) is shown; a pending request authorizes nothing.
- Admin UI (existing Employees section, no new tab): Registered Device card in employee details (manufacturer, model, Android, app version, registered, last authenticated, status), actions Change Registered Device, Revoke Device Access, Device Change History, pending-requests count + review screen (current vs requested device, Approve/Reject with confirmation and a required reason).

## 5. Migration (existing employees)

All existing employees have **no registry document**, so they are unaffected after deployment. Per employee, the administrator (with owner approval) runs `adminEnableDeviceBinding` (UI: "Require registered device" in the employee's device card) choosing `first_use` (the next authenticated device registers) or `admin_window`. No device is auto-registered for anyone. EM01 is the pilot. Accounts, attendance history and pending local records are untouched; pending records on the already-signed-in device keep uploading as long as the binding is not enforced; when enforcement is enabled the employee must update to the device-binding APK, sign in again (registers first use) and the pending records then upload through the authorized session.

## 6. Deployment (not done)
Requires explicit owner approval: Cloud Functions (new callables + modified ingest), Firestore rules, indexes (none expected). New APK build/install separately approved. With no registry document and `enforced=false` the deployed backend behaves exactly as today, so rules/functions can be deployed first and enforcement enabled per employee afterwards.

## 7. Additional security requirements (owner, Task 13 addendum)

1. **Admin-controlled enrollment with a single-use code.** Automatic first-use registration is removed. A device can be registered only by (a) an **enrollment code** issued by an administrator (`adminOpenEnrollment` returns the plaintext code ONCE to the admin; the server stores only `sha256(code + per-record salt)`), valid `windowHours` (default 1 h, max 24 h), single use, max 5 wrong attempts then burned, bound to the employee uid; the employee types it on the restricted page (`completeDeviceAuth({..., enrollmentCode})`); or (b) an administrator-approved device change request for that exact fingerprint. Password alone never registers a device. Restriction reasons: `ENROLLMENT_CODE_REQUIRED`, `ENROLLMENT_CODE_INVALID` (wrong/expired/used/burned, indistinguishable to the client).
2. **My Profile shows the employee's own registered device (read-only)** from the `authorized` result (`DeviceAuthorized.device`, held in `DeviceSessionHolder`). No reset/replace action for employees.
3. **Signed upload batches (v2).** For enforced employees every `ingestAttendanceEvents` request carries `deviceProof: { v:2, fingerprint, signature }` where signature = ECDSA/SHA-256 (Keystore key, DER, base64) over UTF-8 `geo-attendance-ingest-v2\n<uid>\n<fingerprint>\n<sha256hex(canonicalEvents)>`. `canonicalEvents` = events sorted by `id` ascending (UTF-16 code-unit order), each rendered as the 15 fields
   `id|employeeUid|projectId|environment|officeId|officeConfigVersion|registrationGeneration|type|detectedAtMs|source|classification|monitoringMode|latitude|longitude|accuracyMeters`
   joined by `\n` (no trailing newline). Rules: strings verbatim (no `|` or newline allowed); `officeConfigVersion`, `registrationGeneration`, `detectedAtMs` base-10 safe integers; `monitoringMode` as sent (absent is read as `EMPLOYEE`, the server's own reading; native always sends `EMPLOYEE`); **`latitude`, `longitude`, `accuracyMeters` are rendered as the 16 lowercase hex digits of the big-endian IEEE-754 binary64 bits of the number** (Kotlin `Double.doubleToLongBits`, TypeScript `Buffer.writeDoubleBE`), and an absent/null optional as the explicit marker `-`. Reason for bits instead of decimal text: shortest-round-trip decimal formatting differs between Kotlin/Java (`Double.toString`) and JavaScript (`String(n)`) for some values; the bit pattern is identical on both sides, and the wire JSON round-trips exactly (Java's `Double.toString` is round-trip safe and JSON.parse returns the nearest double), so the server signs over exactly the double the device had. `attempt` is **excluded** deliberately: it is a retry counter that changes on every redelivery of the same immutable event, so signing it would invalidate the proof on each retry (and the stored/idempotent identity of an event, `canonicalHash`, ignores it as well). Every other field of the wire event (`ALLOWED_KEYS` in `ingest_validation.ts`) is signed.
   The server verifies against the registry public key (active device) or the period public key (former device, late-flush rule). Missing/invalid proof for an enforced employee, or any tampered signed field (coordinates, accuracy, classification, source, timestamp, ids, project/environment/office/version/generation, type, monitoring mode), is `DEVICE_NOT_AUTHORIZED`. The proof binds the batch content to the device key (a stolen ID token alone cannot upload); it is replay-safe because events are idempotent by id + content hash. Unenforced employees need no proof. Native signing runs in the WorkManager worker with the Keystore key (no UI).
   **Version/compatibility:** the proof is versioned `v:2` and the message prefix is `geo-attendance-ingest-v2`. The server accepts **only v2**; a `v:1` proof is a malformed proof (`invalid_device_proof`). No v1 client exists in production because device binding has not been enabled for any employee (no registry/marker anywhere), the earlier v1 builds were never distributed, and unenforced employees need no proof at all. So no migration is required; deploy order is unchanged (section 8.4) and the device-binding APK must carry the v2 signer.
4. **Late uploads from revoked devices are never verified.** Accepted only as FLAGGED (`LATE_UPLOAD_AFTER_DEVICE_REVOCATION`), excluded from verified totals by the aggregation (observed/unverified only), review required. Client timestamps are not trusted as proof.
5. **Fail closed.** Enabling binding writes an immutable marker `device_enforcement/{uid}` (never deleted by normal flows; rules deny client writes/deletes). If the marker exists and the registry is missing, malformed, inconsistent (status active without `active`), or the claims do not match, access is **denied** (never unrestricted). Only the explicit audited admin action `adminDisableDeviceBinding({uid, reason})` removes enforcement (rollback).
6. **Restricted/password-only sessions** can read no protected attendance data (`attendance_events`, `daily_attendance`, `office/main`), cannot register monitoring (client never starts it; office read denied) and cannot upload.
7. **Claims isolation**: device-scoped developer claims survive token refresh and restart for the device that received the custom token only; a new password session on another phone has no `dev` claim; replacement bumps `authVersion` so old tokens fail the live registry check; native background auth uses the same Firebase session (the native session check also refuses a session whose `dev` claim differs from the local key fingerprint).

<!-- 7.3 TEST VECTOR: see section 8.3 (v2). Kotlin: android/.../device/DeviceProof.kt + DeviceProofTest; TypeScript: functions/src/devices/batch_proof.ts + functions/test/device_crypto.test.ts. -->

## 8. Backend implementation notes and refinements (Agent B, as implemented)

Code: `functions/src/devices/` (`crypto.ts`, `model.ts`, `employee_flow.ts`, `admin_flow.ts`, `authorize.ts`, `batch_proof.ts`, `callables.ts`), ingestion hook in `functions/src/attendance/ingest_service.ts` + `callables.ts`, rules in `firestore.rules`. **Section 7 supersedes sections 3 and 5 where they differ** (no first-use registration).

### 8.1 Contract refinements (final)
- Timestamps in callable results are epoch milliseconds: `registeredAtMs`, `createdAtMs`, `expiresAtMs`, `enrollmentExpiresAtMs`.
- `completeDeviceAuth` input: `{challengeId, publicKey, signature, metadata, attested?, enrollmentCode?}` (strict; unknown keys rejected, `fingerprint` is never accepted). Result states: `authorized {customToken, authVersion, firstRegistration, device{manufacturer,model,androidVersion,appVersion,registeredAtMs,attested}}`, `unrestricted`, or `restricted` with `reason` in **`OTHER_DEVICE_REGISTERED | ENROLLMENT_CODE_REQUIRED | ENROLLMENT_CODE_INVALID`** (`DEVICE_REVOKED_ENROLLMENT_REQUIRED` and `ENROLLMENT_CLOSED` no longer exist), `registeredDevice` (only for `OTHER_DEVICE_REGISTERED`: manufacturer, model, registeredAtMs) and `pendingRequest {id,status,createdAtMs}|null`. If the enforcement marker exists but the registry is missing/corrupt, the callable fails with `failed-precondition` reason `DEVICE_BINDING_INCONSISTENT` (never unrestricted).
- Enrollment code: `adminOpenEnrollment({uid, windowHours?=1 (1..24), reason?})` and `adminChangeRegisteredDevice({uid, reason, windowHours?})` return `enrollmentCode` (plaintext, `XXXX-XXXX`, alphabet without look-alikes, 40 bits) and `enrollmentExpiresAtMs` ONCE. Stored only in the server-only collection `device_enrollment_codes/{uid}` as `sha256(normalizedCode + salt)`; one active code per employee (a new one replaces the old); entry is case/dash/space-insensitive; constant-time compare; 5 wrong attempts burn it; wrong/expired/used/burned/other-employee are all `ENROLLMENT_CODE_INVALID`; a successful use consumes it. Allowed only while no device is registered (`device_active` otherwise).
- `adminEnableDeviceBinding({uid})` (no mode argument): creates the registry (`enforced:true, status:'unenrolled', authVersion:0`) and the immutable marker `device_enforcement/{uid}`; `already_enabled` if both exist.
- `adminDisableDeviceBinding({uid, reason})` (new): the only path that deletes the marker; sets `enforced:false`, discards any open code, audits `enforcement_disabled`.
- Registry additions: `pendingRequestId`, `lastRequestId`. Period documents are keyed by `authVersion` and also carry `publicKey` (needed to verify late-flush batch proofs). Server-only collections: `device_challenges`, `device_limits`, `device_enrollment_codes`; admin-readable: `employee_devices` (+`periods`), `device_change_requests`, `device_audit/{uid}/events`, `device_enforcement`.
- Revocation/change cancels a pending request (`superseded by device revocation`); approving a request whose `authVersionAtRequest` no longer matches fails with `request_stale`.
- Rate limits: `beginDeviceAuth` 10 / 5 min, `requestDeviceChange` 3 / UTC day (`device_limits/{uid}`); blocked-attempt audit is written at most once per 10 minutes.
- Ingestion: top-level `deviceProof` is an allowed key; absent/invalid/mismatching proof for an enforced employee = request-level `permission-denied` reason `DEVICE_NOT_AUTHORIZED`; a malformed `deviceProof` shape = `invalid-argument` `invalid_device_proof`. Events from a **former** device (closed period for the claimed `dev`/`dv`; proof verified with the period's key) detected `< revokedAt` are accepted `FLAGGED` + `LATE_UPLOAD_AFTER_DEVICE_REVOCATION` (classified UNDERMINING by the calculation engine: unverified totals, day goes to `REVIEW_REQUIRED`); `>= revokedAt` are per-event `outcome: 'rejected'`, `code: 'DEVICE_NOT_AUTHORIZED'` (client must park, not delete). One `late_upload_flagged` audit entry per request.
- Audit of Cloud Functions: callables are the five employee workflow ones, eight admin device ones plus `adminDisableDeviceBinding`, the pre-existing admin callables (`createEmployee`, `updateEmployee`, `setEmployeeActive`, `saveOffice`; unchanged) and `ingestAttendanceEvents` (the only employee data path; now gated). Aggregation triggers are server-side.

### 8.2 Why `setCustomUserClaims` is not used
Claims set with `setCustomUserClaims` are stored on the user and appear in every ID token of every phone signed in with that password. Developer claims passed to `createCustomToken(uid, {dev, dv})` exist only in sessions created from that token and survive its refresh tokens (verified against the Auth emulator), so they identify one phone.

### 8.3 Batch-proof test vector (v2, shared by Kotlin and TypeScript)
Fixed P-256 key (PKCS#8 DER, base64): `MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgX+cDjnYq3HihQb6gJ1a2PNYqSQJkXrtbdnCckRU8F/ChRANCAAQKpD1ehj2sLzVxjrzAQu5Yse3OCd3sW+LHjQOv3RJIAA4O8aT4V6YcNP0Mnv/m0OC/BsfivxYQx7nycfv9UAjL`
SPKI (base64): `MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAECqQ9XoY9rC81cY68wELuWLHtzgnd7Fvix40Dr90SSAAODvGk+FemHDT9DJ7/5tDgvwbH4r8WEMe58nH7/VAIyw==`
Fingerprint (sha256 hex of SPKI DER): `c90784778b3038ef189dcdcdd32bca74657f70c3545b2a1c93261ca340b01d9a`; uid `uidVec1`.
Common fields of both events: `employeeUid=uidVec1 projectId=demo-geo-attendance environment=emulator officeId=main officeConfigVersion=2 registrationGeneration=3 source=GEOFENCE_TRANSITION classification=BOUNDARY_TRANSITION monitoringMode=EMPLOYEE attempt=3` (attempt is not signed).
Events (given in this order; sorted by `id` for signing):
- `b2f1c3d4-0000-4000-8000-000000000002` CHECK_OUT `detectedAtMs=1766000600000`, no latitude/longitude/accuracy;
- `a1f1c3d4-0000-4000-8000-000000000001` CHECK_IN `detectedAtMs=1766000000000`, `latitude=17.462511`, `longitude=78.3817`, `accuracyMeters=13.241999626159668` (a float widened to double: the awkward case).
Double bits: `17.462511` = `403176671ef30a4e`; `78.3817` = `4053986dc5d63886`; `13.241999626159668` = `402a7be760000000` (also `Math.fround(13.242)` / Kotlin `13.242f.toDouble()`). Further bit vectors asserted on both sides: `0`=`0000000000000000`, `-0`=`8000000000000000`, `0.1`=`3fb999999999999a`, `-90`=`c056800000000000`, `5e-324`=`0000000000000001`.
Canonical string (lines joined by a single `\n`, no trailing newline):
```
a1f1c3d4-0000-4000-8000-000000000001|uidVec1|demo-geo-attendance|emulator|main|2|3|CHECK_IN|1766000000000|GEOFENCE_TRANSITION|BOUNDARY_TRANSITION|EMPLOYEE|403176671ef30a4e|4053986dc5d63886|402a7be760000000
b2f1c3d4-0000-4000-8000-000000000002|uidVec1|demo-geo-attendance|emulator|main|2|3|CHECK_OUT|1766000600000|GEOFENCE_TRANSITION|BOUNDARY_TRANSITION|EMPLOYEE|-|-|-
```
Message signed: `geo-attendance-ingest-v2\nuidVec1\n<fingerprint>\nef837eceb7ba5a06b7bd4d56e0bf4c78ee63ab58a69dfb81e206685a611ab879` (last line = sha256 hex of the canonical string).
A valid DER signature (base64; ECDSA is randomized, so a Kotlin signature will differ but must verify): `MEUCIQD8yfuLrSVrMzBKWj9GH2m/OJ3o1mlnPUxg+3hyRdfbPAIgYMBF1Sk/YDMxnTF0jSVnW8FqgOzdCxW4byHqn3tT2aM=`. The same constants are asserted in `functions/test/device_crypto.test.ts` (canonical, message, signature verification, field-by-field tamper rejection) and in `DeviceProofTest.kt` (canonical and message produced by the Kotlin implementation equal the TypeScript ones byte for byte). The device-auth payload is `geo-attendance-device-auth-v1\n<uid>\n<challengeId>\n<nonce>\n<fingerprint>\n<appId>` (appId `com.sriainfotech.geoattendance`; `-change-v1` for change requests), signature DER base64, public key SPKI base64 (standard alphabet; url-safe also accepted).

### 8.4 Migration, rollout, rollback
- With **no registry document and no marker** the backend behaves exactly as before: no gate effect, rules identical in outcome, no proof required, old clients keep working; existing callables/tests unchanged.
- Order: (1) deploy functions, (2) deploy rules (safe before enforcement, they only differ for employees with a marker/enforced registry), (3) per employee: `adminEnableDeviceBinding`, then `adminOpenEnrollment` and give the code to the employee out of band; the employee needs the device-binding app build.
- Rollback: `adminDisableDeviceBinding({uid, reason})` (audited). Manually deleting or editing the registry does NOT roll back; it denies (fail closed). Deleting the marker by hand with the Admin SDK is a break-glass action outside the product.
- **Challenge TTL (repository configured, deployment pending, owner approval).** `device_challenges/{id}.expiresAt` is a Firestore `Timestamp` (TTL policies act only on timestamps) and `firestore.indexes.json` now has a `fieldOverrides` entry `{collectionGroup:'device_challenges', fieldPath:'expiresAt', ttl:true, indexes:[ASC, DESC]}` (structure validated offline with firebase-tools' own `validateField`; nothing deployed). To activate: `firebase deploy --only firestore:indexes` (creates the TTL policy) or `gcloud firestore fields ttls update expiresAt --collection-group=device_challenges --enable-ttl --database='(default)'`; the policy becomes active within minutes and Firestore deletes expired documents typically within 24 hours (not instantly). **Security does not depend on deletion:** `verifyProof`/`consumeChallenge` reject any challenge whose `expiresAt <= now` (`challenge_expired`/`challenge_invalid`) whether or not the document still exists; test `device_challenges.expiresAt is a Firestore Timestamp and an expired, undeleted challenge is unusable` proves it. Note: a deploy of indexes with `fieldOverrides` also redefines single-field index settings for that field exactly as listed.
- **Clearing the native `device_revoked` flag** (Dart `CallableDeviceAuthService`, native method `clearDeviceRevoked`): only after (a) `completeDeviceAuth` returned `state:'authorized'` with a custom token that was applied and whose refreshed ID token has `dev` equal to the local key fingerprint, or (b) `state:'unrestricted'` carrying `adminRollback:{auditId, atMs}`. Never on `unrestricted` alone, restricted, errors, `DEVICE_BINDING_INCONSISTENT` or cached state. The server returns `adminRollback` only when the marker is gone, the registry exists with `enforced:false`, the latest `enforcement_disabled` audit event is not older than the registry's `updatedAt` (the audited disable writes both with one timestamp, so a later manual registry edit voids the proof) and no newer `enforcement_enabled` event exists. A missing registry without marker, or a never-enabled employee, yields plain `unrestricted`.
- **Admin identity in history:** `adminListDeviceHistory` returns `events[].byName` (the acting administrator's `fullName` from `users/{byUid}`, only for `byRole:'admin'`, else null; never employeeId/role/email) and `requests[].decidedByName` (same rule). The app shows `By <Name>` with the fallback `By administrator`.

### 8.5 App Check state
See `docs/architecture/app_check_plan.md` for the full plan (including the native WorkManager consequence). `ENFORCE_APP_CHECK` is read at function load in `attendance/callables.ts` and `devices/callables.ts` (`process.env.ENFORCE_APP_CHECK === 'true'`, default false) and applied to `ingestAttendanceEvents` and the device callables as `enforceAppCheck`; admin callables from earlier tasks do not set it. Nothing is enforced today. Enabling Play Integrity needs: Firebase App Check with the Play Integrity provider for the Android app (Play Console linked project, SHA-256 signing certificates registered), the `firebase_app_check` Flutter plugin activated before any call (debug provider for development), the app installed from Play (sideloaded builds fail attestation unless a debug token is registered), then set `ENFORCE_APP_CHECK=true` and redeploy. It is not a substitute for the key-based device binding and is NOT enabled here.

### 8.6 Limitations
- Hardware attestation of the key is recorded (`attested`) but not verified server-side or required.
- A compromised authorized phone can still use its own key; per-batch proof stops a stolen ID token alone from uploading but not from reading data until revoked (reads are protected by rules via the live `dev/dv` check only).
- Batch proof (v2) covers every immutable event field including coordinates and accuracy; only `attempt` is unsigned. Late-upload eligibility relies on `detectedAt`, a client time, so it is evidence-only (always flagged).
- Enrollment codes travel out of band; whoever holds a valid code and the password within the window can register.
- Authorized-device tokens keep working for reads until rules re-evaluate on the next request (immediately, as rules read the registry live); open Firestore listeners are re-evaluated by the backend on the next change, not instantly.
