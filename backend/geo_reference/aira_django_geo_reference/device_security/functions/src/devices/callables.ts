import { logger } from 'firebase-functions/v2';
import { onCall, type CallableRequest } from 'firebase-functions/v2/https';
import { getAuth } from 'firebase-admin/auth';
import { getFirestore } from 'firebase-admin/firestore';
import { requireActiveAdmin, requireActiveEmployee } from '../core/authorization';
import { describeForLog, toHttpsError } from '../core/errors';
import { FUNCTIONS_REGION } from '../employees/callables';
import {
  adminChangeRegisteredDevice, adminDisableDeviceBinding, adminEnableDeviceBinding, adminGetEmployeeDevice, adminListDeviceHistory, adminListPendingDeviceChanges,
  adminOpenEnrollment, adminReviewDeviceChange, adminRevokeDevice,
} from './admin_flow';
import { beginDeviceAuth, cancelDeviceChange, completeDeviceAuth, getDeviceChangeStatus, requestDeviceChange, type DeviceDeps } from './employee_flow';

/** Same switch as `ingestAttendanceEvents` (default off: App Check cannot attest in the emulator / without Play Integrity). */
const enforceAppCheck = process.env.ENFORCE_APP_CHECK === 'true';
const options = { region: FUNCTIONS_REGION, maxInstances: 10, enforceAppCheck } as const;

const deps = (): DeviceDeps => ({ auth: getAuth(), db: getFirestore() });

function employeeCall(name: string, op: (d: DeviceDeps, uid: string, data: unknown) => Promise<unknown>) {
  return onCall(options, async (request: CallableRequest) => {
    try {
      const d = deps();
      const caller = await requireActiveEmployee(d.db, request.auth?.uid);
      return await op(d, caller.uid, request.data);
    } catch (e) {
      logger.warn(`${name} failed`, { reason: describeForLog(e) });
      throw toHttpsError(e);
    }
  });
}

function adminCall(name: string, op: (d: DeviceDeps, adminUid: string, data: unknown) => Promise<unknown>) {
  return onCall(options, async (request: CallableRequest) => {
    try {
      const d = deps();
      const adminUid = await requireActiveAdmin(d.db, request.auth?.uid);
      return await op(d, adminUid, request.data);
    } catch (e) {
      logger.warn(`${name} failed`, { reason: describeForLog(e) });
      throw toHttpsError(e);
    }
  });
}

export const beginDeviceAuthFn = employeeCall('beginDeviceAuth', beginDeviceAuth);
export const completeDeviceAuthFn = employeeCall('completeDeviceAuth', completeDeviceAuth);
export const requestDeviceChangeFn = employeeCall('requestDeviceChange', requestDeviceChange);
export const cancelDeviceChangeFn = employeeCall('cancelDeviceChange', cancelDeviceChange);
export const getDeviceChangeStatusFn = employeeCall('getDeviceChangeStatus', getDeviceChangeStatus);

export const adminEnableDeviceBindingFn = adminCall('adminEnableDeviceBinding', adminEnableDeviceBinding);
export const adminDisableDeviceBindingFn = adminCall('adminDisableDeviceBinding', adminDisableDeviceBinding);
export const adminReviewDeviceChangeFn = adminCall('adminReviewDeviceChange', adminReviewDeviceChange);
export const adminRevokeDeviceFn = adminCall('adminRevokeDevice', adminRevokeDevice);
export const adminOpenEnrollmentFn = adminCall('adminOpenEnrollment', adminOpenEnrollment);
export const adminChangeRegisteredDeviceFn = adminCall('adminChangeRegisteredDevice', adminChangeRegisteredDevice);
export const adminGetEmployeeDeviceFn = adminCall('adminGetEmployeeDevice', adminGetEmployeeDevice);
export const adminListDeviceHistoryFn = adminCall('adminListDeviceHistory', adminListDeviceHistory);
export const adminListPendingDeviceChangesFn = adminCall('adminListPendingDeviceChanges', adminListPendingDeviceChanges);
