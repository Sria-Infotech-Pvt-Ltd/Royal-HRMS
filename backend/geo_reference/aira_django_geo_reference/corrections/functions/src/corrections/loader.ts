import { Timestamp, type Firestore, type Query, type QuerySnapshot, type Transaction } from 'firebase-admin/firestore';
import { adminCheckInTimes } from './effective';
import { ADDED_PREFIX, CORRECTIONS, MAX_CORRECTION_DOCS_PER_CALC, TIME_AFFECTING, parseCorrection, type CorrectionRecord } from './model';

/**
 * Bounded, relevance-based loading of the corrections ONE calculation needs (Task 14, section 9). Never "all corrections of an employee":
 *  - by date: every record whose `dateKeys` contain a calculated date;
 *  - by instant: every record whose effective time (`effectiveAt`) or targeted original time (`original.detectedAt`) lies in the event window;
 *  - by target: records that target a specific event id (walk candidates; `corr:<id>` events);
 *  - closure: the reversals of every loaded record (`targetCorrectionId`), the ADD_EVENT a loaded record targets (`corr:<id>`), and the
 *    records that target a loaded ADD_EVENT.
 * Every document returned counts against one per-calculation budget; exceeding it throws CorrectionLimitError (fail closed, never truncate).
 */
export class CorrectionLimitError extends Error {
  constructor() { super('CORRECTION_LIMIT'); this.name = 'CorrectionLimitError'; }
}

const IN_LIMIT = 30;
const PAGE = 25;
const chunks = <T>(xs: readonly T[], n: number): T[][] => { const o: T[][] = []; for (let i = 0; i < xs.length; i += n) o.push(xs.slice(i, i + n)); return o; };

export class CorrectionLoader {
  private readonly byId = new Map<string, CorrectionRecord>();
  private readonly reversalChecked = new Set<string>();
  private readonly targetChecked = new Set<string>();
  /** Correction documents returned by all queries/reads of this loader (duplicates counted): the measured read cost. */
  docsRead = 0;

  constructor(
    private readonly db: Firestore, private readonly uid: string, private readonly tx?: Transaction,
    private readonly limit: number = MAX_CORRECTION_DOCS_PER_CALC, private readonly onRead?: (n: number) => void,
  ) {}

  records(): CorrectionRecord[] { return [...this.byId.values()]; }

  private run(q: Query): Promise<QuerySnapshot> { return this.tx ? this.tx.get(q) : q.get(); }
  private col(): FirebaseFirestore.CollectionReference { return this.db.collection(CORRECTIONS); }

  private absorb(docs: readonly FirebaseFirestore.QueryDocumentSnapshot[] | FirebaseFirestore.DocumentSnapshot[]): CorrectionRecord[] {
    this.docsRead += docs.length;
    this.onRead?.(docs.length);
    if (this.docsRead > this.limit) throw new CorrectionLimitError();
    const added: CorrectionRecord[] = [];
    for (const d of docs) {
      if (!d.exists || this.byId.has(d.id)) continue;
      const r = parseCorrection(d.id, d.data());
      if (!r || r.employeeUid !== this.uid) continue; // foreign or unusable record: never part of this calculation
      this.byId.set(r.id, r);
      added.push(r);
    }
    return added;
  }

  private async queryAll(q: Query): Promise<void> {
    this.absorb((await this.run(q)).docs);
  }

  /** Records whose dateKeys contain one of [dates]. */
  async byDates(dates: readonly string[]): Promise<void> {
    for (const c of chunks([...new Set(dates)], IN_LIMIT)) {
      await this.queryAll(this.col().where('employeeUid', '==', this.uid).where('dateKeys', 'array-contains-any', c));
    }
  }

  /** Records that target any of the event ids (original events or `corr:<id>`). */
  async targeting(eventIds: readonly string[]): Promise<void> {
    const ids = [...new Set(eventIds)].filter((id) => !this.targetChecked.has(id));
    for (const c of chunks(ids, IN_LIMIT)) {
      await this.queryAll(this.col().where('targetEventId', 'in', c));
      for (const id of c) this.targetChecked.add(id);
    }
  }

