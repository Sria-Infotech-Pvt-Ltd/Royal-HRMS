import { Timestamp, type DocumentData, type Firestore, type Transaction } from 'firebase-admin/firestore';
import { AppError } from '../core/errors';
import { nowOf, type BaseDeps } from '../core/runtime';

export const OFFICE = 'office';
export const OFFICE_ID = 'main';
export const OFFICE_HISTORY = 'office_history'; // server-only; immutable except validity metadata
export const OFFICE_HISTORY_META = 'office_history_meta'; // server-only

export const historyId = (version: number) => `${OFFICE_ID}_v${version}`;

export interface OfficeInput {
  name: string;
  latitude: number;
  longitude: number;
  radiusMeters: number;
  timezone: string;
  isActive: boolean;
  /** 0 = "I expect no office to exist yet"; otherwise the version I last saw. */
  expectedVersion: number;
}

export type SaveOutcome = 'created' | 'updated' | 'unchanged';

export interface OfficeView {
  name: string;
  latitude: number;
  longitude: number;
  radiusMeters: number;
  timezone: string;
  configVersion: number;
  isActive: boolean;
  createdAt: string;
  updatedAt: string;
  updatedBy: string;
}

const KEYS = ['name', 'latitude', 'longitude', 'radiusMeters', 'timezone', 'isActive', 'expectedVersion'];

const bad = (fields: Record<string, string>): never => {
  throw new AppError('invalid-argument', 'validation', 'Please check the entered information.', fields);
};

/** Same limits as the Firestore document contract and the Flutter validation. */
export function validateOfficeInput(data: unknown): OfficeInput {
  if (data === null || typeof data !== 'object' || Array.isArray(data)) bad({ _: 'Invalid request.' });
  const raw = data as Record<string, unknown>;
  const extra = Object.keys(raw).filter((k) => !KEYS.includes(k));
  if (extra.length > 0) {
    throw new AppError('invalid-argument', 'unexpected_field', 'The request contains fields that are not allowed.',
      Object.fromEntries(extra.map((k) => [k, 'Not allowed.'])));
  }
  const errors: Record<string, string> = {};
  const name = typeof raw.name === 'string' ? raw.name.trim() : '';
  if (name.length < 1 || name.length > 100) errors.name = 'Enter a name of 1-100 characters.';
  const num = (v: unknown) => typeof v === 'number' && Number.isFinite(v);
  if (!num(raw.latitude) || (raw.latitude as number) < -90 || (raw.latitude as number) > 90) errors.latitude = 'Latitude must be -90 to 90.';
  if (!num(raw.longitude) || (raw.longitude as number) < -180 || (raw.longitude as number) > 180) errors.longitude = 'Longitude must be -180 to 180.';
  if (!num(raw.radiusMeters) || (raw.radiusMeters as number) < 50 || (raw.radiusMeters as number) > 5000) errors.radiusMeters = 'Radius must be 50 to 5000 m.';
  const tz = typeof raw.timezone === 'string' ? raw.timezone.trim() : '';
  if (tz.length < 1 || tz.length > 64) errors.timezone = 'Invalid timezone.';
  if (typeof raw.isActive !== 'boolean') errors.isActive = 'Must be true or false.';
  if (!Number.isInteger(raw.expectedVersion) || (raw.expectedVersion as number) < 0 || (raw.expectedVersion as number) > 1_000_000) {
    errors.expectedVersion = 'Invalid version.';
  }
  if (Object.keys(errors).length > 0) bad(errors);
  return {
    name, latitude: raw.latitude as number, longitude: raw.longitude as number,
    radiusMeters: raw.radiusMeters as number, timezone: tz, isActive: raw.isActive as boolean,
    expectedVersion: raw.expectedVersion as number,
  };
}

const versionConflict = () =>
  new AppError('aborted', 'version_conflict',
    'The office was changed by another administrator. Reload to see the latest version.');

function view(d: DocumentData): OfficeView {
  const iso = (v: unknown) => (v instanceof Timestamp ? v.toDate().toISOString() : '');
  return {
    name: d.name, latitude: d.latitude, longitude: d.longitude, radiusMeters: d.radiusMeters,
    timezone: d.timezone, configVersion: d.configVersion, isActive: d.isActive,
    createdAt: iso(d.createdAt), updatedAt: iso(d.updatedAt), updatedBy: d.updatedBy,
  };
}

const same = (cur: DocumentData, i: OfficeInput) =>
  cur.name === i.name && cur.latitude === i.latitude && cur.longitude === i.longitude &&
  cur.radiusMeters === i.radiusMeters && cur.timezone === i.timezone && cur.isActive === i.isActive;

function historyDoc(
  version: number, d: DocumentData,
  effectiveFrom: Timestamp, createdBy: string, provenance: 'recorded' | 'backfilled_current' | 'migrated_current',
): DocumentData {
  return {
    officeId: OFFICE_ID, configVersion: version, name: d.name, latitude: d.latitude, longitude: d.longitude,
    radiusMeters: d.radiusMeters, timezone: d.timezone, isActive: d.isActive,
    effectiveFrom, validTo: null, replacedByVersion: null, createdBy, provenance,
  };
}

/**
 * The ONLY writer of `office/main`. Office document, its immutable history entry and the previous
 * entry's validity boundary are committed in ONE transaction, so history can never be skipped,
 * and concurrent administrators are serialized by Firestore (optimistic version check).
 *
 * Reads happen before writes (Firestore transaction rule). A save identical to the stored
 * configuration writes nothing and creates no version.
 */
