import { logger } from 'firebase-functions/v2';
import { onDocumentCreated } from 'firebase-functions/v2/firestore';
import { getFirestore } from 'firebase-admin/firestore';
import { createHash } from 'node:crypto';
import { FUNCTIONS_REGION } from '../employees/callables';
import { errorCodeOf } from '../attendance/aggregation/logic';
import { processEmployee, type AggDeps } from '../attendance/aggregation/service';
import { enqueueForCorrection } from './service';
import { parseCorrection } from './model';

const logId = (uid: string) => createHash('sha256').update(uid).digest('hex').slice(0, 10);

/**
 * Safety net for corrections: a committed correction marks its affected dates (and instants) dirty and runs the normal fenced worker. The apply
 * callable already did this; both are idempotent (unchanged results are not rewritten, newer summaries are never overwritten).
 * Failing to RECORD the pending work is rethrown so the platform retries the delivery (`retry: true`), exactly like the event trigger.
 */
export async function handleCorrectionCommitted(deps: AggDeps, id: string, data: FirebaseFirestore.DocumentData | undefined): Promise<void> {
  const rec = parseCorrection(id, data);
  if (!rec) { logger.warn('correction trigger skipped an unusable record', { code: 'INVALID_CORRECTION' }); return; }
  try {
    await enqueueForCorrection(deps, rec);
  } catch (e) {
    logger.error('correction enqueue failed; the delivery will be retried', { employee: logId(rec.employeeUid), code: errorCodeOf(e) });
    throw e;
  }
  try {
    const r = await processEmployee(deps, rec.employeeUid);
    logger.info('correction processed', { employee: logId(rec.employeeUid), status: r.status, written: r.datesWritten });
  } catch (e) {
    logger.error('correction processing failed; recorded for reconciliation', { employee: logId(rec.employeeUid), code: errorCodeOf(e) });
  }
}

export const aggregateOnAttendanceCorrectionFn = onDocumentCreated(
  { region: FUNCTIONS_REGION, maxInstances: 10, retry: true, document: 'attendance_corrections/{correctionId}' },
  async (event) => handleCorrectionCommitted({ db: getFirestore() }, event.params.correctionId, event.data?.data()),
);
