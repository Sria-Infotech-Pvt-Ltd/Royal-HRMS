import { logger } from 'firebase-functions/v2';
import { onCall } from 'firebase-functions/v2/https';
import { getFirestore } from 'firebase-admin/firestore';
import { requireActiveEmployee } from '../core/authorization';
import { assertDeviceAuthorized } from '../devices/authorize';
import { describeForLog, toHttpsError } from '../core/errors';
import { FUNCTIONS_REGION } from '../employees/callables';
import { ingestAttendanceEvents } from './ingest_service';

/**
 * App Check is a PRODUCTION requirement (it cannot attest in the emulator). It is switched by
 * configuration, defaulting to off so local development and tests work; see the ingestion docs.
 */
const enforceAppCheck = process.env.ENFORCE_APP_CHECK === 'true';

export const ingestAttendanceEventsFn = onCall(
  { region: FUNCTIONS_REGION, maxInstances: 10, timeoutSeconds: 60, enforceAppCheck },
  async (request) => {
    try {
      const db = getFirestore();
      const caller = await requireActiveEmployee(db, request.auth?.uid);
      // Task 13: employees with an enforced device binding must come from their registered device (live registry check).
      const device = await assertDeviceAuthorized(db, caller.uid, request.auth?.token);
      return await ingestAttendanceEvents({ db }, { ...caller, device }, request.data);
    } catch (e) {
      // A non-secret classification only (never event data, coordinates or tokens).
      logger.warn('ingestAttendanceEvents failed', { reason: describeForLog(e) });
      throw toHttpsError(e);
    }
  },
);
