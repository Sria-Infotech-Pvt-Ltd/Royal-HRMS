import { logger } from 'firebase-functions/v2';
import { onCall, type CallableRequest } from 'firebase-functions/v2/https';
import { getFirestore } from 'firebase-admin/firestore';
import { requireActiveAdmin } from '../core/authorization';
import { AppError, describeForLog, toHttpsError } from '../core/errors';
import { FUNCTIONS_REGION } from '../employees/callables';
import type { AggDeps } from '../attendance/aggregation/service';
import { acknowledgeReview, applyCorrection, previewCorrection, reverseCorrection } from './service';

/** Same switch as the other callables (default off: App Check cannot attest in the emulator). */
const enforceAppCheck = process.env.ENFORCE_APP_CHECK === 'true';
const options = { region: FUNCTIONS_REGION, maxInstances: 10, enforceAppCheck, timeoutSeconds: 120 } as const;

/** Administrator-only wrapper: the Admin SDK bypasses rules, so the server authorizes the caller itself, then maps failures to HttpsError. */
function adminCall(name: string, op: (deps: AggDeps, adminUid: string, data: unknown) => Promise<unknown>) {
  return onCall(options, async (request: CallableRequest) => {
    try {
      const deps: AggDeps = { db: getFirestore() };
      let adminUid: string;
      try {
        adminUid = await requireActiveAdmin(deps.db, request.auth?.uid);
      } catch (e) {
        if (e instanceof AppError && e.reason === 'not_admin') throw new AppError('permission-denied', 'NOT_ADMIN', e.message);
        throw e;
      }
      return await op(deps, adminUid, request.data);
    } catch (e) {
      logger.warn(`${name} failed`, { reason: describeForLog(e) });
      throw toHttpsError(e);
    }
  });
}

export const previewAttendanceCorrectionFn = adminCall('previewAttendanceCorrection', (d, _admin, data) => previewCorrection(d, data));
export const applyAttendanceCorrectionFn = adminCall('applyAttendanceCorrection', applyCorrection);
export const acknowledgeAttendanceReviewFn = adminCall('acknowledgeAttendanceReview', acknowledgeReview);
export const reverseAttendanceCorrectionFn = adminCall('reverseAttendanceCorrection', reverseCorrection);
