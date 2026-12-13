/**
 * Operator-only, IDEMPOTENT recalculation of stored `daily_attendance` summaries through the SAME engine the triggers use.
 *
 * Why: summaries written under calculationVersion < CALCULATION_VERSION (outside time was counted on every date a gap touched) are stale.
 * What it does: scans `daily_attendance` (bounded pages), picks documents whose calculationVersion is missing or older than the engine's,
 * recomputes those dates from the immutable `attendance_events` + eligibility history (calculateDailyAttendance) and rewrites ONLY the
 * summary document when its material content differs. It never writes or deletes events, work documents or anything but daily_attendance.
 *
 * DEFAULT IS DRY-RUN (prints old vs new, writes nothing). `--apply` additionally requires an explicit `--project` and, outside the local
 * emulator, an explicit `--allow-projects` list given by the owner at run time. No project is hard-coded.
 *
 *   node scripts/recalculate_daily_attendance.js --project <id> [--apply --allow-projects a,b] [--uid U] [--from D --to D]
 *        [--page-size 100] [--max-docs 1000] [--start-after <docId>]
 *
 * Resumable: a rewritten summary carries the new calculationVersion, so a re-run skips it; the printed `next cursor` can be passed as
 * `--start-after` (also for dry runs). Re-running after completion changes nothing.
 */
import { initializeApp, getApps } from 'firebase-admin/app';
import { FieldValue, getFirestore, type Firestore, type Transaction } from 'firebase-admin/firestore';
import { CALCULATION_VERSION, calculateDailyAttendance } from '../attendance/calc';
import { DAILY_ATTENDANCE, OFFICE_ID, materialOf, nextChunk, summaryDocId, summaryToDoc } from '../attendance/aggregation/logic';
import { loadContext, loadEligibilityAndZone, type AggDeps } from '../attendance/aggregation/service';

export interface RecalcOptions {
  apply: boolean;
  uid?: string;
  from?: string;
  to?: string;
  pageSize: number;
  maxDocs: number;
  startAfter?: string;
  log?: (line: string) => void;
  /** Test seam: the as-of instant (defaults to the current time). */
  now?: () => number;
}

export interface RecalcReport {
  mode: 'DRY_RUN' | 'APPLY';
  scanned: number;
  stale: number;
  changed: number;
  unchangedExceptVersion: number;
  written: number;
  skippedConcurrent: number;
  skippedContextLimit: number;
  nextCursor: string | null;
}

