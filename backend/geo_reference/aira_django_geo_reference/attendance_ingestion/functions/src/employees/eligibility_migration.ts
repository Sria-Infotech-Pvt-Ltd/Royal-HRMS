import type { Firestore } from 'firebase-admin/firestore';
import { USERS } from './employee_service';
import { appendTransition, headRef, parseHead } from './eligibility';

export interface EligibilityMigrationReport {
  employees: number;
  /** A BASELINE was recorded: history is verified from now, everything earlier stays UNKNOWN. */
  created: number;
  /** History already existed and agrees with the profile: untouched (idempotent). */
  skipped: number;
  /** History exists but disagrees with the profile: reported, NEVER overwritten. */
  inconsistent: number;
}

/**
 * Operator-only, idempotent: records the ONE thing that can honestly be established for an employee that predates the
 * history - their state RIGHT NOW. It never assumes the employee was continuously active, never invents an earlier
 * activation or deactivation, and never overwrites existing history. Admin accounts are not employees and are skipped.
 */
export async function migrateEligibility(deps: { db: Firestore; now?: () => Date }): Promise<EligibilityMigrationReport> {
  const report: EligibilityMigrationReport = { employees: 0, created: 0, skipped: 0, inconsistent: 0 };
  const users = await deps.db.collection(USERS).where('role', '==', 'employee').get();
  for (const u of users.docs) {
    report.employees++;
    const outcome = await deps.db.runTransaction(async (tx) => {
      const [profile, head] = await Promise.all([tx.get(u.ref), tx.get(headRef(deps.db, u.id))]);
      if (!profile.exists || profile.data()?.role !== 'employee') return 'skipped' as const;
      const isActive = profile.data()?.isActive === true;
      if (head.exists) {
        const h = parseHead(head.data());
        return h && h.currentIsActive === isActive ? ('skipped' as const) : ('inconsistent' as const);
      }
      appendTransition(
        tx, deps.db, u.id, head,
        {
          isActive, previousIsActive: null, effectiveAt: deps.now ? deps.now() : new Date(), cause: 'BASELINE_MIGRATION',
          changedBy: 'system:migration', operationId: 'migration:baseline',
        },
        'BASELINE',
      );
      return 'created' as const;
    });
    report[outcome]++;
  }
  return report;
}
