import { FieldPath, FieldValue, Timestamp, type DocumentSnapshot, type Firestore, type Query, type QuerySnapshot, type Transaction } from 'firebase-admin/firestore';
import { randomUUID } from 'node:crypto';
import { loadChain } from '../../employees/eligibility';
import { nowOf, type BaseDeps } from '../../core/runtime';
import { historyId } from '../../office/office_service';
import {
  eligibilityAt, localDateOf, normalizeTimeline, dayBounds,
  type AttendanceEventInput, type EligibilityTimeline, type OfficeVersionGeometry,
} from '../calc';
import { computeWithCorrections } from '../../corrections/compute';
import { movedOriginals, suppressedOriginalIds } from '../../corrections/effective';
import { CorrectionLimitError, CorrectionLoader } from '../../corrections/loader';
import { REVIEWS, type CorrectionRecord, type ReviewPointer } from '../../corrections/model';
import {
  AGGREGATION_RUNS, AGGREGATION_WORK, AggregationError, DAILY_ATTENDANCE, DEFAULT_TIMEZONE, LIMITS, OFFICE_ID, backoffMs, claimedSnapshot,
  clearClaimed, datesBetween, errorCodeOf, incompleteDoc, mark, materialOf, newToken, nextChunk, summaryDocId, summaryToDoc,
  type AggregationErrorCode, type Markers,
} from './logic';

export type Limits = { [K in keyof typeof LIMITS]: number };

/** Dependencies plus TEST seams (never set in production): limits, an owner id, injected failures and interleaving hooks. */
export interface AggDeps extends BaseDeps {
  owner?: string;
  limits?: Partial<Limits>;
  /** Named points where a test may pause or fail the worker (simulates a slow/crashed worker, NOT a real infrastructure outage). */
  hooks?: Partial<Record<'afterClaim' | 'afterExpand' | 'afterContext' | 'beforeCommit', () => Promise<void> | void>>;
  /**
   * Optional counters of the Firestore documents THIS code reads and writes (measurement only). They count our own accesses exactly;
   * they are not Firestore's billing numbers (the emulator exposes none) and exclude the triggering event and the platform's own work.
   */
  metrics?: { reads: number; writes: number };
}
const rd = (d: AggDeps, n: number) => { if (d.metrics) d.metrics.reads += n; };
const wr = (d: AggDeps, n: number) => { if (d.metrics) d.metrics.writes += n; };

const lim = (d: AggDeps): Limits => ({ ...LIMITS, ...(d.limits ?? {}) });
const workRef = (db: Firestore, uid: string) => db.collection(AGGREGATION_WORK).doc(uid);
const hook = async (d: AggDeps, name: keyof NonNullable<AggDeps['hooks']>) => d.hooks?.[name]?.();

interface WorkDoc {
  uid: string;
  generation: number;
  epoch: number;
  dirtyTimes: Record<string, string>;
  dirtyDates: Record<string, string>;
  overflow?: boolean;
  leaseOwner: string | null;
  leaseUntil: Timestamp | null;
  nextAttemptAt: Timestamp | null;
  attempts: number;
  lastErrorCode: string | null;
  lastSuccessAt: Timestamp | null;
}

const blank = (uid: string): WorkDoc => ({
  uid, generation: 0, epoch: 0, dirtyTimes: {}, dirtyDates: {}, leaseOwner: null, leaseUntil: null, nextAttemptAt: null,
  attempts: 0, lastErrorCode: null, lastSuccessAt: null,
});
const readWork = (uid: string, snap: DocumentSnapshot): WorkDoc => ({ ...blank(uid), ...((snap.data() ?? {}) as Partial<WorkDoc>) });
const pending = (w: WorkDoc) => Object.keys(w.dirtyTimes).length + Object.keys(w.dirtyDates).length > 0 || w.overflow === true;

// ------------------------------------------------------------------------------------------------ enqueue

/**
 * Records that [times] (detection instants) changed for the employee. A BLIND, commutative write — no read, no transaction — because
 * many events of one employee commit together and a read-modify-write on this one document made nearly all of them abort under
 * contention. The source event/transition is already committed. Each mark carries a unique token (see clearClaimed); `generation` is only a
 * counter (observability). Over-large backlogs are detected where it is cheap: when the worker claims (DIRTY_OVERFLOW).
 */
export async function enqueue(deps: AggDeps, uid: string, times: readonly number[]): Promise<void> {
  const now = nowOf(deps);
  const token = newToken();
  const marks: Record<string, string> = {};
  for (const t of times) marks[String(t)] = token;
  wr(deps, 1);
  await workRef(deps.db, uid).set(
    {
      uid, generation: FieldValue.increment(1), dirtyTimes: marks,
      // New work resets the retry delay: a fresh event is worth one prompt attempt.
      nextAttemptAt: Timestamp.fromDate(now), updatedAt: FieldValue.serverTimestamp(),
    },
    { merge: true },
  );
}

/**
 * Marks whole local DATES dirty (Task 14: a correction knows exactly which dates it affects, and an administrator-added event has no stored
 * original to walk from). Same blind, commutative write as `enqueue`; the worker expands and recalculates them like any dirty date.
 */
export async function enqueueDates(deps: AggDeps, uid: string, dates: readonly string[]): Promise<void> {
  const now = nowOf(deps);
  const token = newToken();
  const marks: Record<string, string> = {};
  for (const d of dates) marks[d] = token;
  wr(deps, 1);
  await workRef(deps.db, uid).set(
    { uid, generation: FieldValue.increment(1), dirtyDates: marks, nextAttemptAt: Timestamp.fromDate(now), updatedAt: FieldValue.serverTimestamp() },
    { merge: true },
  );
}

/**
 * `enqueue` with a small bounded, jittered retry for transient write failures. The final failure is rethrown so the caller can retry the delivery.
 */