/** Refuses anything ambiguous: demo/emulator confusion, missing project, apply without an owner-provided allow-list. */
export function assertSafeRun(argv: { project?: string; apply: boolean; allowProjects: string[] }, env: NodeJS.ProcessEnv): { project: string; emulator: boolean } {
  const project = argv.project;
  if (!project) throw new Error('Refusing: --project is required (no default project).');
  const emulatorHost = env.FIRESTORE_EMULATOR_HOST;
  const isDemo = project.startsWith('demo-');
  if (isDemo && !emulatorHost) throw new Error(`Refusing: "${project}" is a demo project but FIRESTORE_EMULATOR_HOST is not set.`);
  if (!isDemo && emulatorHost) throw new Error(`Refusing: FIRESTORE_EMULATOR_HOST is set but "${project}" is not a demo project (emulator/production confusion).`);
  const envProject = env.GCLOUD_PROJECT ?? env.GOOGLE_CLOUD_PROJECT;
  if (envProject && envProject !== project) throw new Error(`Refusing: --project "${project}" differs from the environment project "${envProject}".`);
  if (emulatorHost) {
    const host = emulatorHost.replace(/^https?:\/\//, '').split(':')[0];
    if (!['localhost', '127.0.0.1', '::1', '0.0.0.0'].includes(host)) throw new Error('Refusing: not a local emulator host.');
    if (env.GOOGLE_APPLICATION_CREDENTIALS) throw new Error('Refusing: service-account credentials must not be present for an emulator run.');
  }
  if (argv.apply && !emulatorHost && !argv.allowProjects.includes(project)) {
    throw new Error(`Refusing --apply: "${project}" is not in --allow-projects (the owner must list it explicitly at run time).`);
  }
  return { project, emulator: !!emulatorHost };
}

const isStale = (d: Record<string, unknown>) => typeof d.calculationVersion !== 'number' || d.calculationVersion < CALCULATION_VERSION;
const num = (v: unknown) => (typeof v === 'number' ? v : 0);

export async function recalculateDailyAttendance(db: Firestore, opts: RecalcOptions): Promise<RecalcReport> {
  const log = opts.log ?? (() => undefined);
  const deps: AggDeps = { db };
  const report: RecalcReport = {
    mode: opts.apply ? 'APPLY' : 'DRY_RUN', scanned: 0, stale: 0, changed: 0, unchangedExceptVersion: 0, written: 0,
    skippedConcurrent: 0, skippedContextLimit: 0, nextCursor: null,
  };
  const loadedByUid = new Map<string, Awaited<ReturnType<typeof loadEligibilityAndZone>>>();
  let cursor = opts.startAfter;

  while (report.scanned < opts.maxDocs) {
    let q = db.collection(DAILY_ATTENDANCE).orderBy('__name__').limit(Math.min(opts.pageSize, opts.maxDocs - report.scanned));
    if (cursor) q = q.startAfter(cursor);
    const page = await q.get();
    if (page.empty) { cursor = undefined; break; }
    cursor = page.docs[page.docs.length - 1].id;
    report.scanned += page.docs.length;

    const byUid = new Map<string, Array<{ date: string; data: Record<string, unknown> }>>();
    for (const doc of page.docs) {
      const data = doc.data();
      if (!isStale(data) || typeof data.employeeUid !== 'string' || typeof data.date !== 'string') continue;
      if (opts.uid && data.employeeUid !== opts.uid) continue;
      if (opts.from && data.date < opts.from) continue;
      if (opts.to && data.date > opts.to) continue;
      report.stale++;
      const list = byUid.get(data.employeeUid) ?? [];
      list.push({ date: data.date, data });
      byUid.set(data.employeeUid, list);
    }

    for (const [uid, items] of byUid) {
      let loaded = loadedByUid.get(uid);
      if (!loaded) { loaded = await loadEligibilityAndZone(deps, uid); loadedByUid.set(uid, loaded); }
      const oldByDate = new Map(items.map((i) => [i.date, i.data]));
      let remaining = items.map((i) => i.date).sort();
      while (remaining.length > 0) {
        const chunk = nextChunk(remaining);
        remaining = remaining.filter((d) => !chunk.includes(d));
        const asOf = (opts.now ?? Date.now)();
        let result;
        try {
          const ctx = await loadContext(deps, uid, chunk, loaded);
          result = calculateDailyAttendance({
            employeeUid: uid, officeId: OFFICE_ID, timezone: ctx.timezone, dates: chunk, calculationAsOfMs: asOf, events: ctx.events,
            eligibility: ctx.timeline, officeVersions: ctx.officeVersions,
          });
        } catch (e) {
          if ((e as { code?: string }).code === 'CONTEXT_LIMIT') { report.skippedContextLimit += chunk.length; log(`SKIP ${uid} ${chunk[0]}..${chunk[chunk.length - 1]}: context limit`); continue; }
          throw e;
        }
        for (const s of result.summaries) {
          const old = oldByDate.get(s.date)!;
          // Keep the fencing metadata of the existing document: this tool must neither outrank nor be outranked by a live worker.
          const doc = summaryToDoc(s, { epoch: num(old.calcEpoch), generation: num(old.sourceGeneration) }, { calculationStatus: 'COMPLETE' });
          const same = materialOf(old) === materialOf(doc);
          const diffBreak = num(old.breakSeconds) !== num(doc.breakSeconds);
          const diffPres = num(old.presenceSeconds) !== num(doc.presenceSeconds);
          const material = diffBreak || diffPres || JSON.stringify(old.reviewReasons ?? []) !== JSON.stringify(doc.reviewReasons) || old.status !== doc.status;
          if (material) report.changed++; else report.unchangedExceptVersion++;
          log(
            `${opts.apply ? 'APPLY' : 'DRY'} ${uid} ${s.date} v${String(old.calculationVersion ?? 'none')}->v${CALCULATION_VERSION} ` +
            `presence ${num(old.presenceSeconds)}->${num(doc.presenceSeconds)} break ${num(old.breakSeconds)}->${num(doc.breakSeconds)} ` +
            `unconfirmedOutside ${num(old.unconfirmedOutsideSeconds)}->${num(doc.unconfirmedOutsideSeconds)} ` +
            `reasons [${((old.reviewReasons as string[] | undefined) ?? []).join(',')}]->[${s.reviewReasons.join(',')}] ` +
            `status ${String(old.summaryStatus ?? old.status)}->${s.status}${same ? ' (no change)' : ''}`,
          );
          if (!opts.apply || same) continue;
          const ref = db.collection(DAILY_ATTENDANCE).doc(summaryDocId(uid, s.date));
          const ok = await db.runTransaction(async (tx: Transaction) => {
            const cur = await tx.get(ref);
            // A live worker may have rewritten it meanwhile (then it is no longer stale / no longer what we planned from): leave it.
            if (!cur.exists || !isStale(cur.data()!) || materialOf(cur.data()) !== materialOf(old)) return false;
            tx.set(ref, { ...doc, updatedAt: FieldValue.serverTimestamp() });
            return true;
          });
          if (ok) report.written++; else report.skippedConcurrent++;
        }
      }
    }
    if (page.docs.length < Math.min(opts.pageSize, opts.maxDocs)) { cursor = undefined; break; }
  }
  report.nextCursor = cursor ?? null;
  log(`SUMMARY mode=${report.mode} scanned=${report.scanned} stale=${report.stale} changed=${report.changed} versionOnly=${report.unchangedExceptVersion} written=${report.written} skippedConcurrent=${report.skippedConcurrent} skippedContextLimit=${report.skippedContextLimit} nextCursor=${report.nextCursor ?? 'DONE'}`);
  return report;
}

export function parseArgs(args: string[]): { project?: string; apply: boolean; allowProjects: string[]; opts: Omit<RecalcOptions, 'apply'> } {
  const out: { project?: string; apply: boolean; allowProjects: string[]; opts: Omit<RecalcOptions, 'apply'> } = {
    apply: false, allowProjects: [], opts: { pageSize: 100, maxDocs: 1000 },
  };
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    const val = () => { const v = args[++i]; if (v === undefined || v.startsWith('--')) throw new Error(`${a} needs a value`); return v; };
    if (a === '--apply') out.apply = true;
    else if (a === '--project') out.project = val();
    else if (a === '--allow-projects') out.allowProjects = val().split(',').map((s) => s.trim()).filter(Boolean);
    else if (a === '--uid') out.opts.uid = val();
    else if (a === '--from') out.opts.from = val();
    else if (a === '--to') out.opts.to = val();
    else if (a === '--page-size') out.opts.pageSize = Math.max(1, Math.min(500, Number(val())));
    else if (a === '--max-docs') out.opts.maxDocs = Math.max(1, Number(val()));
    else if (a === '--start-after') out.opts.startAfter = val();
    else throw new Error(`Unknown argument ${a}`);
  }
  return out;
}

export async function main(args: string[], env: NodeJS.ProcessEnv): Promise<RecalcReport> {
  const parsed = parseArgs(args);
  const { project, emulator } = assertSafeRun(parsed, env);
  if (getApps().length === 0) initializeApp({ projectId: project });
  const log = (l: string) => console.log(l);
  log(`project=${project} target=${emulator ? 'LOCAL EMULATOR' : 'REMOTE'} mode=${parsed.apply ? 'APPLY' : 'DRY_RUN'} calculationVersion=${CALCULATION_VERSION}`);
  return recalculateDailyAttendance(getFirestore(), { ...parsed.opts, apply: parsed.apply, log });
}

if (require.main === module) {
  main(process.argv.slice(2), process.env).then(() => process.exit(0), (e) => { console.error((e as Error).message); process.exit(1); });
}
