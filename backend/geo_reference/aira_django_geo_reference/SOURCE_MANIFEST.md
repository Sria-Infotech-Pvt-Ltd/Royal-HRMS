# Source manifest

Every copied file, its original repository path (relative to the Geo Attendance repo root), purpose and SHA-256 of the original. Copies are byte-identical to the originals; no redactions were needed or applied. The same file may appear in more than one section when more than one area depends on it. Under each section the original directory structure is preserved.


## aggregation/

| Original path | Copied to | Purpose | SHA-256 |
|---|---|---|---|
| `docs/architecture/attendance_aggregation.md` | `aggregation/docs/architecture/attendance_aggregation.md` | Aggregation design | `73ec94babcf3212e…` |
| `docs/architecture/attendance_engine_closure.md` | `aggregation/docs/architecture/attendance_engine_closure.md` | Day closure | `95d492082e2f0851…` |
| `functions/src/attendance/aggregation/logic.ts` | `aggregation/functions/src/attendance/aggregation/logic.ts` | Daily summary generation, durable work tracking, triggers, concurrency/epoch fencing, day closure | `8bb6a6115519b52b…` |
| `functions/src/attendance/aggregation/service.ts` | `aggregation/functions/src/attendance/aggregation/service.ts` | Daily summary generation, durable work tracking, triggers, concurrency/epoch fencing, day closure | `17842925bc8ea925…` |
| `functions/src/attendance/aggregation/triggers.ts` | `aggregation/functions/src/attendance/aggregation/triggers.ts` | Daily summary generation, durable work tracking, triggers, concurrency/epoch fencing, day closure | `0a58e260d643baf3…` |
| `functions/src/core/authorization.ts` | `aggregation/functions/src/core/authorization.ts` | Shared helpers | `1cbd38df69cceee9…` |
| `functions/src/core/errors.ts` | `aggregation/functions/src/core/errors.ts` | Shared helpers | `bd5746aee315b59b…` |
| `functions/src/core/runtime.ts` | `aggregation/functions/src/core/runtime.ts` | Shared helpers | `42ccd16b068d1879…` |
| `functions/src/core/validation.ts` | `aggregation/functions/src/core/validation.ts` | Shared helpers | `c55946bb2205a095…` |
| `functions/src/scripts/migrate_employee_eligibility.ts` | `aggregation/functions/src/scripts/migrate_employee_eligibility.ts` | Eligibility migration script | `786bf70bb785abe3…` |
| `functions/src/scripts/migrate_office_history.ts` | `aggregation/functions/src/scripts/migrate_office_history.ts` | Office history migration script | `bd0ce29b778f6e60…` |
| `functions/src/scripts/recalculate_daily_attendance.ts` | `aggregation/functions/src/scripts/recalculate_daily_attendance.ts` | Recalculation script | `4251ad9e7a6d2e03…` |
| `functions/test/aggregation_direct.spec.ts` | `aggregation/functions/test/aggregation_direct.spec.ts` | Aggregation tests (emulator) | `0fc1eede4526ad78…` |
| `functions/test/aggregation_equivalence.spec.ts` | `aggregation/functions/test/aggregation_equivalence.spec.ts` | Aggregation equivalence (emulator) | `62a6d855e75fc11e…` |
| `functions/test/aggregation_logic.test.ts` | `aggregation/functions/test/aggregation_logic.test.ts` | Aggregation logic tests | `b0b42fa0ce0c5e4f…` |
| `functions/test/aggregation_perf.spec.ts` | `aggregation/functions/test/aggregation_perf.spec.ts` | Aggregation performance tests | `8f9de21c431229fd…` |
| `functions/test/aggregation_reliability.spec.ts` | `aggregation/functions/test/aggregation_reliability.spec.ts` | Reliability/retry/fencing tests | `2bd2b22178f285a4…` |
| `functions/test/aggregation_support.ts` | `aggregation/functions/test/aggregation_support.ts` | Aggregation test support | `b2af732974a1ab76…` |
| `functions/test/aggregation_triggers.test.ts` | `aggregation/functions/test/aggregation_triggers.test.ts` | Trigger tests | `3f28ca2ab96e9bef…` |
| `functions/test/aggregation_triggers_perf.test.ts` | `aggregation/functions/test/aggregation_triggers_perf.test.ts` | Trigger performance tests | `3f1dcbd51bf38246…` |
| `functions/test/recalculate_daily_attendance.test.ts` | `aggregation/functions/test/recalculate_daily_attendance.test.ts` | Recalculation tests | `c39e85ac958cfd70…` |
| `functions/test/support.ts` | `aggregation/functions/test/support.ts` | Shared backend test support | `3501d4417535939a…` |

## android_contracts/

