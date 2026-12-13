import { AppError } from '../core/errors';
import { nowOf, type BaseDeps } from '../core/runtime';
import { MAX_EVENTS_PER_DAY, MAX_EVENTS_PER_WINDOW, MAX_REQUESTS_PER_WINDOW, RATE_WINDOW_MS } from './ingest_policy';

export const INGEST_LIMITS = 'ingest_limits'; // server-only

/**
 * Per-employee fixed-window limits kept in Firestore (one small document, one transaction per request).
 * It bounds the cost of a misbehaving or stolen client; it does NOT make fabricated events impossible.
 * Exceeding a limit is a retryable `resource-exhausted` for the whole request.
 */
export async function consumeRateLimit(deps: BaseDeps, uid: string, eventCount: number): Promise<void> {
  const ref = deps.db.collection(INGEST_LIMITS).doc(uid);
  await deps.db.runTransaction(async (tx) => {
    const now = nowOf(deps).getTime();
    const day = new Date(now).toISOString().slice(0, 10);
    const snap = await tx.get(ref);
    const cur = snap.data() ?? {};
    const windowStart = typeof cur.windowStartMs === 'number' && now - cur.windowStartMs < RATE_WINDOW_MS ? cur.windowStartMs : now;
    const sameWindow = windowStart === cur.windowStartMs;
    const requests = (sameWindow ? (cur.requests as number) : 0) + 1;
    const events = (sameWindow ? (cur.events as number) : 0) + eventCount;
    const dayEvents = (cur.dayKey === day ? (cur.dayEvents as number) : 0) + eventCount;
    if (requests > MAX_REQUESTS_PER_WINDOW || events > MAX_EVENTS_PER_WINDOW || dayEvents > MAX_EVENTS_PER_DAY) {
      throw new AppError('resource-exhausted', 'rate_limited', 'Too many requests. Try again later.');
    }
    tx.set(ref, { windowStartMs: windowStart, requests, events, dayKey: day, dayEvents });
  });
}
