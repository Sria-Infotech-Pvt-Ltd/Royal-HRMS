import { logger } from 'firebase-functions/v2';
import { onDocumentCreated } from 'firebase-functions/v2/firestore';
import { onSchedule } from 'firebase-functions/v2/scheduler';
import { onRequest } from 'firebase-functions/v2/https';
import { Timestamp, getFirestore } from 'firebase-admin/firestore';
import { createHash } from 'node:crypto';
import { FUNCTIONS_REGION } from '../../employees/callables';
import { serverEnvironment } from '../../core/runtime';
import { OFFICE_ID, errorCodeOf } from './logic';
import { backfillEvents, enqueueWithRetry, processEmployee, reconcile, rescanEmployee, type AggDeps } from './service';

/**
 * Trusted, server-side aggregation entry points (Task 7.4.3). They listen to the immutable SOURCES (attendance events and eligibility
 * transitions) — never to `daily_attendance` or `aggregation_work`, so a summary write cannot trigger itself.
 *
 * Attendance ingestion is a separate function that has already committed and ACKNOWLEDGED the event before any of this runs; nothing
 * here can fail, delay or roll back that acknowledgement. A PROCESSING failure is recorded durably (error code + backoff) and retried by
 * reconciliation; a failure to record the pending work itself is rethrown so the platform retries the delivery (see handleCommitted).
 */
// `retry: true`: a delivery whose durable enqueue failed must be retried by the platform (see handleCommitted).
const opts = { region: FUNCTIONS_REGION, maxInstances: 10, retry: true } as const;

/** A non-reversible short id for logs: the uid itself is personal data and is never logged. */
const logId = (uid: string) => createHash('sha256').update(uid).digest('hex').slice(0, 10);

/**
 * The ONE place that decides what a failure means.
 *  - Recording the pending work (enqueue) failed: the event is committed but nothing durable says "recalculate". The error is RETHROWN so
 *    the platform retries this delivery (the triggers are registered with `retry: true`); swallowing it would lose the event for good.
 *  - Processing failed: the pending work is already durable (markers, backoff, error code), reconciliation retries it, so it is only
 *    logged — retrying the trigger as well would just duplicate that.
 */
export async function handleCommitted(deps: AggDeps, uid: string, times: number[], source: string): Promise<void> {
  try {
    await enqueueWithRetry(deps, uid, times);
  } catch (e) {
    logger.error('aggregation enqueue failed; the delivery will be retried', { source, employee: logId(uid), code: errorCodeOf(e) });
    throw e;
  }
  try {
    const r = await processEmployee(deps, uid);
    logger.info('aggregation processed', { source, employee: logId(uid), status: r.status, written: r.datesWritten, unchanged: r.datesUnchanged, code: r.errorCode });
  } catch (e) {
    logger.error('aggregation failed; recorded for reconciliation', { source, employee: logId(uid), code: errorCodeOf(e) });
  }
}

const enqueueAndProcess = (uid: string, times: number[], source: string) => handleCommitted({ db: getFirestore() }, uid, times, source);

/** A committed attendance event → mark its detection time dirty and bring the employee's summaries up to date. */
export const aggregateOnAttendanceEventFn = onDocumentCreated({ ...opts, document: 'attendance_events/{eventId}' }, async (event) => {
  const d = event.data?.data();
  const uid = d?.employeeUid;
  if (typeof uid !== 'string' || uid.length === 0 || d?.officeId !== OFFICE_ID || !(d?.detectedAt instanceof Timestamp)) {
    logger.warn('aggregation skipped an unusable attendance event', { code: 'INVALID_EVENT' });
    return;
  }
  await enqueueAndProcess(uid, [d.detectedAt.toMillis()], 'attendance_event');
});

/** An eligibility change can alter which intervals are confirmed: re-evaluate around its effective time. */
export const aggregateOnEligibilityTransitionFn = onDocumentCreated(
  { ...opts, document: 'employee_eligibility/{uid}/transitions/{version}' },
  async (event) => {
    const d = event.data?.data();
    const uid = event.params.uid;
    if (!uid || !(d?.effectiveAt instanceof Timestamp)) {
      logger.warn('aggregation skipped an unusable eligibility transition', { code: 'INVALID_TRANSITION' });
      return;
    }
    // The FIRST transition (provisioning, or a baseline) cannot change any existing summary: nothing before it was ever eligible (PROVISIONED)
    // or it was UNKNOWN before and stays UNKNOWN (BASELINE), and events detected after it only arrive after it. Re-evaluating from the account's
    // creation date would only schedule hundreds of empty days, so it is skipped. Every later change re-evaluates around its effective time.
    if (d.version === 1) return;
    await enqueueAndProcess(uid, [d.effectiveAt.toMillis()], 'eligibility_transition');
  },
);

/**
 * Production reconciliation (every 5 minutes). Needs Cloud Scheduler (and therefore a billing-enabled project); it is NOT deployed here.
 * `maxInstances: 1` plus the run lock in `reconcile` prevent overlapping runs.
 */
export const reconcileAggregationFn = onSchedule(
  { region: FUNCTIONS_REGION, schedule: 'every 5 minutes', timeZone: 'Etc/UTC', maxInstances: 1, timeoutSeconds: 240, retryCount: 0 },
  async () => {
    try {
      const r = await reconcile({ db: getFirestore() });
      logger.info('aggregation reconciliation', { status: r.status, processed: r.employeesProcessed, failures: r.failures, closure: r.closureEnqueued });
    } catch (e) {
      logger.error('aggregation reconciliation failed', { code: errorCodeOf(e) });
    }
  },
);

/** EMULATOR-ONLY manual reconciliation entry point (the scheduler does not run in the emulator). Refuses everything else. */
export const reconcileAggregationEmulatorFn = onRequest({ region: FUNCTIONS_REGION, maxInstances: 1 }, async (req, res) => {
  if (process.env.FUNCTIONS_EMULATOR !== 'true' || serverEnvironment() !== 'emulator' || req.method !== 'POST') {
    res.status(404).send('Not found');
    return;
  }
  try {
    res.json(await reconcile({ db: getFirestore() }));
  } catch (e) {
    res.status(500).json({ code: errorCodeOf(e) });
  }
});

/**
 * EMULATOR-ONLY recovery tools: `{op:'backfill', limit?, restart?}` catches up events committed before aggregation existed (or whose delivery was
 * lost); `{op:'rescan', uid, from, to}` clears a DIRTY_OVERFLOW by re-marking a date range in windows. Same guard as the reconcile entry point.
 */
export const aggregationToolsEmulatorFn = onRequest({ region: FUNCTIONS_REGION, maxInstances: 1 }, async (req, res) => {
  if (process.env.FUNCTIONS_EMULATOR !== 'true' || serverEnvironment() !== 'emulator' || req.method !== 'POST') {
    res.status(404).send('Not found');
    return;
  }
  const body = (req.body ?? {}) as Record<string, unknown>;
  try {
    const deps = { db: getFirestore() };
    if (body.op === 'backfill') res.json(await backfillEvents(deps, { limit: Number(body.limit) || undefined, restart: body.restart === true }));
    else if (body.op === 'rescan' && typeof body.uid === 'string' && typeof body.from === 'string' && typeof body.to === 'string') {
      res.json(await rescanEmployee(deps, body.uid, { from: body.from, to: body.to }));
    } else res.status(400).json({ code: 'BAD_REQUEST' });
  } catch (e) {
    res.status(500).json({ code: errorCodeOf(e) });
  }
});
