import { randomUUID } from 'node:crypto';
import { Timestamp } from 'firebase-admin/firestore';
import { db } from './support';
import type { AggDeps } from '../src/attendance/aggregation/service';

export const OFFSET = 330 * 60_000;
/** Kolkata wall-clock → instant. */
export const at = (date: string, hhmm: string): number => {
  const [y, m, d] = date.split('-').map(Number);
  const [h, mi] = hhmm.split(':').map(Number);
  return Date.UTC(y, m - 1, d, h, mi) - OFFSET;
};
export const D1 = '2026-03-10';
export const D2 = '2026-03-11';
export const D3 = '2026-03-12';

export interface EventOver {
  officeConfigVersion: number;
  source: string;
  classification: string;
  validationStatus: string;
  validationFlags: string[];
  locationCheck: string;
  receivedAtMs: number;
  id: string;
}

/** Writes an attendance event exactly as the trusted ingestion stores it (privileged test setup; no trigger is involved in the direct suite). */
export async function addEvent(uid: string, type: 'CHECK_IN' | 'CHECK_OUT', ms: number, over: Partial<EventOver> = {}): Promise<string> {
  const id = over.id ?? randomUUID();
  await db.collection('attendance_events').doc(id).set({
    employeeUid: uid, officeId: 'main', officeConfigVersion: over.officeConfigVersion ?? 1, eventType: type,
    detectedAt: Timestamp.fromMillis(ms), receivedAt: Timestamp.fromMillis(over.receivedAtMs ?? ms + 5_000),
    latitude: 18.5204, longitude: 73.8567, accuracyMeters: 8,
    source: over.source ?? 'GEOFENCE_TRANSITION', classification: over.classification ?? 'BOUNDARY_TRANSITION',
    validationStatus: over.validationStatus ?? 'ACCEPTED', validationFlags: over.validationFlags ?? [],
    locationCheck: over.locationCheck ?? 'CONSISTENT', registrationGeneration: 1, contentHash: `h-${id}`, ingestionSchema: 1,
  });
  return id;
}

export const aggDeps = (asOfMs: number, over: Partial<AggDeps> = {}): AggDeps => ({ db, now: () => new Date(asOfMs), ...over });

export const dailyDoc = async (uid: string, date: string) => (await db.doc(`daily_attendance/${uid}_${date}`).get()).data();
export const workDoc = async (uid: string) => (await db.doc(`aggregation_work/${uid}`).get()).data();
export const deleteDaily = async (uid: string) => {
  for (const d of (await db.collection('daily_attendance').where('employeeUid', '==', uid).get()).docs) await d.ref.delete();
};
export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export async function until<T>(read: () => Promise<T | undefined | null | false>, what: string, timeoutMs = 20_000): Promise<T> {
  const end = Date.now() + timeoutMs;
  for (;;) {
    const v = await read();
    if (v) return v;
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
    await sleep(250);
  }
}

/** Task 14 adds review lifecycle fields (reviewState/reviewEvidenceDigest) to every date that needs review; the plain engine mapping has none. */
export const withoutReviewFields = <T extends Record<string, unknown> | undefined>(d: T): T => {
  if (!d) return d;
  const c: Record<string, unknown> = { ...d };
  delete c.reviewState; delete c.reviewEvidenceDigest;
  return c as T;
};