export async function enqueueWithRetry(deps: AggDeps, uid: string, times: readonly number[], attempts = 3): Promise<void> {
  let last: unknown;
  for (let i = 0; i < attempts; i++) {
    try {
      await enqueue(deps, uid, times);
      return;
    } catch (e) {
      last = e;
      await new Promise((r) => setTimeout(r, 20 + Math.random() * 120 * (i + 1)));
    }
  }
  throw last;
}

// ------------------------------------------------------------------------------------------------ claim / fence

interface Claim {
  owner: string;
  epoch: number;
  generation: number;
  /** The markers exactly as claimed (key -> token). */
  times: Record<string, string>;
  dates: Record<string, string>;
}

type ClaimResult = { kind: 'claimed'; claim: Claim } | { kind: 'idle' | 'lease_held' | 'backoff' };

async function claim(deps: AggDeps, uid: string, respectBackoff: boolean): Promise<ClaimResult> {
  const db = deps.db;
  const now = nowOf(deps);
  const owner = deps.owner ?? randomUUID();
  return db.runTransaction(async (tx) => {
    const ref = workRef(db, uid);
    const snap = await tx.get(ref);
    rd(deps, 1);
    if (!snap.exists) return { kind: 'idle' as const };
    const w = readWork(uid, snap);
    if (!pending(w)) return { kind: 'idle' as const };
    if (w.leaseUntil && w.leaseUntil.toMillis() > now.getTime() && w.leaseOwner !== owner) return { kind: 'lease_held' as const };
    if (respectBackoff && w.nextAttemptAt && w.nextAttemptAt.toMillis() > now.getTime() && !(w.leaseUntil && w.leaseUntil.toMillis() <= now.getTime())) {
      return { kind: 'backoff' as const };
    }
    wr(deps, 1);
    const epoch = w.epoch + 1; // the FENCING TOKEN: every claim invalidates every earlier worker
    const leaseUntil = Timestamp.fromMillis(now.getTime() + lim(deps).leaseMs);
    tx.set(ref, {
      ...w, epoch, leaseOwner: owner, leaseUntil, nextAttemptAt: leaseUntil, attempts: w.attempts + 1, updatedAt: FieldValue.serverTimestamp(),
    });
    return {
      kind: 'claimed' as const,
      claim: { owner, epoch, generation: w.generation, times: claimedSnapshot(w.dirtyTimes), dates: claimedSnapshot(w.dirtyDates) },
    };
  });
}

/** Throws LEASE_LOST unless this worker still holds the newest epoch and an unexpired lease. */
function assertFence(w: WorkDoc, c: Claim, now: Date): void {
  if (w.epoch !== c.epoch || w.leaseOwner !== c.owner || !w.leaseUntil || w.leaseUntil.toMillis() <= now.getTime()) {
    throw new AggregationError('LEASE_LOST');
  }
}

// ------------------------------------------------------------------------------------------------ event access

const eventsCol = (db: Firestore) => db.collection('attendance_events');
const toMs = (v: unknown): number => (v instanceof Timestamp ? v.toMillis() : Number.NaN);

export function parseEvent(id: string, d: FirebaseFirestore.DocumentData): AttendanceEventInput {
  return {
    id, employeeUid: String(d.employeeUid ?? ''), officeId: String(d.officeId ?? ''), officeConfigVersion: d.officeConfigVersion,
    type: d.eventType, detectedAtMs: toMs(d.detectedAt), receivedAtMs: d.receivedAt instanceof Timestamp ? d.receivedAt.toMillis() : null,
    source: d.source, classification: d.classification, validationStatus: d.validationStatus,
    validationFlags: Array.isArray(d.validationFlags) ? d.validationFlags : [], locationCheck: d.locationCheck ?? null,
    latitude: d.latitude ?? null, longitude: d.longitude ?? null, accuracyMeters: d.accuracyMeters ?? null,
    registrationGeneration: d.registrationGeneration ?? null,
  };
}

export interface Loaded {
  timeline: EligibilityTimeline | null;
  inactiveAt: (ms: number) => boolean;
  timezone: string;
}

export async function loadEligibilityAndZone(deps: AggDeps, uid: string): Promise<Loaded> {
  const db = deps.db;
  const chain = await loadChain(db, uid);
  rd(deps, chain.kind === 'ok' ? 1 + chain.transitions.length : 1);
  const timeline: EligibilityTimeline | null =
    chain.kind === 'ok'
      ? { provenance: chain.head.provenance, transitions: chain.transitions.map((t) => ({ effectiveAtMs: t.effectiveAtMs, isActive: t.isActive })) }
      : null; // unavailable/inconsistent: every event is UNKNOWN eligibility, nothing is confirmed
  const normalized = normalizeTimeline(timeline);
  const office = await db.collection('office').doc('main').get();
  rd(deps, 1);
  const zone = office.exists && typeof office.data()?.timezone === 'string' ? (office.data()!.timezone as string) : DEFAULT_TIMEZONE;
  return { timeline, inactiveAt: (ms) => eligibilityAt(normalized, ms) === 'INACTIVE', timezone: zone };
}

async function pageThrough(
  q: Query, pageSize: number, maxPages: number, visit: (id: string, data: FirebaseFirestore.DocumentData) => 'continue' | 'stop',
  onFetched?: (documents: number) => void, run: (query: Query) => Promise<QuerySnapshot> = (x) => x.get(),
  prefetch?: (docs: readonly FirebaseFirestore.QueryDocumentSnapshot[]) => Promise<void>,
): Promise<'exhausted' | 'stopped' | 'limit'> {
  let cursor: DocumentSnapshot | undefined;
  for (let page = 0; page < maxPages; page++) {
    const snap = await run((cursor ? q.startAfter(cursor) : q).limit(pageSize));
    onFetched?.(snap.docs.length);
    if (prefetch) await prefetch(snap.docs);
    for (const d of snap.docs) if (visit(d.id, d.data()) === 'stop') return 'stopped';
    if (snap.docs.length < pageSize) return 'exhausted';
    cursor = snap.docs[snap.docs.length - 1];
  }
  return 'limit';
}

