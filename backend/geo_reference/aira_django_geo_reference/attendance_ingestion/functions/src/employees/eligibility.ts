import { Timestamp, type Firestore, type Transaction } from 'firebase-admin/firestore';

/**
 * Employee ELIGIBILITY HISTORY (Task 7.4.1): a server-controlled, append-only record of when an employee was allowed to
 * record attendance, so a later calculation can answer "was this employee eligible at the ORIGINAL detection time?".
 *
 *   employee_eligibility/{uid}                      head: current version/state + how the history began
 *   employee_eligibility/{uid}/transitions/v000001  one immutable document per eligibility change
 *
 * Only changes of the ELIGIBILITY state create a transition (a name edit never does). Clients can read or write nothing
 * here (rules); only the trusted functions and the migration utility write it, always in the SAME Firestore transaction
 * as the profile change they describe.
 */
export const ELIGIBILITY = 'employee_eligibility';
export const TRANSITIONS = 'transitions';

/**
 * How a history began:
 *  - PROVISIONED: the employee was created by `createEmployee`; the history is complete from the creation of the account.
 *  - BASELINE: the history is verified only FROM the first transition (migration of an existing employee, or the first
 *    status change of one that predates history). Everything earlier is UNKNOWN: it is never assumed to be active.
 */
export type Provenance = 'PROVISIONED' | 'BASELINE';
export type TransitionCause = 'PROVISIONED' | 'STATUS_CHANGE' | 'BASELINE_MIGRATION' | 'BASELINE_FIRST_CHANGE';

export const transitionId = (version: number) => `v${String(version).padStart(6, '0')}`;
export const MAX_TRANSITIONS = 2000;

export interface Head {
  currentVersion: number;
  currentIsActive: boolean;
  firstEffectiveAtMs: number;
  provenance: Provenance;
}

export interface Transition {
  version: number;
  isActive: boolean;
  previousIsActive: boolean | null;
  effectiveAtMs: number;
}

export interface NewTransition {
  isActive: boolean;
  previousIsActive: boolean | null;
  effectiveAt: Date;
  cause: TransitionCause;
  /** The administrator, or `system:provisioning` / `system:migration`. */
  changedBy: string;
  /** Idempotent identity of the operation that caused the change (a provisioning request id, ...). */
  operationId: string;
}

export const headRef = (db: Firestore, uid: string) => db.collection(ELIGIBILITY).doc(uid);

const ms = (v: unknown): number | null => (v instanceof Timestamp ? v.toMillis() : null);

export function parseHead(d: FirebaseFirestore.DocumentData | undefined): Head | null {
  if (!d) return null;
  const first = ms(d.firstEffectiveAt);
  if (
    !Number.isInteger(d.currentVersion) || d.currentVersion < 1 || typeof d.currentIsActive !== 'boolean' || first === null ||
    (d.provenance !== 'PROVISIONED' && d.provenance !== 'BASELINE')
  ) return null;
  return { currentVersion: d.currentVersion, currentIsActive: d.currentIsActive, firstEffectiveAtMs: first, provenance: d.provenance };
}

/**
 * Appends the NEXT transition inside the caller's transaction. [head] must have been read in the same transaction
 * (before any write). Version numbers are monotonic; the deterministic document id means two concurrent writers cannot
 * both create the same version (the loser's transaction retries and re-reads).
 */
export function appendTransition(
  tx: Transaction,
  db: Firestore,
  uid: string,
  head: FirebaseFirestore.DocumentSnapshot,
  next: NewTransition,
  firstProvenance: Provenance,
): number {
  const parsed = head.exists ? parseHead(head.data()) : null;
  if (head.exists && !parsed) throw new Error('eligibility head is malformed');
  const version = (parsed?.currentVersion ?? 0) + 1;
  const effectiveAt = Timestamp.fromDate(next.effectiveAt);
  tx.create(headRef(db, uid).collection(TRANSITIONS).doc(transitionId(version)), {
    uid, version, isActive: next.isActive, previousIsActive: next.previousIsActive, effectiveAt,
    cause: next.cause, changedBy: next.changedBy, operationId: next.operationId,
  });
  tx.set(headRef(db, uid), {
    uid,
    currentVersion: version,
    currentIsActive: next.isActive,
    firstEffectiveAt: parsed ? Timestamp.fromMillis(parsed.firstEffectiveAtMs) : effectiveAt,
    provenance: parsed ? parsed.provenance : firstProvenance,
    updatedAt: effectiveAt,
  });
  return version;
}