export async function saveOffice(
  deps: BaseDeps,
  adminUid: string,
  data: unknown,
): Promise<{ outcome: SaveOutcome; office: OfficeView }> {
  const input = validateOfficeInput(data);
  try {
    return await saveOfficeTransaction(deps, adminUid, input);
  } catch (e) {
    // A history entry that already exists for the version about to be created means office and history
    // disagree (manual tampering or a partial restore). Refuse explicitly instead of overwriting history.
    if ((e as { code?: unknown } | null)?.code === 6) {
      throw new AppError('failed-precondition', 'history_inconsistent', 'The office history is inconsistent. Contact support.');
    }
    throw e;
  }
}

async function saveOfficeTransaction(
  deps: BaseDeps,
  adminUid: string,
  input: OfficeInput,
): Promise<{ outcome: SaveOutcome; office: OfficeView }> {
  const { db } = deps;
  return db.runTransaction(async (tx) => {
    const now = Timestamp.fromDate(nowOf(deps));
    const ref = db.collection(OFFICE).doc(OFFICE_ID);
    const snap = await tx.get(ref);
    const metaRef = db.collection(OFFICE_HISTORY_META).doc(OFFICE_ID);

    if (!snap.exists) {
      if (input.expectedVersion !== 0) throw versionConflict();
      const metaSnap = await tx.get(metaRef);
      const doc = {
        name: input.name, latitude: input.latitude, longitude: input.longitude, radiusMeters: input.radiusMeters,
        timezone: input.timezone, configVersion: 1, isActive: input.isActive,
        createdAt: now, updatedAt: now, updatedBy: adminUid,
      };
      tx.create(ref, doc);
      tx.create(db.collection(OFFICE_HISTORY).doc(historyId(1)), historyDoc(1, input, now, adminUid, 'recorded'));
      if (!metaSnap.exists) tx.create(metaRef, { firstKnownVersion: 1, createdAt: now, source: 'first_save' });
      return { outcome: 'created' as const, office: view(doc) };
    }

    const cur = snap.data()!;
    if (input.expectedVersion === 0) {
      throw new AppError('already-exists', 'office_exists', 'An office was already set up by another administrator. Reload to continue.');
    }
    if (cur.configVersion !== input.expectedVersion) throw versionConflict();
    if (same(cur, input)) return { outcome: 'unchanged' as const, office: view(cur) };

    const nextVersion = cur.configVersion + 1;
    const curHistRef = db.collection(OFFICE_HISTORY).doc(historyId(cur.configVersion));
    const [curHist, metaSnap] = await Promise.all([tx.get(curHistRef), tx.get(metaRef)]);

    if (!curHist.exists) {
      // Self-healing for an office that predates history: record ONLY what is known (the current
      // version, effective since its real last update) and close it now. Earlier versions are not invented.
      tx.create(curHistRef, {
        ...historyDoc(cur.configVersion, cur, cur.updatedAt as Timestamp, cur.updatedBy, 'backfilled_current'),
        validTo: now, replacedByVersion: nextVersion,
      });
      if (!metaSnap.exists) tx.create(metaRef, { firstKnownVersion: cur.configVersion, createdAt: now, source: 'backfilled_on_update' });
    } else if (curHist.data()!.validTo === null) {
      tx.update(curHistRef, { validTo: now, replacedByVersion: nextVersion }); // the only mutation history ever receives
    }
    const updated = {
      name: input.name, latitude: input.latitude, longitude: input.longitude, radiusMeters: input.radiusMeters,
      timezone: input.timezone, configVersion: nextVersion, isActive: input.isActive,
      createdAt: cur.createdAt, updatedAt: now, updatedBy: adminUid, // createdAt is preserved
    };
    tx.set(ref, updated);
    tx.create(db.collection(OFFICE_HISTORY).doc(historyId(nextVersion)), historyDoc(nextVersion, input, now, adminUid, 'recorded'));
    return { outcome: 'updated' as const, office: view(updated) };
  });
}

export interface MigrationReport {
  status: 'no_office' | 'already_initialized' | 'initialized';
  firstKnownVersion?: number;
  currentVersion?: number;
}

/**
 * One-time (idempotent) initialization of history for an office that existed before history did.
 * It records ONLY the current version, effective since the office document's real last update.
 * Earlier versions cannot be reconstructed and are deliberately NOT invented; events that refer to
 * them are accepted as `UNVERIFIED_OFFICE_VERSION` (see docs). Never overwrites existing history.
 */
export async function migrateOfficeHistory(deps: BaseDeps): Promise<MigrationReport> {
  const { db } = deps;
  return db.runTransaction(async (tx: Transaction) => {
    const snap = await tx.get(db.collection(OFFICE).doc(OFFICE_ID));
    if (!snap.exists) return { status: 'no_office' as const };
    const cur = snap.data()!;
    const histRef = db.collection(OFFICE_HISTORY).doc(historyId(cur.configVersion));
    const metaRef = db.collection(OFFICE_HISTORY_META).doc(OFFICE_ID);
    const [hist, meta] = await Promise.all([tx.get(histRef), tx.get(metaRef)]);
    if (hist.exists && meta.exists) {
      return { status: 'already_initialized' as const, currentVersion: cur.configVersion, firstKnownVersion: meta.data()!.firstKnownVersion };
    }
    const now = Timestamp.fromDate(nowOf(deps));
    if (!hist.exists) {
      tx.create(histRef, historyDoc(cur.configVersion, cur, cur.updatedAt as Timestamp, cur.updatedBy, 'migrated_current'));
    }
    if (!meta.exists) tx.create(metaRef, { firstKnownVersion: cur.configVersion, createdAt: now, source: 'migration' });
    return { status: 'initialized' as const, currentVersion: cur.configVersion, firstKnownVersion: meta.exists ? meta.data()!.firstKnownVersion : cur.configVersion };
  });
}

export type { Firestore };