/** Is this stored event one the engine would CONSIDER (right office, valid, not known-ineligible)? */
function considered(e: AttendanceEventInput, inactiveAt: (ms: number) => boolean, asOfMs: number): boolean {
  // EXACTLY the engine's own admission rules (structure, scope, as-of filters, known-ineligible). The walks look for a CHECK_IN that the
  // engine will really process: an event it would drop (malformed, future, not yet received, ineligible) must never be taken as the
  // canonical resynchronization point.
  const structurallyValid =
    typeof e.id === 'string' && e.id.length > 0 && (e.type === 'CHECK_IN' || e.type === 'CHECK_OUT') && Number.isInteger(e.detectedAtMs) &&
    e.detectedAtMs > 0 && Number.isInteger(e.officeConfigVersion) && e.officeConfigVersion >= 1;
  if (!structurallyValid || e.officeId !== OFFICE_ID) return false;
  if (e.detectedAtMs > asOfMs) return false;
  if (typeof e.receivedAtMs === 'number' && Number.isFinite(e.receivedAtMs) && e.receivedAtMs > asOfMs) return false;
  // Mirrors the engine: an event ingestion flagged as NEAR an eligibility transition is kept (unverified), never dropped as ineligible.
  return !inactiveAt(e.detectedAtMs) || (e.validationFlags ?? []).includes('ELIGIBILITY_TRANSITION_NEARBY');
}

// ------------------------------------------------------------------------------------------------ affected dates

/**
 * Which local dates can change when something happens at instant [t]? Derived from the pairing algorithm: after any CHECK_IN the
 * state is canonical, so a change at [t] can only alter intervals from the PREVIOUS considered event up to the first CHECK_IN strictly
 * AFTER [t] (the resynchronization point). With no later CHECK_IN the interval is still open (INSIDE) only if the last event is a
 * CHECK_IN; then every date through today carries it.
 */
export async function affectedDates(deps: AggDeps, uid: string, t: number, loaded: Loaded): Promise<string[]> {
  const db = deps.db;
  const l = lim(deps);
  const asOf = nowOf(deps).getTime();
  const tz = loaded.timezone;
  let prev: AttendanceEventInput | null = null;
  const back = await pageThrough(
    eventsCol(db).where('employeeUid', '==', uid).where('detectedAt', '<', Timestamp.fromMillis(t)).orderBy('detectedAt', 'desc'),
    l.walkPageSize, Math.ceil(l.maxBackEvents / l.walkPageSize),
    (id, d) => { const e = parseEvent(id, d); if (considered(e, loaded.inactiveAt, asOf)) { prev = e; return 'stop'; } return 'continue'; },
    (n) => rd(deps, n),
  );
  if (back === 'limit') throw new AggregationError('CONTEXT_LIMIT');

  let resync: AttendanceEventInput | null = null;
  let last: AttendanceEventInput | null = null;
  const fwd = await pageThrough(
    eventsCol(db).where('employeeUid', '==', uid).where('detectedAt', '>=', Timestamp.fromMillis(t)).orderBy('detectedAt', 'asc'),
    l.walkPageSize, Math.ceil(l.maxForwardEvents / l.walkPageSize),
    (id, d) => {
      const e = parseEvent(id, d);
      if (!considered(e, loaded.inactiveAt, asOf)) return 'continue';
      last = e;
      if (e.type === 'CHECK_IN' && e.detectedAtMs > t) { resync = e; return 'stop'; }
      return 'continue';
    },
    (n) => rd(deps, n),
  );
  const startDate = localDateOf(Math.min(t, (prev as AttendanceEventInput | null)?.detectedAtMs ?? t), tz);
  const tDate = localDateOf(t, tz);
  let endDate: string;
  if (resync) endDate = localDateOf((resync as AttendanceEventInput).detectedAtMs, tz);
  else if (fwd === 'limit') endDate = localDateOf(asOf, tz); // unknown how far it reaches: be conservative
  else {
    const lastEvent = (last as AttendanceEventInput | null) ?? (prev as AttendanceEventInput | null);
    endDate = lastEvent?.type === 'CHECK_IN' ? localDateOf(asOf, tz) : localDateOf(Math.max(lastEvent?.detectedAtMs ?? t, t), tz);
  }
  if (endDate < tDate) endDate = tDate;
  // Stale carried-over days: an earlier calculation may have published summaries for LATER dates because an interval was still open then
  // (they carry `openPresence`). If this change resolves or moves that interval those days must be recalculated too, so the range reaches
  // the latest summary that still carries an open interval.
  const latest = await db.collection(DAILY_ATTENDANCE).where('employeeUid', '==', uid).orderBy('date', 'desc').limit(1).get();
  rd(deps, latest.docs.length);
  const lastDoc = latest.docs[0]?.data();
  if (lastDoc && lastDoc.openPresence && typeof lastDoc.date === 'string' && lastDoc.date > endDate) endDate = lastDoc.date;
  const dates = datesBetween(startDate, endDate);
  if (dates.length > l.maxDirtyDates) throw new AggregationError('DIRTY_OVERFLOW');
  return dates;
}

// ------------------------------------------------------------------------------------------------ context for a calculation

export interface Context {
  events: AttendanceEventInput[];
  timeline: EligibilityTimeline | null;
  officeVersions: Record<number, OfficeVersionGeometry>;
  timezone: string;
  eventsRead: number;
  /** Task 14: the corrections RELEVANT to this calculation (dates, event window, dependency closure), the original events a correction moved, the window they apply in, and the review pointers. */
  corrections: CorrectionRecord[];
  /** Correction documents read for this calculation (measurement; bounded by MAX_CORRECTION_DOCS_PER_CALC, fails closed beyond). */
  correctionsRead: number;
  extraOriginals: Map<string, AttendanceEventInput>;
  bounds: { fromMs: number; toMs: number };
  pointers: Map<string, ReviewPointer>;
}

