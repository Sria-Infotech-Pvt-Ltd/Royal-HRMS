# AIRA Django reference package: Geo Attendance

Read-only technical reference extracted from the Geo Attendance repository (Flutter + native Kotlin Android + Firebase/TypeScript Cloud Functions). It is for **compatibility review only**. It does not authorize or prescribe any implementation, data model or architecture change in AIRA Django. All copied files are byte-identical to their originals (checksums in `SOURCE_MANIFEST.md`); nothing was rewritten, simplified, run or tested for this package.

Original directory structure is preserved under every section (for example `calculation_engine/functions/src/attendance/calc/engine.ts`). `SOURCE_MANIFEST.md` maps every file to its original path and purpose. A file needed by several areas is copied into each.

## Package map
| Folder | Contents |
|---|---|
| `calculation_engine/` | TypeScript v2 engine (`functions/src/attendance/calc/*`), plus the Dart on-phone provisional calculator (display only, not authoritative) |
| `device_security/` | Kotlin Keystore/proof code (`.../device/*`), TypeScript device flow/crypto/authorize/batch proof (`functions/src/devices/*`), Dart contracts, crypto tests |
| `attendance_ingestion/` | Ingestion service, validation, policy constants, rate limits, office/eligibility/device dependencies and tests |
| `android_contracts/` | Kotlin and Dart models, transport, sync engine, delivery queue, schema, monitoring config; sync/ownership tests |
| `geofencing/` | Registration, transition processing, presence machine, boot recovery, location policy, manifest, geofencing docs and tests |
| `aggregation/` | Daily summary aggregation, durable work tracking, triggers, scripts, tests |
| `corrections/` | Correction model, preview/apply/reverse/acknowledge, effective timeline, tests, Dart wire |
| `notifications/` | Local attendance notifications (native + Dart). **There is no FCM** |
| `test_vectors/` | JSON wire fixtures and the files holding the published crypto vector |
| `calculation_tests/` | Engine, eligibility and corrections tests, Dart local-calculator tests |
| `documentation/` | Design documents, rules and indexes |

## 1. Behavior that must be preserved (as implemented today)
- **Events are untrusted and immutable evidence.** Device clocks and locations are untrusted (`ingest_policy.ts`). Original events are kept; corrections are separate records that never rewrite events.
- **Event contract (native, no values added or renamed):** types `CHECK_IN`/`CHECK_OUT`; sources `GEOFENCE_TRANSITION`, `INITIAL_LOCATION_CHECK`, `BOOT_RECONCILIATION`; classifications `BOUNDARY_TRANSITION`, `INITIAL_PRESENCE`, `RECONCILIATION`. Valid combinations: `validCombination` in `ingest_policy.ts`.
- **Ingestion limits and tolerances** (all in `ingest_policy.ts`): batch ≤ 50 events, request ≤ 128 KiB, 30 requests / 1000 events per 5 minutes, 5000 events per day, clock-skew tolerance 10 minutes, no minimum before 2025-01-01, maximum event age 400 days, low-accuracy threshold 500 m, implausible accuracy > 10 000 m, boundary slack `max(100 m, 25% of radius)`.
- **Per-event outcomes, idempotency, duplicates, flags and error codes:** see `ingest_service.ts`, `ingest_validation.ts` and their tests. Acknowledgment semantics: the phone removes a queue row only on a per-event server acknowledgment (`SyncEngine.kt`, `DeliveryQueue.kt`, `SyncEngineTest.kt`).
- **Evidence tiers, open intervals, repeated/missing transitions, review flags, overnight and timezone handling, eligibility and office history:** implemented in `calculation_engine/functions/src/attendance/calc/` (`types.ts`, `engine.ts`, `flags.ts`, `local_time.ts`, `eligibility_timeline.ts`). Calculation version 2; an ADMIN evidence tier exists for corrections. Rounding/duration semantics are defined in the code and `documentation/docs/architecture/daily_attendance_calculation.md`; read them rather than re-deriving.
- **Signed upload batch (v2), shared byte-for-byte by Kotlin and TypeScript:** `device_security/.../DeviceProof.kt` and `batch_proof.ts`. Rules are in `documentation/docs/architecture/device_binding.md` §8.3: events sorted by `id`; one line per event, fields joined by `|`, lines joined by a single `\n` with no trailing newline; absent numbers written as `-`; doubles encoded as 16 lowercase hex digits of the IEEE-754 big-endian bits (widened floats keep their widened value); message `geo-attendance-ingest-v2\n<uid>\n<fingerprint>\n<sha256 hex of canonical>`; ECDSA P-256 over SHA-256, DER signature; fingerprint = SHA-256 hex of the SPKI DER of the public key. `attempt` is deliberately not signed. Field order is exactly as in the document's canonical example and in the code, which is authoritative.
- **Device lifecycle:** challenge-response enrollment, one registered device per employee, `authVersion` bumps on revocation/replacement, period history so late uploads from a former device are accepted but flagged `LATE_UPLOAD_AFTER_DEVICE_REVOCATION`, fail-closed enforcement. Details: `device_binding.md` and `functions/src/devices/*`.
- **Aggregation:** dirty-marker work records with epoch fencing and retry, scheduled reconcile, day closure, corrected summaries authoritative (`aggregation/` and `attendance_aggregation.md`).
- **Corrections:** preview then apply with stale-preview protection, reversal, review acknowledgment, audit history (`corrections/`).
- **Phone behavior:** local durable SQLite queue, offline events keep their original owner (`OwnershipProcessorTest.kt`), WorkManager retries, blocked-auth parking, geofence generation/registration, boot and app-update recovery.