| Original path | Copied to | Purpose | SHA-256 |
|---|---|---|---|
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/AttendanceRequest.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/AttendanceRequest.kt` | Native ingest request model and canonical batch | `565f64b75f36c39f…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/AttendanceResponse.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/AttendanceResponse.kt` | Native ingest response/outcome model | `61e8bbd8c19f29d3…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/CallableAttendanceTransport.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/CallableAttendanceTransport.kt` | Firebase callable transport (Firebase-specific) | `2dffed150d2195f1…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/DeliveryQueue.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/DeliveryQueue.kt` | Durable SQLite delivery queue | `8ccc389eb67b12f0…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/EmployeeProfile.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/EmployeeProfile.kt` | Native employee profile/ownership | `36cb912b0ed22b77…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceSchema.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceSchema.kt` | Local SQLite schema and migrations | `12c2eeb25dd010b9…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceStore.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceStore.kt` | Local persistence incl. ownership | `c570e87b25f394a2…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/MonitoringConfig.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/MonitoringConfig.kt` | Monitoring configuration and modes | `0793b1d6a17f5ad1…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/MonitoringPolicy.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/MonitoringPolicy.kt` | Monitoring policy | `645a8c3ac167e485…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/NativeFirebase.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/NativeFirebase.kt` | Native Firebase access (Firebase-specific) | `c2d9e0597dc02316…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/NativeFirebaseConfig.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/NativeFirebaseConfig.kt` | Native Firebase config (non-secret descriptor, Firebase-specific) | `0518de924dd3065e…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/NativeSessionProvider.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/NativeSessionProvider.kt` | Native session provider (Firebase-specific) | `9e80bea58c852cd4…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SessionFailure.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SessionFailure.kt` | Native session failure classification | `93900649c45d77dd…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SyncEngine.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SyncEngine.kt` | Upload/ack/retry/block state handling | `11f13f8db8964a94…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SyncScheduler.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SyncScheduler.kt` | WorkManager scheduling and backoff | `1f4a948528ab7e67…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SyncTransport.kt` | `android_contracts/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SyncTransport.kt` | Transport interface and results | `1744f8bbe1cd7f4d…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/DeliveryQueueTest.kt` | `android_contracts/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/DeliveryQueueTest.kt` | Queue tests | `9fcf545c4cf03a2f…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceSchemaMigrationTest.kt` | `android_contracts/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceSchemaMigrationTest.kt` | Schema migration tests | `34d084c5e8a0f882…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/JdbcSqlDb.kt` | `android_contracts/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/JdbcSqlDb.kt` | Test SQL adapter | `8501771e651691e4…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/NativeAuthTest.kt` | `android_contracts/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/NativeAuthTest.kt` | Native auth classification tests | `099d244bd9dea9da…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/OwnershipProcessorTest.kt` | `android_contracts/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/OwnershipProcessorTest.kt` | Offline event ownership tests | `4c28e2fcf6cd16e9…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/QueueTestSupport.kt` | `android_contracts/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/QueueTestSupport.kt` | Test support | `e668f29dc0cca035…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/SchemaV3Test.kt` | `android_contracts/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/SchemaV3Test.kt` | Schema tests | `5bfad8612de84912…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/SyncEngineTest.kt` | `android_contracts/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/SyncEngineTest.kt` | Sync/ack/retry tests | `00ae0dbb053ca220…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/TransportTest.kt` | `android_contracts/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/TransportTest.kt` | Transport mapping tests | `6110d048c5714b11…` |
| `lib/features/attendance/data/attendance_event_mapper.dart` | `android_contracts/lib/features/attendance/data/attendance_event_mapper.dart` | Event wire mapping | `15d552534253f273…` |
| `lib/features/attendance/data/daily_attendance_mapper.dart` | `android_contracts/lib/features/attendance/data/daily_attendance_mapper.dart` | Daily summary wire mapping | `d4a57213445e88dd…` |
| `lib/features/attendance/domain/attendance_event.dart` | `android_contracts/lib/features/attendance/domain/attendance_event.dart` | Dart attendance event model, types, classifications | `5292460672a03aad…` |
| `lib/features/attendance/domain/daily_attendance.dart` | `android_contracts/lib/features/attendance/domain/daily_attendance.dart` | Daily summary contract | `d94e3691c07c6119…` |
| `lib/features/device_binding/data/device_wire.dart` | `android_contracts/lib/features/device_binding/data/device_wire.dart` | Device wire contracts | `655fde2f8b11b2ac…` |
| `lib/features/device_binding/domain/device_admin_repository.dart` | `android_contracts/lib/features/device_binding/domain/device_admin_repository.dart` | Device binding contracts | `6607735a1229c332…` |
| `lib/features/device_binding/domain/device_auth_service.dart` | `android_contracts/lib/features/device_binding/domain/device_auth_service.dart` | Device binding contracts | `a07683821c06da67…` |
| `lib/features/device_binding/domain/device_models.dart` | `android_contracts/lib/features/device_binding/domain/device_models.dart` | Device binding contracts | `38901b4d2116fbab…` |
| `lib/features/device_binding/domain/device_session.dart` | `android_contracts/lib/features/device_binding/domain/device_session.dart` | Device binding contracts | `2e857832f1da6e39…` |
| `lib/features/device_binding/domain/device_session_claims.dart` | `android_contracts/lib/features/device_binding/domain/device_session_claims.dart` | Device binding contracts | `9f43a882630eff8a…` |
| `lib/features/geofencing/data/device_permission_gateway.dart` | `android_contracts/lib/features/geofencing/data/device_permission_gateway.dart` | Dart-native bridge mapping/repository | `b857ec89cb30daa2…` |
| `lib/features/geofencing/data/native_geofence_mapper.dart` | `android_contracts/lib/features/geofencing/data/native_geofence_mapper.dart` | Dart-native bridge mapping/repository | `66642d8523b47ad4…` |
| `lib/features/geofencing/data/native_geofence_repository.dart` | `android_contracts/lib/features/geofencing/data/native_geofence_repository.dart` | Dart-native bridge mapping/repository | `7dd93cbd01eae1f9…` |
| `lib/features/geofencing/data/native_session_diagnostics.dart` | `android_contracts/lib/features/geofencing/data/native_session_diagnostics.dart` | Dart-native bridge mapping/repository | `eb7f083b4bf3aa0e…` |
| `lib/features/geofencing/data/platform_location_services_gateway.dart` | `android_contracts/lib/features/geofencing/data/platform_location_services_gateway.dart` | Dart-native bridge mapping/repository | `563572d1c123066c…` |
| `lib/features/geofencing/domain/geofence_models.dart` | `android_contracts/lib/features/geofencing/domain/geofence_models.dart` | Geofence models/validators/repository contracts | `5599a65f1666cd1c…` |
| `lib/features/geofencing/domain/geofence_repository.dart` | `android_contracts/lib/features/geofencing/domain/geofence_repository.dart` | Geofence models/validators/repository contracts | `5c5664408ec88158…` |
| `lib/features/geofencing/domain/geofence_validators.dart` | `android_contracts/lib/features/geofencing/domain/geofence_validators.dart` | Geofence models/validators/repository contracts | `6aed6812cf109718…` |
| `lib/features/geofencing/domain/location_services_gateway.dart` | `android_contracts/lib/features/geofencing/domain/location_services_gateway.dart` | Geofence models/validators/repository contracts | `f7beae18e340bc9c…` |
| `lib/features/geofencing/domain/permission_gateway.dart` | `android_contracts/lib/features/geofencing/domain/permission_gateway.dart` | Geofence models/validators/repository contracts | `8cd9449c452f8d13…` |
| `lib/features/monitoring/domain/monitoring_eligibility.dart` | `android_contracts/lib/features/monitoring/domain/monitoring_eligibility.dart` | Monitoring eligibility and upload view | `d7f92884d0ca16b9…` |
| `lib/features/monitoring/domain/upload_view.dart` | `android_contracts/lib/features/monitoring/domain/upload_view.dart` | Monitoring eligibility and upload view | `6bf7e004fda0daa1…` |
| `lib/features/monitoring/presentation/cubit/attendance_monitoring_coordinator.dart` | `android_contracts/lib/features/monitoring/presentation/cubit/attendance_monitoring_coordinator.dart` | Monitoring coordination and sync lifecycle | `e259652c00f69094…` |
| `lib/features/office/data/office_config_mapper.dart` | `android_contracts/lib/features/office/data/office_config_mapper.dart` | Office config wire mapping | `f89ecb03ad2fcb3b…` |
| `lib/features/office/domain/office_config.dart` | `android_contracts/lib/features/office/domain/office_config.dart` | Office config contract | `0d617d77a41c602d…` |
| `lib/features/office/domain/office_draft.dart` | `android_contracts/lib/features/office/domain/office_draft.dart` | Office config contract | `df4dc740bf3bf284…` |
| `lib/features/office/domain/office_location_provider.dart` | `android_contracts/lib/features/office/domain/office_location_provider.dart` | Office config contract | `6729f0b0cbc04a02…` |
| `lib/features/office/domain/office_repository.dart` | `android_contracts/lib/features/office/domain/office_repository.dart` | Office config contract | `543a6e8f3e0cbb5c…` |
| `lib/features/office/domain/office_validation.dart` | `android_contracts/lib/features/office/domain/office_validation.dart` | Office config contract | `9038c549748e4026…` |

## attendance_ingestion/

| Original path | Copied to | Purpose | SHA-256 |
|---|---|---|---|
| `functions/src/attendance/callables.ts` | `attendance_ingestion/functions/src/attendance/callables.ts` | Firebase callable wrapper for ingestAttendanceEvents (Firebase-specific) | `b1c252f22b4805f7…` |
| `functions/src/attendance/ingest_policy.ts` | `attendance_ingestion/functions/src/attendance/ingest_policy.ts` | Ingestion constants/limits/flags/error codes | `827bc428330aac52…` |
| `functions/src/attendance/ingest_service.ts` | `attendance_ingestion/functions/src/attendance/ingest_service.ts` | Ingestion pipeline: ownership, batch handling, idempotency, duplicates/conflicts, eligibility, per-event outcomes | `6003f3c7d8f1bb91…` |
| `functions/src/attendance/ingest_validation.ts` | `attendance_ingestion/functions/src/attendance/ingest_validation.ts` | Request and event validation, timestamp and location/accuracy checks | `87d4062dbc566304…` |
| `functions/src/attendance/rate_limit.ts` | `attendance_ingestion/functions/src/attendance/rate_limit.ts` | Ingestion rate limiting (Firestore-backed) | `9f5894360bb4dd2f…` |
| `functions/src/core/authorization.ts` | `attendance_ingestion/functions/src/core/authorization.ts` | Shared error/authorization/runtime/validation helpers | `1cbd38df69cceee9…` |
| `functions/src/core/errors.ts` | `attendance_ingestion/functions/src/core/errors.ts` | Shared error/authorization/runtime/validation helpers | `bd5746aee315b59b…` |
| `functions/src/core/runtime.ts` | `attendance_ingestion/functions/src/core/runtime.ts` | Shared error/authorization/runtime/validation helpers | `42ccd16b068d1879…` |
| `functions/src/core/validation.ts` | `attendance_ingestion/functions/src/core/validation.ts` | Shared error/authorization/runtime/validation helpers | `c55946bb2205a095…` |
| `functions/src/devices/authorize.ts` | `attendance_ingestion/functions/src/devices/authorize.ts` | Historical device authorization check used by ingestion | `936b591c45ff48e6…` |
| `functions/src/devices/batch_proof.ts` | `attendance_ingestion/functions/src/devices/batch_proof.ts` | Batch proof verification used by ingestion | `c796e1ff37e6e6d9…` |
| `functions/src/devices/crypto.ts` | `attendance_ingestion/functions/src/devices/crypto.ts` | Crypto primitives used by batch proof | `40a1921209807654…` |
| `functions/src/devices/model.ts` | `attendance_ingestion/functions/src/devices/model.ts` | Device records model | `46768017fa253719…` |
| `functions/src/employees/callables.ts` | `attendance_ingestion/functions/src/employees/callables.ts` | Employee callables and shared helpers imported by ingestion/aggregation (Firebase-specific) | `df45e6c5eda9290e…` |
| `functions/src/employees/eligibility.ts` | `attendance_ingestion/functions/src/employees/eligibility.ts` | Employee eligibility history model used at ingestion and calculation | `a14d7131f64436b1…` |
| `functions/src/employees/eligibility_migration.ts` | `attendance_ingestion/functions/src/employees/eligibility_migration.ts` | Eligibility history backfill logic | `421eacb3bf6a0920…` |
| `functions/src/employees/employee_service.ts` | `attendance_ingestion/functions/src/employees/employee_service.ts` | Employee service (eligibility transitions) | `1d768a8c3ffbd0f7…` |
| `functions/src/office/callables.ts` | `attendance_ingestion/functions/src/office/callables.ts` | Office callables (Firebase-specific) | `00aa1eac46bde40a…` |
| `functions/src/office/office_service.ts` | `attendance_ingestion/functions/src/office/office_service.ts` | Office configuration and history (historical office lookup) | `a61eb3a66551d417…` |
| `functions/test/callables.test.ts` | `attendance_ingestion/functions/test/callables.test.ts` | Callable authorization tests | `89397ca491e05eac…` |
| `functions/test/employee_service.test.ts` | `attendance_ingestion/functions/test/employee_service.test.ts` | Employee service tests | `6013d2a850a20c43…` |
| `functions/test/ingest_callables.test.ts` | `attendance_ingestion/functions/test/ingest_callables.test.ts` | Ingest callable tests | `dd1e03e0ed9b1a81…` |
| `functions/test/ingest_service.test.ts` | `attendance_ingestion/functions/test/ingest_service.test.ts` | Ingestion service tests | `adf4710049ffd7e2…` |
| `functions/test/ingest_validation.test.ts` | `attendance_ingestion/functions/test/ingest_validation.test.ts` | Ingestion validation tests | `1e126c4778b31140…` |
| `functions/test/office_service.test.ts` | `attendance_ingestion/functions/test/office_service.test.ts` | Office history tests | `55ed35a064387223…` |
| `functions/test/support.ts` | `attendance_ingestion/functions/test/support.ts` | Shared backend test support (fakes) | `3501d4417535939a…` |
| `functions/test/validation.test.ts` | `attendance_ingestion/functions/test/validation.test.ts` | Shared validation tests | `617293ab803f13b2…` |

## calculation_engine/

| Original path | Copied to | Purpose | SHA-256 |
|---|---|---|---|
| `functions/package.json` | `calculation_engine/functions/package.json` | Backend dependency versions and scripts (no secrets) | `f2bf367093449de5…` |
| `functions/src/attendance/calc/eligibility_timeline.ts` | `calculation_engine/functions/src/attendance/calc/eligibility_timeline.ts` | TypeScript v2 daily attendance calculation engine (types, engine, flags, local-time/date boundaries, eligibility timeline, barrel) | `e8a7492aa32abbf3…` |
| `functions/src/attendance/calc/engine.ts` | `calculation_engine/functions/src/attendance/calc/engine.ts` | TypeScript v2 daily attendance calculation engine (types, engine, flags, local-time/date boundaries, eligibility timeline, barrel) | `a7a39adde7cd13d0…` |
| `functions/src/attendance/calc/flags.ts` | `calculation_engine/functions/src/attendance/calc/flags.ts` | TypeScript v2 daily attendance calculation engine (types, engine, flags, local-time/date boundaries, eligibility timeline, barrel) | `bb1bd95a468cf13d…` |
| `functions/src/attendance/calc/index.ts` | `calculation_engine/functions/src/attendance/calc/index.ts` | TypeScript v2 daily attendance calculation engine (types, engine, flags, local-time/date boundaries, eligibility timeline, barrel) | `ec4b1519f282386a…` |
| `functions/src/attendance/calc/local_time.ts` | `calculation_engine/functions/src/attendance/calc/local_time.ts` | TypeScript v2 daily attendance calculation engine (types, engine, flags, local-time/date boundaries, eligibility timeline, barrel) | `0368c2377ee4bc4b…` |
| `functions/src/attendance/calc/types.ts` | `calculation_engine/functions/src/attendance/calc/types.ts` | TypeScript v2 daily attendance calculation engine (types, engine, flags, local-time/date boundaries, eligibility timeline, barrel) | `8c5c63e1fc456dee…` |
| `functions/tsconfig.json` | `calculation_engine/functions/tsconfig.json` | TypeScript compiler settings | `18d4f63d2cf13eea…` |
| `lib/core/utils/office_time.dart` | `calculation_engine/lib/core/utils/office_time.dart` | Dart office-timezone helpers | `297db6b4058035f6…` |
| `lib/features/attendance/domain/attendance_figures.dart` | `calculation_engine/lib/features/attendance/domain/attendance_figures.dart` | Dart figures/state model used by the local calculator and dashboards | `0ae5dba6791c5587…` |
| `lib/features/attendance/domain/local_attendance_calculator.dart` | `calculation_engine/lib/features/attendance/domain/local_attendance_calculator.dart` | Dart on-phone provisional calculator (mirrors server semantics for display only; not authoritative) | `2442241d63cb15ad…` |

## calculation_tests/

| Original path | Copied to | Purpose | SHA-256 |
|---|---|---|---|
| `functions/test/corrections_engine.test.ts` | `calculation_tests/functions/test/corrections_engine.test.ts` | Corrections/reversals with the engine | `74c344eae244eaef…` |
| `functions/test/daily_attendance_calc.test.ts` | `calculation_tests/functions/test/daily_attendance_calc.test.ts` | Engine tests: normal, multiple visits, breaks, missing checkout, repeats, overnight, delayed, unverified, accuracy, config changes | `4f0b6ddaf9d7e695…` |
| `functions/test/eligibility_history.test.ts` | `calculation_tests/functions/test/eligibility_history.test.ts` | Eligibility history tests | `7292e3ff56c18247…` |
| `functions/test/support.ts` | `calculation_tests/functions/test/support.ts` | Shared backend test support | `3501d4417535939a…` |
| `test/features/attendance/domain/attendance_status_test.dart` | `calculation_tests/test/features/attendance/domain/attendance_status_test.dart` | Status derivation tests | `08c7383b91e986ee…` |
| `test/features/attendance/domain/local_attendance_calculator_test.dart` | `calculation_tests/test/features/attendance/domain/local_attendance_calculator_test.dart` | Dart local calculator tests | `6bc308f91360d5e9…` |
| `test/features/attendance/support/fakes.dart` | `calculation_tests/test/features/attendance/support/fakes.dart` | Dart test builders | `270ed25447e86539…` |

## corrections/

| Original path | Copied to | Purpose | SHA-256 |
|---|---|---|---|
| `docs/architecture/attendance_correction.md` | `corrections/docs/architecture/attendance_correction.md` | Correction design | `b6a12055427ccd6c…` |
| `functions/src/corrections/callables.ts` | `corrections/functions/src/corrections/callables.ts` | Correction model, preview/apply/reverse/acknowledge, effective timeline, loader, triggers (callables.ts/triggers.ts Firebase-specific) | `0d117d7ecc41a08d…` |
| `functions/src/corrections/compute.ts` | `corrections/functions/src/corrections/compute.ts` | Correction model, preview/apply/reverse/acknowledge, effective timeline, loader, triggers (callables.ts/triggers.ts Firebase-specific) | `39b0a7aa7e02b838…` |
| `functions/src/corrections/effective.ts` | `corrections/functions/src/corrections/effective.ts` | Correction model, preview/apply/reverse/acknowledge, effective timeline, loader, triggers (callables.ts/triggers.ts Firebase-specific) | `f75a07b29e3c8401…` |
| `functions/src/corrections/loader.ts` | `corrections/functions/src/corrections/loader.ts` | Correction model, preview/apply/reverse/acknowledge, effective timeline, loader, triggers (callables.ts/triggers.ts Firebase-specific) | `ffe301e5b4a3a80e…` |
| `functions/src/corrections/model.ts` | `corrections/functions/src/corrections/model.ts` | Correction model, preview/apply/reverse/acknowledge, effective timeline, loader, triggers (callables.ts/triggers.ts Firebase-specific) | `51d51cb1732ac1d7…` |
| `functions/src/corrections/service.ts` | `corrections/functions/src/corrections/service.ts` | Correction model, preview/apply/reverse/acknowledge, effective timeline, loader, triggers (callables.ts/triggers.ts Firebase-specific) | `4b0d6589880ce773…` |
| `functions/src/corrections/triggers.ts` | `corrections/functions/src/corrections/triggers.ts` | Correction model, preview/apply/reverse/acknowledge, effective timeline, loader, triggers (callables.ts/triggers.ts Firebase-specific) | `4eb68a6c137a5807…` |
| `functions/test/corrections_callables.test.ts` | `corrections/functions/test/corrections_callables.test.ts` | Correction callable tests | `e27e1770969b9e44…` |
| `functions/test/corrections_engine.test.ts` | `corrections/functions/test/corrections_engine.test.ts` | Correction engine tests | `74c344eae244eaef…` |
| `functions/test/corrections_service.spec.ts` | `corrections/functions/test/corrections_service.spec.ts` | Correction service tests (emulator) | `828f483b7b8b7a2d…` |
| `functions/test/support.ts` | `corrections/functions/test/support.ts` | Shared backend test support | `3501d4417535939a…` |
| `lib/features/attendance/data/correction_wire.dart` | `corrections/lib/features/attendance/data/correction_wire.dart` | Dart correction wire mapping | `36499a6367650ca6…` |
| `lib/features/attendance/domain/attendance_correction.dart` | `corrections/lib/features/attendance/domain/attendance_correction.dart` | Dart correction contract | `08280612b6c0abb2…` |

## device_security/

| Original path | Copied to | Purpose | SHA-256 |
|---|---|---|---|
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/device/AndroidKeystoreBackend.kt` | `device_security/android/app/src/main/kotlin/com/sriainfotech/geoattendance/device/AndroidKeystoreBackend.kt` | Android Keystore key generation, public key/fingerprint, challenge signing, batch proof (Kotlin) | `07037ca21d3a43a0…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/device/DeviceIdentity.kt` | `device_security/android/app/src/main/kotlin/com/sriainfotech/geoattendance/device/DeviceIdentity.kt` | Android Keystore key generation, public key/fingerprint, challenge signing, batch proof (Kotlin) | `0065156a826a6049…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/device/DeviceIdentityPlugin.kt` | `device_security/android/app/src/main/kotlin/com/sriainfotech/geoattendance/device/DeviceIdentityPlugin.kt` | Android Keystore key generation, public key/fingerprint, challenge signing, batch proof (Kotlin) | `015c8cb7514d814a…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/device/DeviceProof.kt` | `device_security/android/app/src/main/kotlin/com/sriainfotech/geoattendance/device/DeviceProof.kt` | Android Keystore key generation, public key/fingerprint, challenge signing, batch proof (Kotlin) | `7a79cc6ab3af918e…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/device/DeviceIdentityTest.kt` | `device_security/android/app/src/test/kotlin/com/sriainfotech/geoattendance/device/DeviceIdentityTest.kt` | Kotlin tests for key identity and batch proof | `15b40df7d663cb75…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/device/DeviceProofTest.kt` | `device_security/android/app/src/test/kotlin/com/sriainfotech/geoattendance/device/DeviceProofTest.kt` | Kotlin tests for key identity and batch proof | `7cb6400193996657…` |
| `functions/src/core/authorization.ts` | `device_security/functions/src/core/authorization.ts` | Shared error/authorization/runtime/validation helpers required by device and ingestion code (runtime.ts is Firestore-bound) | `1cbd38df69cceee9…` |
| `functions/src/core/errors.ts` | `device_security/functions/src/core/errors.ts` | Shared error/authorization/runtime/validation helpers required by device and ingestion code (runtime.ts is Firestore-bound) | `bd5746aee315b59b…` |
| `functions/src/core/runtime.ts` | `device_security/functions/src/core/runtime.ts` | Shared error/authorization/runtime/validation helpers required by device and ingestion code (runtime.ts is Firestore-bound) | `42ccd16b068d1879…` |
| `functions/src/core/validation.ts` | `device_security/functions/src/core/validation.ts` | Shared error/authorization/runtime/validation helpers required by device and ingestion code (runtime.ts is Firestore-bound) | `c55946bb2205a095…` |
| `functions/src/devices/admin_flow.ts` | `device_security/functions/src/devices/admin_flow.ts` | Device enrollment, challenge-response, authorization/revocation, replacement, batch-proof verification, crypto (TypeScript). employee_flow.ts completeDeviceAuth contains the Firebase-specific custom-token step | `8a6a75721460b06e…` |
| `functions/src/devices/authorize.ts` | `device_security/functions/src/devices/authorize.ts` | Device enrollment, challenge-response, authorization/revocation, replacement, batch-proof verification, crypto (TypeScript). employee_flow.ts completeDeviceAuth contains the Firebase-specific custom-token step | `936b591c45ff48e6…` |
| `functions/src/devices/batch_proof.ts` | `device_security/functions/src/devices/batch_proof.ts` | Device enrollment, challenge-response, authorization/revocation, replacement, batch-proof verification, crypto (TypeScript). employee_flow.ts completeDeviceAuth contains the Firebase-specific custom-token step | `c796e1ff37e6e6d9…` |
| `functions/src/devices/callables.ts` | `device_security/functions/src/devices/callables.ts` | Device enrollment, challenge-response, authorization/revocation, replacement, batch-proof verification, crypto (TypeScript). employee_flow.ts completeDeviceAuth contains the Firebase-specific custom-token step | `43f7c05401146c6f…` |
| `functions/src/devices/crypto.ts` | `device_security/functions/src/devices/crypto.ts` | Device enrollment, challenge-response, authorization/revocation, replacement, batch-proof verification, crypto (TypeScript). employee_flow.ts completeDeviceAuth contains the Firebase-specific custom-token step | `40a1921209807654…` |
| `functions/src/devices/employee_flow.ts` | `device_security/functions/src/devices/employee_flow.ts` | Device enrollment, challenge-response, authorization/revocation, replacement, batch-proof verification, crypto (TypeScript). employee_flow.ts completeDeviceAuth contains the Firebase-specific custom-token step | `4a8394589260af5a…` |
| `functions/src/devices/model.ts` | `device_security/functions/src/devices/model.ts` | Device enrollment, challenge-response, authorization/revocation, replacement, batch-proof verification, crypto (TypeScript). employee_flow.ts completeDeviceAuth contains the Firebase-specific custom-token step | `46768017fa253719…` |
| `functions/test/device_binding.test.ts` | `device_security/functions/test/device_binding.test.ts` | Device binding/authorization/revocation/replacement tests | `54ac0e60381455c4…` |
| `functions/test/device_crypto.test.ts` | `device_security/functions/test/device_crypto.test.ts` | Crypto tests incl. published batch-proof vector (canonical string, message, signature) | `745b597fbd0ccd06…` |
| `functions/test/support.ts` | `device_security/functions/test/support.ts` | Shared backend test support (fakes) | `3501d4417535939a…` |
| `lib/features/device_binding/data/callable_device_admin_repository.dart` | `device_security/lib/features/device_binding/data/callable_device_admin_repository.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `ca65e25b03da013e…` |
| `lib/features/device_binding/data/callable_device_auth_service.dart` | `device_security/lib/features/device_binding/data/callable_device_auth_service.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `a00a9700f922018a…` |
| `lib/features/device_binding/data/custom_token_sign_in.dart` | `device_security/lib/features/device_binding/data/custom_token_sign_in.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `39dcf016b64bbc35…` |
| `lib/features/device_binding/data/device_identity_gateway.dart` | `device_security/lib/features/device_binding/data/device_identity_gateway.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `5cd860c922e43729…` |
| `lib/features/device_binding/data/device_wire.dart` | `device_security/lib/features/device_binding/data/device_wire.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `655fde2f8b11b2ac…` |
| `lib/features/device_binding/domain/device_admin_repository.dart` | `device_security/lib/features/device_binding/domain/device_admin_repository.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `6607735a1229c332…` |
| `lib/features/device_binding/domain/device_auth_service.dart` | `device_security/lib/features/device_binding/domain/device_auth_service.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `a07683821c06da67…` |
| `lib/features/device_binding/domain/device_models.dart` | `device_security/lib/features/device_binding/domain/device_models.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `38901b4d2116fbab…` |
| `lib/features/device_binding/domain/device_session.dart` | `device_security/lib/features/device_binding/domain/device_session.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `2e857832f1da6e39…` |
| `lib/features/device_binding/domain/device_session_claims.dart` | `device_security/lib/features/device_binding/domain/device_session_claims.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `9f43a882630eff8a…` |
| `lib/features/device_binding/presentation/cubit/device_admin_cubits.dart` | `device_security/lib/features/device_binding/presentation/cubit/device_admin_cubits.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `0f9f8b1faae1b9a5…` |
| `lib/features/device_binding/presentation/device_admin_ui.dart` | `device_security/lib/features/device_binding/presentation/device_admin_ui.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `cb7437c2d83139e0…` |
| `lib/features/device_binding/presentation/pages/device_history_page.dart` | `device_security/lib/features/device_binding/presentation/pages/device_history_page.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `cd0c320d36370528…` |
| `lib/features/device_binding/presentation/pages/device_restricted_page.dart` | `device_security/lib/features/device_binding/presentation/pages/device_restricted_page.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `bf96557fac1efb82…` |
| `lib/features/device_binding/presentation/pages/pending_device_changes_page.dart` | `device_security/lib/features/device_binding/presentation/pages/pending_device_changes_page.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `cfd9ffba5650dd40…` |
| `lib/features/device_binding/presentation/widgets/device_format.dart` | `device_security/lib/features/device_binding/presentation/widgets/device_format.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `e3b1e90cb004a457…` |
| `lib/features/device_binding/presentation/widgets/employee_device_card.dart` | `device_security/lib/features/device_binding/presentation/widgets/employee_device_card.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `ae00d50ec6e7073b…` |
| `lib/features/device_binding/presentation/widgets/reason_dialog.dart` | `device_security/lib/features/device_binding/presentation/widgets/reason_dialog.dart` | Dart device-binding contracts, wire mapping and Firebase callable service | `84cafdf55c510c56…` |

## documentation/

| Original path | Copied to | Purpose | SHA-256 |
|---|---|---|---|
| `docs/architecture/attendance_business_rules.md` | `documentation/docs/architecture/attendance_business_rules.md` | Business rules | `b7c0681c28524dd3…` |
| `docs/architecture/attendance_delivery.md` | `documentation/docs/architecture/attendance_delivery.md` | Delivery design | `cc70e977d40d54f8…` |
| `docs/architecture/attendance_ingestion.md` | `documentation/docs/architecture/attendance_ingestion.md` | Ingestion design | `ab28dc3a6a94bcca…` |
| `docs/architecture/attendance_transport.md` | `documentation/docs/architecture/attendance_transport.md` | Transport design | `611af0bfd647d4d6…` |
| `docs/architecture/daily_attendance_calculation.md` | `documentation/docs/architecture/daily_attendance_calculation.md` | Calculation spec | `4d27e906e52271e3…` |
| `docs/architecture/dashboard_read_contract.md` | `documentation/docs/architecture/dashboard_read_contract.md` | Dashboard read contract | `b48d945bff934984…` |
| `docs/architecture/device_binding.md` | `documentation/docs/architecture/device_binding.md` | Device binding and signed batch (canonicalization, vector) | `5e2652c91c075dd8…` |
| `docs/architecture/employee_eligibility_history.md` | `documentation/docs/architecture/employee_eligibility_history.md` | Eligibility history | `38ff618bec978895…` |
| `docs/architecture/native_authentication.md` | `documentation/docs/architecture/native_authentication.md` | Native authentication | `aff274bdfa06ac00…` |
| `docs/architecture/office.md` | `documentation/docs/architecture/office.md` | Office configuration | `ad9bfbcc1f40f4f4…` |
| `docs/firebase_backend.md` | `documentation/docs/firebase_backend.md` | Firebase backend overview | `3ad856fbb57e7f74…` |
| `firestore.indexes.json` | `documentation/firestore.indexes.json` | Firestore composite indexes and TTL (Firebase-specific) | `223f5103df63d961…` |
| `firestore.rules` | `documentation/firestore.rules` | Firestore security rules (Firebase-specific): immutability of events/corrections, ownership, server-only collections | `01b95c4d31389cbc…` |

## geofencing/

| Original path | Copied to | Purpose | SHA-256 |
|---|---|---|---|
| `android/app/src/main/AndroidManifest.xml` | `geofencing/android/app/src/main/AndroidManifest.xml` | Permissions, receivers, services (no secrets) | `664c9aab65789f02…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/AppInfoPlugin.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/AppInfoPlugin.kt` | App info bridge | `508b44669a1c97d9…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/LocalEventsPlugin.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/LocalEventsPlugin.kt` | Native-to-Dart local events bridge | `67e138b977ad9a4c…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/LocationServicesPlugin.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/LocationServicesPlugin.kt` | Location services bridge | `094e35e92f8e81b2…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/MainActivity.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/MainActivity.kt` | Plugin registration and method channel | `42cd51bf134b01af…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/AuthDiagnostics.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/AuthDiagnostics.kt` | Native auth diagnostics | `51601fc826cc9334…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/BootReceiver.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/BootReceiver.kt` | Boot/app-update recovery | `ece78b71a2870dd7…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/DetectionLatencyLog.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/DetectionLatencyLog.kt` | Detection latency log | `56d116254b8f935c…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceManager.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceManager.kt` | Geofence registration, generation, stop/recovery | `ac1e95d6dad6fc96…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceProcessor.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceProcessor.kt` | Boundary transition processing | `57a28c76aac59cc9…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceReceiver.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceReceiver.kt` | Transition broadcast receiver | `f8b906c499c16f68…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/LocalEventBus.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/LocalEventBus.kt` | Local event bus | `b1952ac3a1af7a1a…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/LocationPolicy.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/LocationPolicy.kt` | Location accuracy policy | `97227b0b5faf15c2…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/LocationStateReceiver.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/LocationStateReceiver.kt` | Location services state changes | `32ae9ed77c9d89cd…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/OpGuard.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/OpGuard.kt` | Operation guard | `7e95b42d7066eb3b…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/PresenceMachine.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/PresenceMachine.kt` | Presence state machine / initial presence | `8a405f547850ff27…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/RegistrationDecision.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/RegistrationDecision.kt` | Registration decision logic | `004671ad324541d7…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SessionDiagnostics.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SessionDiagnostics.kt` | Native bounded diagnostic log | `42e4f238cb2b84ff…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SqlDb.kt` | `geofencing/android/app/src/main/kotlin/com/sriainfotech/geoattendance/geofence/SqlDb.kt` | SQL abstraction | `aacdfcbb83aa209d…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceGenerationTest.kt` | `geofencing/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceGenerationTest.kt` | Registration generation tests | `bc711b990871b57d…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceProcessorTest.kt` | `geofencing/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/GeofenceProcessorTest.kt` | Boundary processing tests | `6c0b3b78b99639f8…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/LocalEventBusTest.kt` | `geofencing/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/LocalEventBusTest.kt` | Local event bus tests | `3653075b2302ab70…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/LocationPolicyTest.kt` | `geofencing/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/LocationPolicyTest.kt` | Accuracy policy tests | `94b4a32d9ea3a2bf…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/MonitoringPolicyTest.kt` | `geofencing/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/MonitoringPolicyTest.kt` | Monitoring policy tests | `f42d37b934c9acba…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/OpGuardTest.kt` | `geofencing/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/OpGuardTest.kt` | Operation guard tests | `2a062f17bbf51a1b…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/PresenceCarryOverTest.kt` | `geofencing/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/PresenceCarryOverTest.kt` | Carry-over presence tests | `062b3ebdffe041d4…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/PresenceMachineTest.kt` | `geofencing/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/PresenceMachineTest.kt` | Presence machine tests | `19a2a26243bbc8b0…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/RegistrationDecisionTest.kt` | `geofencing/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/RegistrationDecisionTest.kt` | Registration decision tests | `2786e19ba1993731…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/RestReaderSecurityTest.kt` | `geofencing/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/RestReaderSecurityTest.kt` | Native REST reader security tests | `7d6215233aeedb4b…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/SessionDiagnosticsTest.kt` | `geofencing/android/app/src/test/kotlin/com/sriainfotech/geoattendance/geofence/SessionDiagnosticsTest.kt` | Diagnostic log tests | `30114961089eef0d…` |
| `docs/architecture/attendance_monitoring.md` | `geofencing/docs/architecture/attendance_monitoring.md` | Monitoring design | `0603ac76f512a2f6…` |
| `docs/architecture/location_reliability.md` | `geofencing/docs/architecture/location_reliability.md` | Location reliability | `c4cba911e5486b7a…` |
| `docs/architecture/native_integration.md` | `geofencing/docs/architecture/native_integration.md` | Native integration | `c57ae633090e292e…` |
| `docs/deferred_physical_tests.md` | `geofencing/docs/deferred_physical_tests.md` | Deferred physical tests | `6638c8f1daee98be…` |
| `docs/geofencing_approach.md` | `geofencing/docs/geofencing_approach.md` | Geofencing approach | `75bdf970665fdc24…` |
| `docs/testing/physical_geofence_verification.md` | `geofencing/docs/testing/physical_geofence_verification.md` | Physical verification procedure | `d3f33bb27884946f…` |

## notifications/

| Original path | Copied to | Purpose | SHA-256 |
|---|---|---|---|
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/notifications/AndroidAttendanceNotifier.kt` | `notifications/android/app/src/main/kotlin/com/sriainfotech/geoattendance/notifications/AndroidAttendanceNotifier.kt` | Local attendance notifications (no FCM) | `83e1d17dc93e5e24…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/notifications/AttendanceNotificationMessage.kt` | `notifications/android/app/src/main/kotlin/com/sriainfotech/geoattendance/notifications/AttendanceNotificationMessage.kt` | Local attendance notifications (no FCM) | `32be53a08344b811…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/notifications/AttendanceNotificationService.kt` | `notifications/android/app/src/main/kotlin/com/sriainfotech/geoattendance/notifications/AttendanceNotificationService.kt` | Local attendance notifications (no FCM) | `0ab3b8f5b8a6cc46…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/notifications/GeoAttendanceApplication.kt` | `notifications/android/app/src/main/kotlin/com/sriainfotech/geoattendance/notifications/GeoAttendanceApplication.kt` | Local attendance notifications (no FCM) | `fb74c239a2e55323…` |
| `android/app/src/main/kotlin/com/sriainfotech/geoattendance/notifications/NotificationChannelHandler.kt` | `notifications/android/app/src/main/kotlin/com/sriainfotech/geoattendance/notifications/NotificationChannelHandler.kt` | Local attendance notifications (no FCM) | `577f1625c82d78f7…` |
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/notifications/AttendanceNotificationTest.kt` | `notifications/android/app/src/test/kotlin/com/sriainfotech/geoattendance/notifications/AttendanceNotificationTest.kt` | Notification tests | `11224e999d9bf093…` |
| `lib/features/notifications/data/platform_notification_gateway.dart` | `notifications/lib/features/notifications/data/platform_notification_gateway.dart` | Dart notification gateway | `1d2a600fb4fc807f…` |
| `lib/features/notifications/domain/notification_gateway.dart` | `notifications/lib/features/notifications/domain/notification_gateway.dart` | Dart notification gateway | `ab61ae161e8ad8ae…` |
| `test/features/notifications/platform_notification_gateway_test.dart` | `notifications/test/features/notifications/platform_notification_gateway_test.dart` | Dart notification gateway tests | `cc17afaf8a5c7d03…` |

## test_vectors/

| Original path | Copied to | Purpose | SHA-256 |
|---|---|---|---|
| `android/app/src/test/kotlin/com/sriainfotech/geoattendance/device/DeviceProofTest.kt` | `test_vectors/android/app/src/test/kotlin/com/sriainfotech/geoattendance/device/DeviceProofTest.kt` | Kotlin proof tests/vectors | `7cb6400193996657…` |
| `functions/test/device_crypto.test.ts` | `test_vectors/functions/test/device_crypto.test.ts` | Contains the published batch-proof VECTOR constant | `745b597fbd0ccd06…` |
| `test/features/attendance/data/correction_wire_fixtures_test.dart` | `test_vectors/test/features/attendance/data/correction_wire_fixtures_test.dart` | Fixture-driven correction wire tests | `c1ecde308b720782…` |
| `test/features/attendance/fixtures/correction_wire/apply_ACKNOWLEDGE.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/apply_ACKNOWLEDGE.json` | Correction wire fixtures (request/response JSON) | `de66bf6b8ef5a448…` |
| `test/features/attendance/fixtures/correction_wire/apply_ADD_EVENT.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/apply_ADD_EVENT.json` | Correction wire fixtures (request/response JSON) | `8a34604ff456a474…` |
| `test/features/attendance/fixtures/correction_wire/apply_CORRECT_TIME.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/apply_CORRECT_TIME.json` | Correction wire fixtures (request/response JSON) | `e8f7cc46cda779a0…` |
| `test/features/attendance/fixtures/correction_wire/apply_EXCLUDE_EVENT.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/apply_EXCLUDE_EVENT.json` | Correction wire fixtures (request/response JSON) | `63f61dee0b07d5d4…` |
| `test/features/attendance/fixtures/correction_wire/apply_REVERSE.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/apply_REVERSE.json` | Correction wire fixtures (request/response JSON) | `5276c4adf7a93476…` |
| `test/features/attendance/fixtures/correction_wire/correction_records.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/correction_records.json` | Correction wire fixtures (request/response JSON) | `eebb1f5ef20b332c…` |
| `test/features/attendance/fixtures/correction_wire/daily_after_ACKNOWLEDGE.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/daily_after_ACKNOWLEDGE.json` | Correction wire fixtures (request/response JSON) | `ff9e25a378eab0f4…` |
| `test/features/attendance/fixtures/correction_wire/daily_after_ADD_EVENT.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/daily_after_ADD_EVENT.json` | Correction wire fixtures (request/response JSON) | `092090fa3d91c723…` |
| `test/features/attendance/fixtures/correction_wire/daily_after_CORRECT_TIME.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/daily_after_CORRECT_TIME.json` | Correction wire fixtures (request/response JSON) | `617135c7c23bd529…` |
| `test/features/attendance/fixtures/correction_wire/daily_after_EXCLUDE_EVENT.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/daily_after_EXCLUDE_EVENT.json` | Correction wire fixtures (request/response JSON) | `fb7a69564789f7cc…` |
| `test/features/attendance/fixtures/correction_wire/daily_after_REVERSE.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/daily_after_REVERSE.json` | Correction wire fixtures (request/response JSON) | `a673cab55116741f…` |
| `test/features/attendance/fixtures/correction_wire/daily_before.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/daily_before.json` | Correction wire fixtures (request/response JSON) | `40cba40b8da7d438…` |
| `test/features/attendance/fixtures/correction_wire/error_not_admin.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/error_not_admin.json` | Correction wire fixtures (request/response JSON) | `ecb4361e2f29babe…` |
| `test/features/attendance/fixtures/correction_wire/error_reason_required.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/error_reason_required.json` | Correction wire fixtures (request/response JSON) | `d9421f862dbbb3db…` |
| `test/features/attendance/fixtures/correction_wire/error_stale_preview.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/error_stale_preview.json` | Correction wire fixtures (request/response JSON) | `91716f9b89f9e7dc…` |
| `test/features/attendance/fixtures/correction_wire/meta.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/meta.json` | Correction wire fixtures (request/response JSON) | `498582ce87117f0c…` |
| `test/features/attendance/fixtures/correction_wire/preview_ACKNOWLEDGE.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/preview_ACKNOWLEDGE.json` | Correction wire fixtures (request/response JSON) | `833a8e16f516ad5f…` |
| `test/features/attendance/fixtures/correction_wire/preview_ADD_EVENT.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/preview_ADD_EVENT.json` | Correction wire fixtures (request/response JSON) | `3023f7a0b134741d…` |
| `test/features/attendance/fixtures/correction_wire/preview_CORRECT_TIME.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/preview_CORRECT_TIME.json` | Correction wire fixtures (request/response JSON) | `f054f1e038ff7336…` |
| `test/features/attendance/fixtures/correction_wire/preview_EXCLUDE_EVENT.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/preview_EXCLUDE_EVENT.json` | Correction wire fixtures (request/response JSON) | `55f09c46d6faae3b…` |
| `test/features/attendance/fixtures/correction_wire/preview_REVERSE.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/preview_REVERSE.json` | Correction wire fixtures (request/response JSON) | `065d6a9a9dad1d32…` |
| `test/features/attendance/fixtures/correction_wire/request_payloads.json` | `test_vectors/test/features/attendance/fixtures/correction_wire/request_payloads.json` | Correction wire fixtures (request/response JSON) | `31b100f49fabb488…` |
| `test/features/device_binding/data/device_wire_fixture_test.dart` | `test_vectors/test/features/device_binding/data/device_wire_fixture_test.dart` | Fixture-driven device wire tests | `e5b38eaaa0603048…` |
| `test/features/device_binding/fixtures/admin_change_registered_device.json` | `test_vectors/test/features/device_binding/fixtures/admin_change_registered_device.json` | Device-binding wire fixtures | `3600c4279698d22d…` |
| `test/features/device_binding/fixtures/admin_change_registered_device_revoked_state.json` | `test_vectors/test/features/device_binding/fixtures/admin_change_registered_device_revoked_state.json` | Device-binding wire fixtures | `17fcfa723eefd548…` |
| `test/features/device_binding/fixtures/admin_disable.json` | `test_vectors/test/features/device_binding/fixtures/admin_disable.json` | Device-binding wire fixtures | `a6488a4d4e25b98e…` |
| `test/features/device_binding/fixtures/admin_enable.json` | `test_vectors/test/features/device_binding/fixtures/admin_enable.json` | Device-binding wire fixtures | `e96d677aca3cd1b5…` |
| `test/features/device_binding/fixtures/admin_get_active.json` | `test_vectors/test/features/device_binding/fixtures/admin_get_active.json` | Device-binding wire fixtures | `48fae8d021473258…` |
| `test/features/device_binding/fixtures/admin_get_active_with_pending.json` | `test_vectors/test/features/device_binding/fixtures/admin_get_active_with_pending.json` | Device-binding wire fixtures | `cb012e33f6847a90…` |
| `test/features/device_binding/fixtures/admin_get_after_approve.json` | `test_vectors/test/features/device_binding/fixtures/admin_get_after_approve.json` | Device-binding wire fixtures | `95cb1dad99314394…` |
| `test/features/device_binding/fixtures/admin_get_after_disable.json` | `test_vectors/test/features/device_binding/fixtures/admin_get_after_disable.json` | Device-binding wire fixtures | `0973bc18224cae28…` |
| `test/features/device_binding/fixtures/admin_get_enrollment_open.json` | `test_vectors/test/features/device_binding/fixtures/admin_get_enrollment_open.json` | Device-binding wire fixtures | `3ccfbd2dd233b6c3…` |
| `test/features/device_binding/fixtures/admin_get_not_enabled.json` | `test_vectors/test/features/device_binding/fixtures/admin_get_not_enabled.json` | Device-binding wire fixtures | `f672133e6609ebbd…` |
| `test/features/device_binding/fixtures/admin_get_revoked.json` | `test_vectors/test/features/device_binding/fixtures/admin_get_revoked.json` | Device-binding wire fixtures | `e272d3be58cca8ec…` |
| `test/features/device_binding/fixtures/admin_get_unenrolled.json` | `test_vectors/test/features/device_binding/fixtures/admin_get_unenrolled.json` | Device-binding wire fixtures | `b6ce5cd895200141…` |
| `test/features/device_binding/fixtures/admin_history.json` | `test_vectors/test/features/device_binding/fixtures/admin_history.json` | Device-binding wire fixtures | `a8881e604aff584a…` |
| `test/features/device_binding/fixtures/admin_list_pending.json` | `test_vectors/test/features/device_binding/fixtures/admin_list_pending.json` | Device-binding wire fixtures | `417d1fd660e79139…` |
| `test/features/device_binding/fixtures/admin_open_enrollment.json` | `test_vectors/test/features/device_binding/fixtures/admin_open_enrollment.json` | Device-binding wire fixtures | `49a66ca500cd36ec…` |
| `test/features/device_binding/fixtures/admin_revoke.json` | `test_vectors/test/features/device_binding/fixtures/admin_revoke.json` | Device-binding wire fixtures | `6044f108aa61c870…` |
| `test/features/device_binding/fixtures/begin.json` | `test_vectors/test/features/device_binding/fixtures/begin.json` | Device-binding wire fixtures | `55f6ecd8836e795c…` |
| `test/features/device_binding/fixtures/cancel_change.json` | `test_vectors/test/features/device_binding/fixtures/cancel_change.json` | Device-binding wire fixtures | `220128a221351a7a…` |
| `test/features/device_binding/fixtures/complete_authorized_after_reenroll.json` | `test_vectors/test/features/device_binding/fixtures/complete_authorized_after_reenroll.json` | Device-binding wire fixtures | `b97ae3fa61946556…` |
| `test/features/device_binding/fixtures/complete_authorized_again.json` | `test_vectors/test/features/device_binding/fixtures/complete_authorized_again.json` | Device-binding wire fixtures | `b0a4a513fa82b1c2…` |
| `test/features/device_binding/fixtures/complete_authorized_first.json` | `test_vectors/test/features/device_binding/fixtures/complete_authorized_first.json` | Device-binding wire fixtures | `5a9cf04f50e3c0a6…` |
| `test/features/device_binding/fixtures/complete_restricted_after_revoke.json` | `test_vectors/test/features/device_binding/fixtures/complete_restricted_after_revoke.json` | Device-binding wire fixtures | `7d1acb24e512183e…` |
| `test/features/device_binding/fixtures/complete_restricted_code_invalid.json` | `test_vectors/test/features/device_binding/fixtures/complete_restricted_code_invalid.json` | Device-binding wire fixtures | `f4b6d91f119ee635…` |
| `test/features/device_binding/fixtures/complete_restricted_code_required.json` | `test_vectors/test/features/device_binding/fixtures/complete_restricted_code_required.json` | Device-binding wire fixtures | `7d1acb24e512183e…` |
| `test/features/device_binding/fixtures/complete_restricted_other_device.json` | `test_vectors/test/features/device_binding/fixtures/complete_restricted_other_device.json` | Device-binding wire fixtures | `255451b55747ccc5…` |
| `test/features/device_binding/fixtures/complete_restricted_with_pending.json` | `test_vectors/test/features/device_binding/fixtures/complete_restricted_with_pending.json` | Device-binding wire fixtures | `3c94bc0f0905903b…` |
| `test/features/device_binding/fixtures/complete_unrestricted.json` | `test_vectors/test/features/device_binding/fixtures/complete_unrestricted.json` | Device-binding wire fixtures | `9b30b311bd55ef9b…` |
| `test/features/device_binding/fixtures/complete_unrestricted_admin_rollback.json` | `test_vectors/test/features/device_binding/fixtures/complete_unrestricted_admin_rollback.json` | Device-binding wire fixtures | `9d4c5e50c3510cec…` |
| `test/features/device_binding/fixtures/error_already_pending.json` | `test_vectors/test/features/device_binding/fixtures/error_already_pending.json` | Device-binding wire fixtures | `139f8f4de2890317…` |
| `test/features/device_binding/fixtures/error_binding_inconsistent.json` | `test_vectors/test/features/device_binding/fixtures/error_binding_inconsistent.json` | Device-binding wire fixtures | `4a46ce4e6b4dce92…` |
| `test/features/device_binding/fixtures/ingest_denied_password_session.json` | `test_vectors/test/features/device_binding/fixtures/ingest_denied_password_session.json` | Device-binding wire fixtures | `a6ab059cbf95a3c4…` |
| `test/features/device_binding/fixtures/ingest_rejected_device_not_authorized.json` | `test_vectors/test/features/device_binding/fixtures/ingest_rejected_device_not_authorized.json` | Device-binding wire fixtures | `f56be6153b532379…` |
| `test/features/device_binding/fixtures/request_change.json` | `test_vectors/test/features/device_binding/fixtures/request_change.json` | Device-binding wire fixtures | `02fbe957845ba56c…` |
| `test/features/device_binding/fixtures/review_approve.json` | `test_vectors/test/features/device_binding/fixtures/review_approve.json` | Device-binding wire fixtures | `925d093a77b022e6…` |
| `test/features/device_binding/fixtures/review_reject.json` | `test_vectors/test/features/device_binding/fixtures/review_reject.json` | Device-binding wire fixtures | `b6b9bc687bedf19e…` |
| `test/features/device_binding/fixtures/status_approved.json` | `test_vectors/test/features/device_binding/fixtures/status_approved.json` | Device-binding wire fixtures | `2f809cc173e08c16…` |
| `test/features/device_binding/fixtures/status_cancelled.json` | `test_vectors/test/features/device_binding/fixtures/status_cancelled.json` | Device-binding wire fixtures | `9699e89ace2f7f33…` |
| `test/features/device_binding/fixtures/status_pending.json` | `test_vectors/test/features/device_binding/fixtures/status_pending.json` | Device-binding wire fixtures | `582e72d1a03cf68f…` |
| `test/features/device_binding/fixtures/status_rejected.json` | `test_vectors/test/features/device_binding/fixtures/status_rejected.json` | Device-binding wire fixtures | `ae7861ee021d0fe1…` |