/**
 * Loads exactly what the pairing algorithm needs for the dates [first..last]:
 *  - BACK: every event from the last CONSIDERED CHECK_IN before the first date's start (the state after a CHECK_IN is canonical, so
 *    nothing older can matter; if there is none, nothing older is needed) — not "one preceding event";
 *  - the dates themselves, in full;
 *  - FORWARD: the first considered event after the last date's end plus its same-instant group (it resolves an interval still open
 *    at the end, or a pending break).
 * Anything beyond the configured limits throws CONTEXT_LIMIT: history is never silently truncated.
 */
export async function loadContext(deps: AggDeps, uid: string, dates: readonly string[], loaded: Loaded, tx?: Transaction): Promise<Context> {
  const db = deps.db;
  const l = lim(deps);
  const run = (q: Query): Promise<QuerySnapshot> => (tx ? tx.get(q) : q.get());
  // Corrections are loaded by RELEVANCE (dates, event window, targets, dependency closure), never "all of the employee's history". An excluded/moved
  // original must not be taken as a resynchronization point; an administrator-added check-in may be one.
  const loader = new CorrectionLoader(db, uid, tx, undefined, (n) => rd(deps, n));
  const sorted = [...dates].sort();
  const asOf = nowOf(deps).getTime();
  const startMs = dayBounds(sorted[0], loaded.timezone).startMs;
  const endMs = dayBounds(sorted[sorted.length - 1], loaded.timezone).endMs;
  const events: AttendanceEventInput[] = [];
  let read = 0;
  try {
  await loader.byDates(sorted);
  await loader.closure();
  let suppressed = suppressedOriginalIds(loader.records());
  // Walk pages: before an event may be trusted as a resynchronization point, the corrections that target the page's check-ins are loaded.
  const prefetchWalk = async (docs: readonly FirebaseFirestore.QueryDocumentSnapshot[]): Promise<void> => {
    const ids = docs.filter((d) => d.data().eventType === 'CHECK_IN').map((d) => d.id);
    if (ids.length === 0) return;
    await loader.targeting(ids);
    await loader.closure();
    suppressed = suppressedOriginalIds(loader.records());
  };

  let windowStart = startMs;
  const back = await pageThrough(
    eventsCol(db).where('employeeUid', '==', uid).where('detectedAt', '<', Timestamp.fromMillis(startMs)).orderBy('detectedAt', 'desc'),
    l.walkPageSize, Math.ceil(l.maxBackEvents / l.walkPageSize),
    (id, d) => {
      const e = parseEvent(id, d);
      if (!suppressed.has(id) && considered(e, loaded.inactiveAt, asOf) && e.type === 'CHECK_IN') { windowStart = e.detectedAtMs; return 'stop'; }
      return 'continue';
    },
    (n) => { read += n; rd(deps, n); }, run, prefetchWalk,
  );
  if (back === 'limit') throw new AggregationError('CONTEXT_LIMIT');
  // The canonical resynchronization point is the LATEST effective check-in before the first date: an administrator-added (or moved) one may be later.
  const foundOriginal = windowStart < startMs;
  const latestAdmin = await loader.latestAdminCheckInBefore(startMs, foundOriginal ? windowStart : null, loaded.inactiveAt);
  if (latestAdmin !== null && (!foundOriginal || latestAdmin > windowStart)) windowStart = latestAdmin;

  const inside = await pageThrough(
    eventsCol(db).where('employeeUid', '==', uid).where('detectedAt', '>=', Timestamp.fromMillis(windowStart)).where('detectedAt', '<', Timestamp.fromMillis(endMs)).orderBy('detectedAt', 'asc'),
    l.pageSize, Math.ceil(l.maxEventsPerCalc / l.pageSize) + 1,
    (id, d) => { events.push(parseEvent(id, d)); return events.length > l.maxEventsPerCalc ? 'stop' : 'continue'; },
    (n) => { read += n; rd(deps, n); }, run,
  );
  if (inside === 'limit' || events.length > l.maxEventsPerCalc) throw new AggregationError('CONTEXT_LIMIT');

  let firstAfter: number | null = null;
  const fwd = await pageThrough(
    eventsCol(db).where('employeeUid', '==', uid).where('detectedAt', '>=', Timestamp.fromMillis(endMs)).orderBy('detectedAt', 'asc'),
    l.walkPageSize, Math.ceil(l.maxForwardEvents / l.walkPageSize),
    (id, d) => {
      const e = parseEvent(id, d);
      if (firstAfter !== null) { if (e.detectedAtMs === firstAfter) { events.push(e); return 'continue'; } return 'stop'; }
      if (suppressed.has(id) || !considered(e, loaded.inactiveAt, asOf)) { events.push(e); return 'continue'; }
      firstAfter = e.detectedAtMs;
      events.push(e);
      return 'continue';
    },
    (n) => { read += n; rd(deps, n); }, run, prefetchWalk,
  );
  if (fwd === 'limit' && firstAfter === null) throw new AggregationError('CONTEXT_LIMIT');
  if (events.length > l.maxEventsPerCalc) throw new AggregationError('CONTEXT_LIMIT');

  // Original events a correction MOVED into this window although they were detected elsewhere: fetched by id, never by a time query.
  const bounds = { fromMs: windowStart, toMs: firstAfter ?? Number.POSITIVE_INFINITY };
  // Everything that touches an instant of the event window (corrections cannot lie in the future, so the open end is bounded by asOf).
  await loader.byInstantRange(bounds.fromMs, Math.min(bounds.toMs, asOf + 86_400_000));
  await loader.closure();
  const corrections = loader.records();
  const extraOriginals = new Map<string, AttendanceEventInput>();
  const loadedIds = new Set(events.map((e) => e.id));
  const missing = [...movedOriginals(corrections)].filter(([id, t]) => !loadedIds.has(id) && t >= bounds.fromMs && t <= bounds.toMs).map(([id]) => id);
  if (missing.length > 0) {
    const refs = missing.map((id) => eventsCol(db).doc(id));
    const snaps = tx ? await tx.getAll(...refs) : await db.getAll(...refs);
    rd(deps, refs.length);
    for (const sn of snaps) {
      const e = sn.exists ? parseEvent(sn.id, sn.data()!) : null;
      if (e && e.employeeUid === uid && e.officeId === OFFICE_ID) extraOriginals.set(e.id, e);
    }
  }
  const pointers = new Map<string, ReviewPointer>();
  if (sorted.length > 0) {
    const refs = sorted.map((d) => db.collection(REVIEWS).doc(`${uid}_${d}`));
    const snaps = tx ? await tx.getAll(...refs) : await db.getAll(...refs);
    rd(deps, refs.length);
    snaps.forEach((sn, i) => {
      if (sn.exists) pointers.set(sorted[i], { acknowledgedDigest: typeof sn.data()!.acknowledgedDigest === 'string' ? sn.data()!.acknowledgedDigest : null });
    });
  }

  const versionSet = [...events, ...extraOriginals.values()].map((e) => e.officeConfigVersion);
  for (const r of corrections) if (r.officeConfigVersion !== undefined) versionSet.push(r.officeConfigVersion);
  const versions = [...new Set(versionSet.filter((v) => Number.isInteger(v) && v >= 1))];
  const officeVersions: Record<number, OfficeVersionGeometry> = {};
  if (versions.length > 0) {
    const snaps = await db.getAll(...versions.map((v) => db.collection('office_history').doc(historyId(v))));
    rd(deps, versions.length);
    snaps.forEach((s, i) => {
      const d = s.data();
      if (s.exists && d && typeof d.latitude === 'number' && typeof d.longitude === 'number' && typeof d.radiusMeters === 'number') {
        officeVersions[versions[i]] = { latitude: d.latitude, longitude: d.longitude, radiusMeters: d.radiusMeters };
      }
    });
  }
  return { events, timeline: loaded.timeline, officeVersions, timezone: loaded.timezone, eventsRead: read, corrections, correctionsRead: loader.docsRead, extraOriginals, bounds, pointers };
  } catch (e) {
    if (e instanceof CorrectionLimitError) throw new AggregationError('CORRECTION_LIMIT');
    throw e;
  }
}