## 2. Firebase-specific parts that require adaptation
- `functions/src/core/runtime.ts` and every `*.ts` that imports it (Firestore access, transactions, server timestamps).
- All `callables.ts` files and `functions/src/index.ts` wiring (Firebase callable protocol, `request.auth`).
- **Sign-in with a custom token:** `completeDeviceAuth` in `functions/src/devices/employee_flow.ts` mints a Firebase custom token carrying `dev` (fingerprint) and `dv` (authVersion) claims; Dart `custom_token_sign_in.dart`, `callable_device_auth_service.dart`; Kotlin `NativeFirebase.kt`, `NativeSessionProvider.kt`, `CallableAttendanceTransport.kt`, `NativeFirebaseConfig.kt`. The reusable cryptographic logic (key generation, SPKI/fingerprint, challenge signing, ECDSA verification, batch proof) is in `crypto.ts`, `batch_proof.ts`, `DeviceIdentity.kt`, `DeviceProof.kt`, `AndroidKeystoreBackend.kt`. No Django authentication mechanism is proposed here.
- `firestore.rules` and `firestore.indexes.json` (authorization, immutability, TTL, composite indexes).
- Triggers (`aggregation/triggers.ts`, `corrections/triggers.ts`) and the scheduled reconcile.
- Rate limiting and challenge storage use Firestore collections.

## 3. Android contracts to keep compatible or version explicitly
Ingest request/response models (`AttendanceRequest.kt`, `AttendanceResponse.kt`, `SyncTransport.kt`), event field set and enums above, `deviceProof` structure, office config (`office_config.dart`, `OfficeConfig` fields incl. `officeConfigVersion`), `registrationGeneration`, monitoring modes (`MonitoringConfig.kt`), device enrollment/authentication result states, queue schema (`GeofenceSchema.kt`). The signed canonical format is versioned (`geo-attendance-ingest-v2`); any change needs a new version string and a transition plan.

## 4. Notifications and FCM
Attendance notifications are local, created on the phone after a native detection (`notifications/`). **FCM does not exist** in this implementation (no `firebase_messaging` dependency, no token registration). `location_reliability.md` records FCM as a deferred, design-only idea; there is no FCM contract to preserve.

## 5. Known limitations and discrepancies
- No standalone calculation fixture files exist. Expected results live inside test assertions (`calculation_tests/`, `aggregation/functions/test/`, `corrections/functions/test/`). Only these have standalone JSON fixtures: correction wire (`test_vectors/.../correction_wire/`) and device wire (`test_vectors/.../device_binding/fixtures/`). The batch-proof vector is a constant inside `functions/test/device_crypto.test.ts` and in `DeviceProofTest.kt`, with the human-readable form in `device_binding.md` §8.3.
- **The vector in `device_binding.md` §8.3 and the tests contains a fixed P-256 private key. It is a published, synthetic, test-only key (uid `uidVec1`, project `demo-geo-attendance`, emulator environment), not a production credential.**
- `NativeAuthTest.kt` contains the documented placeholder `AIzaSyDemoEmulatorNotARealKey0123456789` (not a real key).
- `*.spec.ts` aggregation/correction tests require the Firebase emulator; this package contains no way to run them and none was run for this task.
- Some documents mention the pilot employee codes (EM01, EM03) and screenshots; they are pseudonymous codes, no names or contact data. Several documents carry dated production notes and are historical.
- Tests reference helper files outside this package (Flutter app test utilities, `firebase.json`, emulator seed scripts) which were not copied.
- `calculation_engine` TypeScript runs on Node 22 per `functions/package.json`.
- Some docs predate later changes (e.g. the device-binding doc states "Section 7 supersedes sections 3 and 5"); the code is the authority where they differ.
- Local Dart calculator is provisional presentation logic, not the authoritative server calculation.

## 6. Missing or intentionally excluded
- Firebase credentials, `firebase_options.dart`, `google-services.json`, keystores, production exports and emulator export directories, employee data.
- IAM/production-operations incident documents (device auth IAM, missing-index incident, deployment backups) which contain live production state.
- Flutter UI screens and administrator presentation code, except where a contract file is needed.
- Cloud Functions for employee/office administration beyond the files needed as dependencies are included as `employees/` and `office/` files for dependency completeness only.

## 7. Unresolved AIRA-specific decisions (not made here)
Identity/authentication model and session claims for the Django backend, how device binding relates to AIRA users, data storage, durable work/queue mechanism and concurrency strategy, retention, rate-limit storage, timezone/office model, correction authorization roles, migration/versioning of the Android contract, and any App Check/attestation policy. These must be decided by AIRA's owners and the Django team.
