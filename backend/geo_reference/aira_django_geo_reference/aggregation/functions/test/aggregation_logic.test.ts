import test from 'node:test';
import assert from 'node:assert/strict';
import { Timestamp } from 'firebase-admin/firestore';
import {
  AggregationError, LIMITS, backoffMs, claimedSnapshot, clearClaimed, datesBetween, errorCodeOf, incompleteDoc, mark, materialOf, nextChunk, summaryToDoc,
} from '../src/attendance/aggregation/logic';
import { calculateDailyAttendance } from '../src/attendance/calc';
import { at, D1 } from './aggregation_support';

test('markers carry a unique token; a re-mark replaces it', () => {
  let m = mark(undefined, '2026-03-10', 'tokA');
  assert.equal(m['2026-03-10'], 'tokA');
  m = mark(m, '2026-03-10', 'tokB');
  assert.equal(m['2026-03-10'], 'tokB');
  assert.deepEqual(claimedSnapshot(m), { '2026-03-10': 'tokB' });
});

test('an older worker can only clear markers whose token is UNCHANGED since its claim; a newer marker for the same key survives', () => {
  let markers = mark(mark(undefined, '2026-03-10', 'a1'), '2026-03-11', 'b1');
  const claimed = claimedSnapshot(markers); // the worker's claim
  markers = mark(markers, '2026-03-10', 'a2'); // a new event re-marked the date AFTER the claim (new token)
  markers = mark(markers, '2026-03-12', 'c1'); // and a brand-new date appeared
  const cleared = clearClaimed(markers, claimed);
  assert.deepEqual(cleared, { '2026-03-10': 'a2', '2026-03-12': 'c1' }, 'the re-marked and the new markers survive; only the unchanged claimed one is cleared');
  assert.deepEqual(clearClaimed(cleared, claimed), cleared, 'clearing twice changes nothing (idempotent)');
});

test('backoff doubles from the base and is capped', () => {
  assert.equal(backoffMs(1), LIMITS.backoffBaseMs);
  assert.equal(backoffMs(2), LIMITS.backoffBaseMs * 2);
  assert.equal(backoffMs(3), LIMITS.backoffBaseMs * 4);
  assert.equal(backoffMs(40), LIMITS.backoffCapMs);
  assert.equal(backoffMs(0), LIMITS.backoffBaseMs);
});

test('chunks are consecutive dates, bounded, and never skip a gap', () => {
  assert.deepEqual(nextChunk([]), []);
  assert.deepEqual(nextChunk(['2026-03-12', '2026-03-10', '2026-03-11']), ['2026-03-10', '2026-03-11', '2026-03-12']);
  assert.deepEqual(nextChunk(['2026-03-10', '2026-03-13', '2026-03-14']), ['2026-03-10'], 'a gap ends the chunk');
  const many = datesBetween('2026-02-25', '2026-03-10');
  assert.equal(nextChunk(many).length, LIMITS.maxDatesPerChunk);
  assert.deepEqual(datesBetween('2028-02-28', '2028-03-01'), ['2028-02-28', '2028-02-29', '2028-03-01'], 'leap day');
});

test('error codes are sanitized and stable', () => {
  assert.equal(errorCodeOf(new AggregationError('CONTEXT_LIMIT')), 'CONTEXT_LIMIT');
  assert.equal(errorCodeOf({ name: 'CalculationInputError' }), 'CALCULATION_INPUT');
  assert.equal(errorCodeOf(Object.assign(new Error('secret coordinates 18.5,73.8'), { code: 14 })), 'FIRESTORE_ERROR');
  assert.equal(errorCodeOf(new Error('anything with a token abc123')), 'UNEXPECTED');
  for (const c of ['FIRESTORE_ERROR', 'UNEXPECTED']) assert.ok(!c.includes('secret'));
});