// ------------------------------------------------------------------------------------------------ processing

export interface ProcessReport {
  status: 'idle' | 'lease_held' | 'backoff' | 'ok' | 'failed' | 'continues';
  errorCode?: AggregationErrorCode;
  datesWritten: number;
  datesUnchanged: number;
  chunks: number;
  eventsRead: number;
  /** Correction documents read (measurement). */
  correctionsRead?: number;
}

const emptyReport = (status: ProcessReport['status']): ProcessReport => ({ status, datesWritten: 0, datesUnchanged: 0, chunks: 0, eventsRead: 0 });

async function commitChunk(
  deps: AggDeps, uid: string, c: Claim, dates: readonly string[], expected: Record<string, string>,
  docs: Map<string, Record<string, unknown> | 'INCOMPLETE'>,
  incompleteBase: (date: string) => Parameters<typeof incompleteDoc>[0] | null,
): Promise<{ written: number; unchanged: number }> {
  const db = deps.db;
  const now = nowOf(deps);
  return db.runTransaction(async (tx: Transaction) => {
    const wSnap = await tx.get(workRef(db, uid));
    const w = readWork(uid, wSnap);
    assertFence(w, c, now);
    rd(deps, 1 + dates.length); wr(deps, 1);
    const refs = dates.map((d) => db.collection(DAILY_ATTENDANCE).doc(summaryDocId(uid, d)));
    const existing = await Promise.all(refs.map((r) => tx.get(r)));
    let written = 0;
    let unchanged = 0;
    dates.forEach((date, i) => {
      const cur = existing[i];
      const curData = cur.exists ? cur.data()! : undefined;
      // A summary written under a NEWER epoch is never overwritten by an older worker, whatever the work document says.
      if (curData && typeof curData.calcEpoch === 'number' && curData.calcEpoch > c.epoch) throw new AggregationError('LEASE_LOST');
      let doc = docs.get(date);
      if (doc === 'INCOMPLETE') { const b = incompleteBase(date); doc = b ? incompleteDoc(b, { epoch: c.epoch, generation: c.generation }) : undefined; }
      if (!doc) return;
      const isEmpty = doc.summaryStatus === 'NO_RECORDED_EVENTS';
      if (!curData && isEmpty) { unchanged++; return; } // never create a document that only says "nothing happened"
      if (curData && materialOf(curData) === materialOf(doc)) { unchanged++; return; } // identical result: no write (idempotent, no churn)
      tx.set(refs[i], { ...doc, updatedAt: FieldValue.serverTimestamp() });
      wr(deps, 1);
      written++;
    });
    // Clear ONLY the markers this worker claimed; anything marked after the claim (newer generation) survives.
    // A date that could only be marked INCOMPLETE keeps its marker: the work stays durable and reconciliation retries it (with backoff)
    // until the context fits or the limit is raised. Only successfully calculated dates are cleared.
    const clearable: Record<string, string> = {};
    for (const d of dates) if (docs.get(d) !== 'INCOMPLETE' && expected[d] !== undefined) clearable[d] = expected[d];
    const nextDates = clearClaimed(w.dirtyDates, clearable);
    tx.set(workRef(db, uid), { ...w, dirtyDates: nextDates, leaseUntil: Timestamp.fromMillis(now.getTime() + lim(deps).leaseMs), nextAttemptAt: Timestamp.fromMillis(now.getTime() + lim(deps).leaseMs), updatedAt: FieldValue.serverTimestamp() });
    return { written, unchanged };
  });
}