// ------------------------------------------------------------------ evaluation

export type ChainResult =
  | { kind: 'ok'; head: Head; transitions: Transition[] }
  | { kind: 'unavailable' } // never initialized: retry after the migration
  | { kind: 'inconsistent' }; // present but not self-consistent: fail safely, never guess

/** Loads and VALIDATES the whole (small) chain: consecutive versions, non-decreasing time, linked states, head agreement. */
export async function loadChain(db: Firestore, uid: string): Promise<ChainResult> {
  const head = await headRef(db, uid).get();
  if (!head.exists) return { kind: 'unavailable' };
  const h = parseHead(head.data());
  if (!h || h.currentVersion > MAX_TRANSITIONS) return { kind: 'inconsistent' };
  const snaps = await headRef(db, uid).collection(TRANSITIONS).orderBy('version').limit(MAX_TRANSITIONS + 1).get();
  const transitions: Transition[] = [];
  for (const s of snaps.docs) {
    const d = s.data();
    const at = ms(d.effectiveAt);
    if (at === null || typeof d.isActive !== 'boolean' || !Number.isInteger(d.version) || s.id !== transitionId(d.version)) {
      return { kind: 'inconsistent' };
    }
    transitions.push({ version: d.version, isActive: d.isActive, previousIsActive: typeof d.previousIsActive === 'boolean' ? d.previousIsActive : null, effectiveAtMs: at });
  }
  if (transitions.length !== h.currentVersion) return { kind: 'inconsistent' };
  for (let i = 0; i < transitions.length; i++) {
    const t = transitions[i];
    if (t.version !== i + 1) return { kind: 'inconsistent' };
    if (i > 0) {
      const p = transitions[i - 1];
      if (t.effectiveAtMs < p.effectiveAtMs || t.previousIsActive !== p.isActive || t.isActive === p.isActive) return { kind: 'inconsistent' };
    }
  }
  const last = transitions[transitions.length - 1];
  if (!last || last.isActive !== h.currentIsActive || transitions[0].effectiveAtMs !== h.firstEffectiveAtMs) return { kind: 'inconsistent' };
  return { kind: 'ok', head: h, transitions };
}

export type Eligibility =
  | { kind: 'eligible' }
  | { kind: 'ineligible' } // a KNOWN period in which the employee was not eligible
  | { kind: 'unknown' } // before verified history began (BASELINE): never assumed
  | { kind: 'boundary' }; // within the device-clock tolerance of a transition: flagged, never rejected

/**
 * Eligibility at the ORIGINAL detection time [atMs]. A transition is effective from its `effectiveAt` INCLUSIVE.
 * Device clocks are untrusted, so a detection within [toleranceMs] of any transition is 'boundary' (accepted with a
 * review flag) instead of being rejected on a few minutes of clock drift.
 */
export function evaluateAt(chain: { head: Head; transitions: Transition[] }, atMs: number, toleranceMs: number): Eligibility {
  const { transitions, head } = chain;
  const first = transitions[0];
  if (atMs < first.effectiveAtMs) {
    if (head.provenance === 'BASELINE') return toleranceMs > 0 && first.effectiveAtMs - atMs <= toleranceMs ? { kind: 'boundary' } : { kind: 'unknown' };
    // PROVISIONED: the account (and its history) did not exist yet.
    return toleranceMs > 0 && first.effectiveAtMs - atMs <= toleranceMs ? { kind: 'boundary' } : { kind: 'ineligible' };
  }
  // Tolerance applies around every transition EXCEPT the creation of a PROVISIONED account: nothing can be recorded before the account exists
  // and its owner has signed in, so a detection shortly AFTER creation is certain, not ambiguous (flagging it would mark every new employee's
  // first events for review). For a BASELINE the earlier time is unknown, so the first transition keeps its tolerance.
  if (toleranceMs > 0) {
    for (let i = head.provenance === 'PROVISIONED' ? 1 : 0; i < transitions.length; i++) {
      if (Math.abs(atMs - transitions[i].effectiveAtMs) <= toleranceMs) return { kind: 'boundary' };
    }
  }
  let state = first.isActive;
  for (const t of transitions) if (t.effectiveAtMs <= atMs) state = t.isActive;
  return state ? { kind: 'eligible' } : { kind: 'ineligible' };
}