  async getByIds(ids: readonly string[]): Promise<void> {
    const missing = [...new Set(ids)].filter((id) => !this.byId.has(id));
    if (missing.length === 0) return;
    const refs = missing.map((id) => this.col().doc(id));
    const snaps = this.tx ? await this.tx.getAll(...refs) : await this.db.getAll(...refs);
    this.absorb(snaps);
  }

  /** Records with an instant (effective time, or the targeted original time) inside [fromMs, toMs]. Paged; bounded by the budget. */
  async byInstantRange(fromMs: number, toMs: number): Promise<void> {
    for (const field of ['effectiveAt', 'original.detectedAt']) {
      let cursor: FirebaseFirestore.DocumentSnapshot | undefined;
      for (;;) {
        let q: Query = this.col().where('employeeUid', '==', this.uid).where(field, '>=', Timestamp.fromMillis(fromMs)).where(field, '<=', Timestamp.fromMillis(toMs)).orderBy(field, 'asc');
        if (cursor) q = q.startAfter(cursor);
        const snap = await this.run(q.limit(PAGE));
        this.absorb(snap.docs);
        if (snap.docs.length < PAGE) break;
        cursor = snap.docs[snap.docs.length - 1];
      }
    }
  }

  /**
   * The latest active administrator-added / time-corrected CHECK_IN strictly before [startMs] and after [floorMs] (the original resynchronization
   * point), or null. Scans downwards by effective time and stops as soon as nothing older can be later than the best candidate.
   */
  async latestAdminCheckInBefore(startMs: number, floorMs: number | null, inactiveAt: (ms: number) => boolean): Promise<number | null> {
    let cursor: FirebaseFirestore.DocumentSnapshot | undefined;
    let best: number | null = null;
    for (;;) {
      let q: Query = this.col().where('employeeUid', '==', this.uid).where('effectiveAt', '<', Timestamp.fromMillis(startMs));
      if (floorMs !== null) q = q.where('effectiveAt', '>', Timestamp.fromMillis(floorMs));
      q = q.orderBy('effectiveAt', 'desc');
      if (cursor) q = q.startAfter(cursor);
      const snap = await this.run(q.limit(PAGE));
      this.absorb(snap.docs);
      await this.closure();
      const cands = adminCheckInTimes(this.records()).filter((t) => t < startMs && (floorMs === null || t > floorMs) && !inactiveAt(t));
      if (cands.length > 0) best = Math.max(...cands);
      if (snap.docs.length < PAGE) return best;
      cursor = snap.docs[snap.docs.length - 1];
      const lastAt = (cursor.data() as FirebaseFirestore.DocumentData | undefined)?.effectiveAt;
      if (best !== null && lastAt instanceof Timestamp && lastAt.toMillis() <= best) return best;
    }
  }

  /** Completes the dependency closure of everything loaded so far (reversals, targeted ADD_EVENTs, records targeting loaded ADD_EVENTs). */
  async closure(): Promise<void> {
    for (let round = 0; round < 20; round++) {
      const recs = this.records();
      const needRev = recs.filter((r) => TIME_AFFECTING.includes(r.action) && !this.reversalChecked.has(r.id)).map((r) => r.id);
      const needAdd = recs.map((r) => r.targetEventId).filter((t): t is string => !!t && t.startsWith(ADDED_PREFIX)).map((t) => t.slice(ADDED_PREFIX.length));
      const addIds = recs.filter((r) => r.action === 'ADD_EVENT').map((r) => `${ADDED_PREFIX}${r.id}`);
      const before = this.byId.size;
      const checkedBefore = this.reversalChecked.size + this.targetChecked.size;
      for (const c of chunks(needRev, IN_LIMIT)) {
        await this.queryAll(this.col().where('targetCorrectionId', 'in', c));
        for (const id of c) this.reversalChecked.add(id);
      }
      await this.getByIds(needAdd);
      await this.targeting(addIds);
      if (this.byId.size === before && this.reversalChecked.size + this.targetChecked.size === checkedBefore) return;
    }
    throw new CorrectionLimitError(); // a dependency chain this deep is not legitimate: fail closed
  }
}