/**
 * Dirty times that are close together share ONE expansion. For t1 <= t2 the previous considered event, and the first CHECK_IN after, are
 * both non-decreasing in t, so the union of their affected ranges is exactly [start(t1) .. end(t2)]: only the cluster's first and last
 * time need walking (a 50-event backlog costs two expansions, not fifty). Clusters are split at gaps over 36 h so unrelated changes are
 * never merged into one long range.
 */
export function clusterTimes(times: readonly number[], maxGapMs: number = 36 * 3_600_000): Array<{ first: number; last: number }> {
  const sorted = [...new Set(times)].sort((a, b) => a - b);
  const out: Array<{ first: number; last: number }> = [];
  for (const t of sorted) {
    const c = out[out.length - 1];
    if (c && t - c.last <= maxGapMs) c.last = t;
    else out.push({ first: t, last: t });
  }
  return out;
}

async function expand(deps: AggDeps, uid: string, c: Claim, loaded: Loaded): Promise<{ dates: string[]; expected: Record<string, string> }> {
  const db = deps.db;
  const dates = new Set(Object.keys(c.dates));
  for (const cl of clusterTimes(Object.keys(c.times).map(Number))) {
    const a = await affectedDates(deps, uid, cl.first, loaded);
    const b = cl.last === cl.first ? a : await affectedDates(deps, uid, cl.last, loaded);
    for (const d of datesBetween(a[0], b[b.length - 1] >= a[0] ? b[b.length - 1] : a[a.length - 1])) dates.add(d);
  }
  const now = nowOf(deps);
  const token = newToken();
  await db.runTransaction(async (tx) => {
    const w = readWork(uid, await tx.get(workRef(db, uid)));
    assertFence(w, c, now);
    rd(deps, 1); wr(deps, 1);
    let dirtyDates: Markers = w.dirtyDates;
    for (const d of dates) dirtyDates = mark(dirtyDates, d, token);
    if (Object.keys(dirtyDates).length > lim(deps).maxDirtyDates) throw new AggregationError('DIRTY_OVERFLOW');
    tx.set(workRef(db, uid), { ...w, dirtyDates, dirtyTimes: clearClaimed(w.dirtyTimes, c.times), updatedAt: FieldValue.serverTimestamp() });
  });
  const expected: Record<string, string> = {};
  for (const d of dates) expected[d] = token;
  return { dates: [...dates].sort(), expected };
}

async function finish(deps: AggDeps, uid: string, c: Claim, outcome: { ok: true } | { ok: false; code: AggregationErrorCode }): Promise<boolean> {
  const db = deps.db;
  const now = nowOf(deps);
  return db.runTransaction(async (tx) => {
    const w = readWork(uid, await tx.get(workRef(db, uid)));
    rd(deps, 1); wr(deps, 1);
    if (w.epoch !== c.epoch || w.leaseOwner !== c.owner) return false; // someone newer owns it: leave their state alone
    const stillPending = pending(w);
    if (outcome.ok) {
      tx.set(workRef(db, uid), {
        ...w, leaseOwner: null, leaseUntil: null, attempts: 0, lastErrorCode: null, lastSuccessAt: Timestamp.fromDate(now),
        nextAttemptAt: stillPending ? Timestamp.fromDate(now) : null, updatedAt: FieldValue.serverTimestamp(),
      });
    } else {
      const attempts = Math.max(1, w.attempts);
      tx.set(workRef(db, uid), {
        ...w, leaseOwner: null, leaseUntil: null, lastErrorCode: outcome.code,
        // A range too large to enumerate is remembered as an explicit, recoverable state (see rescanEmployee), not dropped.
        overflow: w.overflow === true || outcome.code === 'DIRTY_OVERFLOW',
        nextAttemptAt: Timestamp.fromMillis(now.getTime() + backoffMs(attempts)), updatedAt: FieldValue.serverTimestamp(),
      });
    }
    return true;
  });
}

/**
 * Brings the employee's summaries up to date with every committed event. Safe to call concurrently and repeatedly: one worker holds the
 * lease; a delayed or duplicate invocation either finds nothing to do or loses the fence. Bounded: at most maxRunsPerInvocation
 * claims × maxChunksPerRun chunks; anything left stays durable (markers + nextAttemptAt) for the next invocation or reconciliation.
 */