const summary = (asOfMs: number) => {
  const events = [
    { id: 'a', employeeUid: 'u', officeId: 'main', officeConfigVersion: 1, type: 'CHECK_IN', detectedAtMs: at(D1, '09:00'), source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', validationStatus: 'ACCEPTED', validationFlags: [] },
    { id: 'b', employeeUid: 'u', officeId: 'main', officeConfigVersion: 1, type: 'CHECK_OUT', detectedAtMs: at(D1, '11:00'), source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', validationStatus: 'ACCEPTED', validationFlags: [] },
    { id: 'c', employeeUid: 'u', officeId: 'main', officeConfigVersion: 1, type: 'CHECK_IN', detectedAtMs: at(D1, '13:00'), source: 'GEOFENCE_TRANSITION', classification: 'BOUNDARY_TRANSITION', validationStatus: 'ACCEPTED', validationFlags: [] },
  ];
  return calculateDailyAttendance({
    employeeUid: 'u', officeId: 'main', timezone: 'Asia/Kolkata', dates: [D1], calculationAsOfMs: asOfMs, events,
    eligibility: { provenance: 'PROVISIONED', transitions: [{ effectiveAtMs: Date.UTC(2026, 0, 1), isActive: true }] },
  }).summaries[0];
};

test('the stored document keeps the existing daily_attendance contract and adds the engine fields', () => {
  const doc = summaryToDoc(summary(at(D1, '15:00')), { epoch: 3, generation: 9 }, { calculationStatus: 'COMPLETE' });
  // existing contract
  assert.deepEqual(
    [doc.employeeUid, doc.officeId, doc.date, doc.presenceSeconds, doc.breakSeconds, doc.checkInCount, doc.checkOutCount, doc.currentStatus, doc.status],
    ['u', 'main', D1, 7_200, 7_200, 2, 1, 'INSIDE', 'OPEN'],
  );
  assert.ok(doc.firstCheckIn instanceof Timestamp && doc.lastCheckOut instanceof Timestamp);
  // additions
  assert.equal(doc.timezone, 'Asia/Kolkata');
  assert.equal(doc.calculationVersion, 2);
  assert.equal(doc.summaryStatus, 'PROVISIONAL');
  assert.equal(doc.dayClosed, false);
  assert.deepEqual([doc.calcEpoch, doc.sourceGeneration], [3, 9]);
  const open = doc.openPresence as Record<string, unknown>;
  assert.equal((open.since as Timestamp).toMillis(), at(D1, '13:00'), 'the open interval is stored as its START');
  assert.equal(open.elapsedSecondsAsOf, 7_200);
  assert.ok(!('updatedAt' in doc), 'updatedAt is added by the writer as a server timestamp');
});

test('material comparison ignores as-of snapshots and fencing, so open intervals are not rewritten as time passes', () => {
  const a = summaryToDoc(summary(at(D1, '15:00')), { epoch: 1, generation: 1 }, { calculationStatus: 'COMPLETE' });
  const later = summaryToDoc(summary(at(D1, '15:30')), { epoch: 9, generation: 4 }, { calculationStatus: 'COMPLETE' });
  assert.equal(materialOf(a), materialOf(later), 'only the elapsed snapshot, as-of and fencing differ');
  const closed = summaryToDoc(summary(at('2026-03-11', '01:00')), { epoch: 1, generation: 1 }, { calculationStatus: 'COMPLETE' });
  assert.notEqual(materialOf(a), materialOf(closed), 'the day closing IS a material change');
});

test('an incomplete document is explicit: all totals zero, flagged, never a fabricated calculation', () => {
  const d = incompleteDoc({ employeeUid: 'u', date: D1, timezone: 'Asia/Kolkata', dayStartMs: at(D1, '00:00'), dayEndMs: at('2026-03-11', '00:00'), asOfMs: at(D1, '12:00') }, { epoch: 1, generation: 1 });
  assert.equal(d.calculationStatus, 'INCOMPLETE_CONTEXT');
  assert.equal(d.reviewRequired, true);
  assert.deepEqual(d.reviewReasons, ['AGGREGATION_CONTEXT_LIMIT']);
  assert.deepEqual([d.presenceSeconds, d.breakSeconds, d.observedPresenceSeconds, d.unverifiedPresenceSeconds], [0, 0, 0, 0]);
  assert.equal(d.status, 'INCOMPLETE');
});

// ----------------------------------------------------------------------------- structural guarantees (read from the real sources)
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

const src = (rel: string) => readFileSync(join(__dirname, '..', '..', 'src', rel), 'utf8');

test('no recursion: aggregation triggers listen ONLY to immutable sources, never to daily_attendance or its own bookkeeping', () => {
  const triggers = src('attendance/aggregation/triggers.ts');
  const documents = [...triggers.matchAll(/document:\s*'([^']+)'/g)].map((m) => m[1]);
  assert.deepEqual(documents.sort(), ['attendance_events/{eventId}', 'employee_eligibility/{uid}/transitions/{version}']);
  for (const d of documents) assert.ok(!d.includes('daily_attendance') && !d.includes('aggregation_'), d);
  assert.ok(!/onDocumentWritten|onDocumentUpdated|onDocumentDeleted/.test(triggers), 'only creation triggers: updates (our own writes) cannot re-trigger');
});

test('ingestion is independent of aggregation, and a lost durable enqueue is retried by the platform rather than swallowed', () => {
  for (const f of ['callables.ts', 'ingest_service.ts', 'ingest_validation.ts', 'ingest_policy.ts', 'rate_limit.ts']) {
    assert.ok(!/aggregation/.test(src(`attendance/${f}`)), `${f} must not depend on aggregation`);
  }
  const triggers = src('attendance/aggregation/triggers.ts').replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/.*$/gm, '');
  assert.ok(/retry:\s*true/.test(triggers), 'document triggers are registered with retry: true');
  const handler = triggers.slice(triggers.indexOf('export async function handleCommitted'), triggers.indexOf('const enqueueAndProcess'));
  const enqueueCatch = handler.slice(handler.indexOf('await enqueueWithRetry('), handler.indexOf('try {', handler.indexOf('await enqueueWithRetry(')));
  assert.ok(/throw e;/.test(enqueueCatch), 'a failed enqueue is rethrown (the event would otherwise be lost for good)');
  const processCatch = handler.slice(handler.indexOf('await processEmployee('));
  assert.ok(!/\bthrow\b/.test(processCatch), 'a processing failure is recorded, not rethrown (reconciliation retries it)');
});

test('the aggregation never logs coordinates, tokens or raw uids', () => {
  const all = readdirSync(join(__dirname, '..', '..', 'src', 'attendance', 'aggregation')).map((f) => src(`attendance/aggregation/${f}`)).join('\n');
  const logs = [...all.matchAll(/logger\.\w+\([^;]*\);/g)].map((m) => m[0]);
  assert.ok(logs.length > 0);
  for (const l of logs) assert.ok(!/latitude|longitude|token|password|\buid\b(?!\))/i.test(l.replace(/employee: logId\(uid\)/g, '')), l);
});

import { clusterTimes } from '../src/attendance/aggregation/service';
test('dirty times cluster by proximity: a backlog shares one expansion, unrelated days are never merged', () => {
  const H = 3_600_000;
  assert.deepEqual(clusterTimes([]), []);
  assert.deepEqual(clusterTimes([5 * H, 1 * H, 3 * H, 3 * H]), [{ first: H, last: 5 * H }]);
  assert.deepEqual(clusterTimes([0, 10 * H, 100 * H, 105 * H]), [{ first: 0, last: 10 * H }, { first: 100 * H, last: 105 * H }]);
  assert.deepEqual(clusterTimes([0, 36 * H, 36 * H + 1]), [{ first: 0, last: 36 * H + 1 }], 'a gap of exactly the limit still clusters');
  assert.deepEqual(clusterTimes([0, 36 * H + 1]), [{ first: 0, last: 0 }, { first: 36 * H + 1, last: 36 * H + 1 }]);
});
