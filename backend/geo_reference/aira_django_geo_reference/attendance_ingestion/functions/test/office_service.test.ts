import test, { after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { Timestamp } from 'firebase-admin/firestore';
import { AppError } from '../src/core/errors';
import { migrateOfficeHistory, saveOffice, historyId } from '../src/office/office_service';
import { assertSafeEnvironment } from '../src/scripts/migrate_office_history';
import { cleanupOwned, db, deps, officeInput, resetOfficeState } from './support';

after(async () => {
  await cleanupOwned();
  await resetOfficeState();
});
beforeEach(resetOfficeState);

const reasonOf = async (p: Promise<unknown>) => {
  try { await p; return 'no-error'; } catch (e) { return e instanceof AppError ? e.reason : `non-app:${(e as Error).message}`; }
};
const hist = async (v: number) => (await db.doc(`office_history/${historyId(v)}`).get()).data();
const office = async () => (await db.doc('office/main').get()).data()!;
const ms = (t: unknown) => (t as Timestamp).toMillis();
const at = (iso: string) => ({ now: () => new Date(iso) });

test('the first save creates version 1, its history entry and the history meta in one commit', async () => {
  const r = await saveOffice(deps(at('2026-03-01T10:00:00Z')), 'adminA', officeInput());
  assert.equal(r.outcome, 'created');
  assert.equal(r.office.configVersion, 1);
  const o = await office();
  assert.deepEqual([o.configVersion, o.updatedBy], [1, 'adminA']);
  assert.equal(ms(o.createdAt), ms(o.updatedAt));
  const h = (await hist(1))!;
  assert.deepEqual([h.officeId, h.configVersion, h.name, h.isActive, h.provenance, h.validTo, h.createdBy], ['main', 1, 'Head Office', true, 'recorded', null, 'adminA']);
  assert.equal(ms(h.effectiveFrom), ms(o.createdAt));
  assert.equal((await db.doc('office_history_meta/main').get()).data()!.firstKnownVersion, 1);
});

test('an update bumps the version, preserves createdAt and closes the previous history entry at the same instant', async () => {
  await saveOffice(deps(at('2026-03-01T10:00:00Z')), 'adminA', officeInput());
  const r = await saveOffice(deps(at('2026-03-02T10:00:00Z')), 'adminB', officeInput({ radiusMeters: 300, expectedVersion: 1 }));
  assert.equal(r.outcome, 'updated');
  const o = await office();
  assert.deepEqual([o.configVersion, o.radiusMeters, o.updatedBy], [2, 300, 'adminB']);
  assert.equal(ms(o.createdAt), Date.parse('2026-03-01T10:00:00Z'), 'createdAt is never overwritten');
  assert.equal(ms(o.updatedAt), Date.parse('2026-03-02T10:00:00Z'));
  const h1 = (await hist(1))!;
  const h2 = (await hist(2))!;
  assert.equal(ms(h1.validTo), ms(h2.effectiveFrom));
  assert.equal(h1.replacedByVersion, 2);
  assert.equal(h1.radiusMeters, 150, 'historical coordinates/radius are never overwritten by the latest configuration');
  assert.equal(h2.radiusMeters, 300);
  assert.equal(h2.validTo, null);
});

test('an unchanged save writes nothing and creates no version', async () => {
  await saveOffice(deps(at('2026-03-01T10:00:00Z')), 'adminA', officeInput());
  const before = await office();
  const r = await saveOffice(deps(at('2026-03-05T10:00:00Z')), 'adminB', officeInput({ expectedVersion: 1 }));
  assert.equal(r.outcome, 'unchanged');
  assert.deepEqual(await office(), before);
  assert.equal((await db.collection('office_history').get()).size, 1);
});

test('a stale version is a conflict and changes nothing; creating over an existing office is refused', async () => {
  await saveOffice(deps(), 'adminA', officeInput());
  await saveOffice(deps(), 'adminA', officeInput({ name: 'Renamed', expectedVersion: 1 }));
  assert.equal(await reasonOf(saveOffice(deps(), 'adminB', officeInput({ name: 'Stale', expectedVersion: 1 }))), 'version_conflict');
  assert.equal(await reasonOf(saveOffice(deps(), 'adminB', officeInput({ expectedVersion: 99 }))), 'version_conflict');
  assert.equal(await reasonOf(saveOffice(deps(), 'adminB', officeInput({ expectedVersion: 0 }))), 'office_exists');
  assert.equal((await office()).name, 'Renamed');
  assert.equal((await office()).configVersion, 2);
  assert.equal((await db.collection('office_history').get()).size, 2);
});

test('updating a missing office with a version expectation is a conflict', async () => {
  assert.equal(await reasonOf(saveOffice(deps(), 'adminA', officeInput({ expectedVersion: 3 }))), 'version_conflict');
  assert.equal((await db.doc('office/main').get()).exists, false);
});

test('concurrent administrators: exactly one wins, versions stay consistent', async () => {
  await saveOffice(deps(), 'adminA', officeInput());
  const results = await Promise.allSettled(
    Array.from({ length: 6 }, (_, i) => saveOffice(deps(), `admin${i}`, officeInput({ name: `Name ${i}`, expectedVersion: 1 }))),
  );
  const ok = results.filter((r) => r.status === 'fulfilled');
  assert.equal(ok.length, 1);
  for (const r of results) if (r.status === 'rejected') assert.equal((r.reason as AppError).reason, 'version_conflict');
  assert.equal((await office()).configVersion, 2);
  const versions = (await db.collection('office_history').get()).docs.map((d) => d.data().configVersion).sort();
  assert.deepEqual(versions, [1, 2]);
  assert.notEqual((await hist(1))!.validTo, null);
  assert.equal((await hist(2))!.validTo, null);
});

test('deactivation and reactivation create their own historical versions', async () => {
  await saveOffice(deps(at('2026-03-01T00:00:00Z')), 'a', officeInput());
  await saveOffice(deps(at('2026-03-02T00:00:00Z')), 'a', officeInput({ isActive: false, expectedVersion: 1 }));
  await saveOffice(deps(at('2026-03-03T00:00:00Z')), 'a', officeInput({ isActive: true, expectedVersion: 2 }));
  assert.deepEqual([(await hist(1))!.isActive, (await hist(2))!.isActive, (await hist(3))!.isActive], [true, false, true]);
  assert.deepEqual([(await hist(1))!.replacedByVersion, (await hist(2))!.replacedByVersion, (await hist(3))!.replacedByVersion], [2, 3, null]);
});

test('history is immutable: validity is set once and later saves never touch older entries', async () => {
  await saveOffice(deps(at('2026-03-01T00:00:00Z')), 'a', officeInput());
  await saveOffice(deps(at('2026-03-02T00:00:00Z')), 'a', officeInput({ latitude: 19, expectedVersion: 1 }));
  const closedAt = ms((await hist(1))!.validTo);
  const v1Before = { ...(await hist(1))! };
  await saveOffice(deps(at('2026-03-09T00:00:00Z')), 'a', officeInput({ latitude: 20, expectedVersion: 2 }));
  const v1After = (await hist(1))!;
  assert.equal(ms(v1After.validTo), closedAt);
  assert.deepEqual(v1After, v1Before);
  assert.equal(v1After.latitude, 18.5204);
});

test('office and history are committed atomically: a failure leaves neither behind', async () => {
  await saveOffice(deps(at('2026-03-01T00:00:00Z')), 'a', officeInput());
  const failing = deps({ ...at('2026-03-02T00:00:00Z'), db: new Proxy(db, {
    get: (t, p, r) => p === 'runTransaction'
      ? <T>(fn: (tx: FirebaseFirestore.Transaction) => Promise<T>) => t.runTransaction(async (tx) => { await fn(tx); throw new Error('injected failure before commit'); })
      : Reflect.get(t, p, r),
  }) });
  await assert.rejects(saveOffice(failing, 'a', officeInput({ radiusMeters: 500, expectedVersion: 1 })));
  assert.equal((await office()).configVersion, 1);
  assert.equal((await office()).radiusMeters, 150);
  assert.equal((await db.doc(`office_history/${historyId(2)}`).get()).exists, false);
  assert.equal((await hist(1))!.validTo, null, 'the previous entry was not closed either');
});

test('input is validated like the document contract', async () => {
  const bad = [{ name: '' }, { name: 'x'.repeat(101) }, { latitude: 91 }, { latitude: NaN }, { longitude: -181 }, { radiusMeters: 49 }, { radiusMeters: 5001 }, { timezone: '' }, { isActive: 'yes' }, { expectedVersion: -1 }, { expectedVersion: 1.5 }];
  for (const b of bad) assert.equal(await reasonOf(saveOffice(deps(), 'a', officeInput(b))), 'validation', JSON.stringify(b));
  assert.equal(await reasonOf(saveOffice(deps(), 'a', { ...officeInput(), configVersion: 7 })), 'unexpected_field');
  assert.equal(await reasonOf(saveOffice(deps(), 'a', { ...officeInput(), updatedBy: 'x' })), 'unexpected_field');
  assert.equal((await db.doc('office/main').get()).exists, false);
});

// ---------------------------------------------------------------- migration

const legacyOffice = (version: number) => db.doc('office/main').set({
  name: 'Legacy Office', latitude: 18.52, longitude: 73.85, radiusMeters: 200, timezone: 'Asia/Kolkata', configVersion: version,
  isActive: true, createdAt: Timestamp.fromDate(new Date('2026-01-01T00:00:00Z')), updatedAt: Timestamp.fromDate(new Date('2026-02-01T00:00:00Z')), updatedBy: 'admin1',
});

test('migration records ONLY the current version, effective since its real last update; earlier versions are not invented', async () => {
  await legacyOffice(4);
  const r = await migrateOfficeHistory(deps(at('2026-03-10T00:00:00Z')));
  assert.deepEqual(r, { status: 'initialized', currentVersion: 4, firstKnownVersion: 4 });
  const h = (await hist(4))!;
  assert.equal(h.provenance, 'migrated_current');
  assert.equal(ms(h.effectiveFrom), Date.parse('2026-02-01T00:00:00Z'));
  assert.equal(h.validTo, null);
  assert.equal((await db.collection('office_history').get()).size, 1, 'versions 1-3 are unknown and stay unknown');
  assert.equal((await db.doc('office_history_meta/main').get()).data()!.firstKnownVersion, 4);
});

test('migration is idempotent and never overwrites existing history', async () => {
  await legacyOffice(2);
  await migrateOfficeHistory(deps());
  await db.doc(`office_history/${historyId(2)}`).update({ name: 'Edited by an operator' });
  const again = await migrateOfficeHistory(deps());
  assert.equal(again.status, 'already_initialized');
  assert.equal((await hist(2))!.name, 'Edited by an operator');
  assert.equal((await db.collection('office_history').get()).size, 1);
});

test('migration with no office does nothing', async () => {
  assert.deepEqual(await migrateOfficeHistory(deps()), { status: 'no_office' });
  assert.equal((await db.doc('office_history_meta/main').get()).exists, false);
});

test('an update of an office that predates history backfills the current version and keeps going', async () => {
  await legacyOffice(3);
  await saveOffice(deps(at('2026-03-10T00:00:00Z')), 'adminX', officeInput({ name: 'Legacy Office', latitude: 18.52, longitude: 73.85, radiusMeters: 250, expectedVersion: 3 }));
  const h3 = (await hist(3))!;
  assert.equal(h3.provenance, 'backfilled_current');
  assert.equal(ms(h3.effectiveFrom), Date.parse('2026-02-01T00:00:00Z'));
  assert.equal(ms(h3.validTo), Date.parse('2026-03-10T00:00:00Z'));
  assert.equal(h3.radiusMeters, 200);
  assert.equal((await hist(4))!.radiusMeters, 250);
  assert.equal((await db.doc('office_history_meta/main').get()).data()!.firstKnownVersion, 3);
});

test('the migration script refuses production, non-local hosts and credentials', () => {
  assert.equal(assertSafeEnvironment({ GCLOUD_PROJECT: 'demo-geo-attendance', FIRESTORE_EMULATOR_HOST: '127.0.0.1:18080' } as NodeJS.ProcessEnv), 'demo-geo-attendance');
  assert.throws(() => assertSafeEnvironment({ GCLOUD_PROJECT: 'geo-attendance-c54bd' } as NodeJS.ProcessEnv), /not a demo/);
  assert.throws(() => assertSafeEnvironment({ GCLOUD_PROJECT: 'geo-attendance-c54bd', FIRESTORE_EMULATOR_HOST: '127.0.0.1:8080' } as NodeJS.ProcessEnv), /not a demo/);
  assert.throws(() => assertSafeEnvironment({ GCLOUD_PROJECT: 'demo-x' } as NodeJS.ProcessEnv), /FIRESTORE_EMULATOR_HOST/);
  assert.throws(() => assertSafeEnvironment({ GCLOUD_PROJECT: 'demo-x', FIRESTORE_EMULATOR_HOST: 'firestore.googleapis.com:443' } as NodeJS.ProcessEnv), /local emulator/);
  assert.throws(() => assertSafeEnvironment({ GCLOUD_PROJECT: 'demo-x', FIRESTORE_EMULATOR_HOST: 'localhost:1', GOOGLE_APPLICATION_CREDENTIALS: '/k.json' } as NodeJS.ProcessEnv), /credentials/);
  assert.throws(() => assertSafeEnvironment({} as NodeJS.ProcessEnv), /GCLOUD_PROJECT/);
});

test('a pre-existing history entry for the next version is an explicit inconsistency, never overwritten', async () => {
  await saveOffice(deps(at('2026-03-01T00:00:00Z')), 'a', officeInput());
  await db.doc(`office_history/${historyId(2)}`).set({ stale: true });
  assert.equal(await reasonOf(saveOffice(deps(at('2026-03-02T00:00:00Z')), 'a', officeInput({ radiusMeters: 300, expectedVersion: 1 }))), 'history_inconsistent');
  assert.equal((await office()).configVersion, 1, 'the office was not changed');
  assert.deepEqual((await hist(2)), { stale: true }, 'the stale entry was not overwritten');
});