export async function processEmployee(deps: AggDeps, uid: string, opts: { respectBackoff?: boolean } = {}): Promise<ProcessReport> {
  const l = lim(deps);
  const total = emptyReport('idle');
  for (let run = 0; run < l.maxRunsPerInvocation; run++) {
    const res = await claim(deps, uid, opts.respectBackoff ?? false);
    if (res.kind !== 'claimed') {
      if (run === 0) return emptyReport(res.kind);
      return { ...total, status: 'ok' };
    }
    const c = res.claim;
    try {
      await deps.failpoint?.('after_claim');
      await hook(deps, 'afterClaim');
      const w0 = readWork(uid, await workRef(deps.db, uid).get());
      rd(deps, 1);
      if (w0.overflow) throw new AggregationError('DIRTY_OVERFLOW');
      const loaded = await loadEligibilityAndZone(deps, uid);
      if (Object.keys(c.times).length > l.maxDirtyTimes) throw new AggregationError('DIRTY_OVERFLOW');
      const { dates, expected } = await expand(deps, uid, c, loaded);
      await deps.failpoint?.('after_expand');
      await hook(deps, 'afterExpand');
      let remaining = [...dates];
      for (let chunkNo = 0; chunkNo < l.maxChunksPerRun; chunkNo++) {
        const chunk = nextChunk(remaining, l.maxDatesPerChunk);
        if (chunk.length === 0) break;
        const asOf = nowOf(deps).getTime();
        const docs = new Map<string, Record<string, unknown> | 'INCOMPLETE'>();
        try {
          const ctx = await loadContext(deps, uid, chunk, loaded);
          total.eventsRead += ctx.eventsRead;
          total.correctionsRead = (total.correctionsRead ?? 0) + ctx.correctionsRead;
          await deps.failpoint?.('after_context');
          await hook(deps, 'afterContext');
          // Corrections (Task 14) are applied to the effective events before the unchanged engine runs; with none, this is the plain calculation.
          const computed = computeWithCorrections(uid, chunk, asOf, ctx);
          for (const s of computed.result.summaries) {
            const x = computed.extras.get(s.date)!;
            docs.set(s.date, summaryToDoc(s, { epoch: c.epoch, generation: c.generation }, { calculationStatus: 'COMPLETE', correction: x }));
          }
        } catch (e) {
          if (!(e instanceof AggregationError && (e.code === 'CONTEXT_LIMIT' || e.code === 'CORRECTION_LIMIT'))) throw e;
          for (const d of chunk) docs.set(d, 'INCOMPLETE'); // explicit "could not calculate", never wrong totals
          total.errorCode = e.code;
        }
        await deps.failpoint?.('before_commit');
        await hook(deps, 'beforeCommit');
        const r = await commitChunk(deps, uid, c, chunk, expected, docs, (date) => {
          const b = dayBounds(date, loaded.timezone);
          return { employeeUid: uid, date, timezone: loaded.timezone, dayStartMs: b.startMs, dayEndMs: b.endMs, asOfMs: asOf };
        });
        total.datesWritten += r.written;
        total.datesUnchanged += r.unchanged;
        total.chunks++;
        remaining = remaining.filter((d) => !chunk.includes(d));
      }
      const ownsIt = await finish(deps, uid, c, total.errorCode === 'CONTEXT_LIMIT' || total.errorCode === 'CORRECTION_LIMIT' ? { ok: false, code: total.errorCode } : { ok: true });
      if (!ownsIt) return { ...total, status: 'failed', errorCode: 'LEASE_LOST' };
      if (total.errorCode === 'CONTEXT_LIMIT' || total.errorCode === 'CORRECTION_LIMIT') return { ...total, status: 'failed' };
      if (remaining.length > 0) { total.status = 'continues'; return total; }
    } catch (e) {
      const code = errorCodeOf(e);
      if (code !== 'LEASE_LOST') await finish(deps, uid, c, { ok: false, code }).catch(() => undefined);
      return { ...total, status: 'failed', errorCode: code };
    }
    // Loop: events that arrived during this run left newer markers; claim again (bounded).
    total.status = 'ok';
  }
  return total.status === 'idle' ? { ...total, status: 'ok' } : total;
}

// ------------------------------------------------------------------------------------------------ reconciliation

export interface ReconcileReport {
  status: 'ok' | 'skipped';
  reason?: 'RUN_IN_PROGRESS';
  employeesProcessed: number;
  failures: number;
  closureEnqueued: number;
}

/**
 * Bounded, durable recovery: processes employees whose `nextAttemptAt` has passed (failed, pending, or a worker that died mid-run — its
 * lease doubles as the watchdog), then re-queues days that ended since their last calculation so the day-closed state is refreshed.
 * A run lock prevents overlapping reconciliation runs.
 */
export async function reconcile(deps: AggDeps): Promise<ReconcileReport> {
  const db = deps.db;
  const l = lim(deps);
  const now = nowOf(deps);
  const owner = deps.owner ?? randomUUID();
  const lockRef = db.collection(AGGREGATION_RUNS).doc('reconcile');
  const gotLock = await db.runTransaction(async (tx) => {
    const s = await tx.get(lockRef);
    const until = s.exists ? (s.data()!.leaseUntil as Timestamp | undefined)?.toMillis() ?? 0 : 0;
    if (until > now.getTime()) return false;
    tx.set(lockRef, { owner, leaseUntil: Timestamp.fromMillis(now.getTime() + l.reconcileLeaseMs), startedAt: Timestamp.fromDate(now) });
    return true;
  });
  if (!gotLock) return { status: 'skipped', reason: 'RUN_IN_PROGRESS', employeesProcessed: 0, failures: 0, closureEnqueued: 0 };

  let processed = 0;
  let failures = 0;
  let closure = 0;
  try {
    const due = await db.collection(AGGREGATION_WORK).where('nextAttemptAt', '<=', Timestamp.fromDate(now)).orderBy('nextAttemptAt').limit(l.reconcileBatch).get();
    const uids = new Set<string>(due.docs.map((d) => d.id));

    const ended = await db.collection(DAILY_ATTENDANCE).where('dayClosed', '==', false).where('dayEnd', '<=', Timestamp.fromDate(now)).orderBy('dayEnd').limit(l.closureBatch).get();
    for (const d of ended.docs) {
      const data = d.data();
      if (typeof data.employeeUid === 'string' && data.dayStart instanceof Timestamp) {
        await enqueue(deps, data.employeeUid, [data.dayStart.toMillis()]);
        uids.add(data.employeeUid);
        closure++;
      }
    }
    for (const uid of [...uids].slice(0, l.reconcileBatch + l.closureBatch)) {
      const r = await processEmployee({ ...deps, owner: undefined }, uid, { respectBackoff: true });
      processed++;
      if (r.status === 'failed') failures++;
    }
  } finally {
    await db.runTransaction(async (tx) => {
      const s = await tx.get(lockRef);
      if (s.exists && s.data()!.owner === owner) tx.delete(lockRef);
    });
  }
  return { status: 'ok', employeesProcessed: processed, failures, closureEnqueued: closure };
}


// ------------------------------------------------------------------------------------------------ recovery tools

