import { logger } from 'firebase-functions/v2';
import { onCall } from 'firebase-functions/v2/https';
import { getFirestore } from 'firebase-admin/firestore';
import { requireActiveAdmin } from '../core/authorization';
import { describeForLog, toHttpsError } from '../core/errors';
import { FUNCTIONS_REGION } from '../employees/callables';
import { saveOffice } from './office_service';

/** Administrators only. Replaces direct client writes to office/main (history must be atomic). */
export const saveOfficeFn = onCall({ region: FUNCTIONS_REGION, maxInstances: 5 }, async (request) => {
  try {
    const db = getFirestore();
    const adminUid = await requireActiveAdmin(db, request.auth?.uid);
    return await saveOffice({ db }, adminUid, request.data);
  } catch (e) {
    logger.warn('saveOffice failed', { reason: describeForLog(e) });
    throw toHttpsError(e);
  }
});