export interface RescanReport { marked: number; next: string | null }

/**
 * Operator/emulator recovery for an employee whose affected range exceeded the dirty-date limit (`DIRTY_OVERFLOW`): marks the dates of
 * [from..to] dirty in windows no larger than the limit and returns the first date NOT yet marked (`next`), so a caller continues until it
 * is null. Only then are the overflow flag and the stuck time markers cleared. Nothing is calculated here (the normal worker does that),
 * and no summary is written, so no incomplete zero is ever presented as attendance in the meantime.
 */
export async function rescanEmployee(deps: AggDeps, uid: string, range: { from: string; to: string }): Promise<RescanReport> {
  const db = deps.db;
  const l = lim(deps);
  const all = datesBetween(range.from, range.to);
  const now = nowOf(deps);
  return db.runTransaction(async (tx) => {
    const w = readWork(uid, await tx.get(workRef(db, uid)));
    const room = Math.max(0, l.maxDirtyDates - Object.keys(w.dirtyDates).length);
    const window = all.slice(0, room);
    const generation = w.generation + 1;
    const token = newToken();
    let dirtyDates: Markers = w.dirtyDates;
    for (const d of window) dirtyDates = mark(dirtyDates, d, token);
    const complete = window.length === all.length;
    tx.set(workRef(db, uid), {
      ...w, generation, dirtyDates,
      dirtyTimes: clearClaimed(w.dirtyTimes, w.dirtyTimes),
      // An explicit operator rescan clears the overflow so the marked dates CAN be processed; where it must continue is recorded durably
      // (`rescanNext`) and returned, so an unfinished rescan is visible rather than silently dropped.
      overflow: false, rescanNext: complete ? null : all[window.length],
      lastErrorCode: null, nextAttemptAt: Timestamp.fromDate(now), updatedAt: FieldValue.serverTimestamp(),
    });
    return { marked: window.length, next: complete ? null : all[window.length] };
  });
}

export interface BackfillReport {
  status: 'ok' | 'skipped';
  scanned: number;
  employees: number;
  processed: number;
  done: boolean;
}

/**
 * Bounded, resumable, idempotent catch-up for attendance events that were committed BEFORE aggregation existed, or whose trigger delivery
 * was lost: it walks `attendance_events` by (receivedAt, id) from a DURABLE cursor (`aggregation_runs/backfill`), enqueues each employee's
 * detection times and lets the normal worker recompute. It never writes or modifies an event, fabricates nothing, creates no duplicates
 * (summary ids are deterministic and unchanged results are not rewritten) and respects the eligibility and office history exactly as the
 * live path does. A lease prevents overlapping runs; progress survives termination (the cursor only advances after the work is durable).
 * Not exposed as a deployed function: it is invoked from tests and the emulator-only entry point; production use would be a separate,
 * explicitly approved operation.
 */
export async function backfillEvents(deps: AggDeps, opts: { limit?: number; restart?: boolean } = {}): Promise<BackfillReport> {
  const db = deps.db;
  const l = lim(deps);
  const now = nowOf(deps);
  const owner = deps.owner ?? randomUUID();
  const limit = Math.max(1, Math.min(opts.limit ?? 200, 500));
  const ref = db.collection(AGGREGATION_RUNS).doc('backfill');
  const state = await db.runTransaction(async (tx) => {
    const snap = await tx.get(ref);
    const d = snap.data() ?? {};
    const until = (d.leaseUntil as Timestamp | undefined)?.toMillis() ?? 0;
    if (until > now.getTime() && d.owner !== owner) return null;
    tx.set(ref, {
      ...d, owner, leaseUntil: Timestamp.fromMillis(now.getTime() + l.reconcileLeaseMs),
      ...(opts.restart ? { cursorReceivedAt: null, cursorId: null, completed: false } : {}),
    });
    return opts.restart ? { cursorReceivedAt: null, cursorId: null } : { cursorReceivedAt: d.cursorReceivedAt ?? null, cursorId: d.cursorId ?? null };
  });
  if (!state) return { status: 'skipped', scanned: 0, employees: 0, processed: 0, done: false };

  let q: Query = db.collection('attendance_events').orderBy('receivedAt').orderBy(FieldPath.documentId());
  if (state.cursorReceivedAt instanceof Timestamp && typeof state.cursorId === 'string') q = q.startAfter(state.cursorReceivedAt, state.cursorId);
  const page = await q.limit(limit).get();
  rd(deps, page.docs.length);
  const byUid = new Map<string, number[]>();
  for (const d of page.docs) {
    const x = d.data();
    if (typeof x.employeeUid === 'string' && x.officeId === OFFICE_ID && x.detectedAt instanceof Timestamp) {
      const list = byUid.get(x.employeeUid) ?? [];
      list.push(x.detectedAt.toMillis());
      byUid.set(x.employeeUid, list);
    }
  }
  const per = Math.max(1, Math.floor(l.maxDirtyTimes / 2));
  for (const [uid, times] of byUid) {
    for (let i = 0; i < times.length; i += per) await enqueue(deps, uid, times.slice(i, i + per));
  }
  let processed = 0;
  for (const uid of [...byUid.keys()].slice(0, l.reconcileBatch)) {
    await processEmployee({ ...deps, owner: undefined }, uid);
    processed++;
  }
  const last = page.docs[page.docs.length - 1];
  const done = page.docs.length < limit;
  await db.runTransaction(async (tx) => {
    const snap = await tx.get(ref);
    if (snap.data()?.owner !== owner) return;
    tx.set(ref, {
      ...snap.data(), leaseUntil: null, completed: done, scanned: (snap.data()?.scanned ?? 0) + page.docs.length,
      ...(last ? { cursorReceivedAt: last.data().receivedAt, cursorId: last.id } : {}),
    });
  });
  return { status: 'ok', scanned: page.docs.length, employees: byUid.size, processed, done };
}
