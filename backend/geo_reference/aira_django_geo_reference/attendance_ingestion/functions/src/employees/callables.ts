import { logger } from 'firebase-functions/v2';
import { onCall, type CallableRequest } from 'firebase-functions/v2/https';
import { getAuth } from 'firebase-admin/auth';
import { getFirestore } from 'firebase-admin/firestore';
import { requireActiveAdmin } from '../core/authorization';
import { describeForLog, toHttpsError } from '../core/errors';
import { createEmployee, setEmployeeActive, updateEmployee, type Deps, type EmployeeProfile } from './employee_service';

/** One region for every function; the Flutter client must use the same value. */
export const FUNCTIONS_REGION = 'asia-south1';

const options = { region: FUNCTIONS_REGION, maxInstances: 5 } as const;

type Op = (deps: Deps, adminUid: string, data: unknown) => Promise<EmployeeProfile>;

function secured(name: string, op: Op) {
  return onCall(options, async (request: CallableRequest) => {
    try {
      const deps: Deps = { auth: getAuth(), db: getFirestore() };
      const adminUid = await requireActiveAdmin(deps.db, request.auth?.uid);
      const profile = await op(deps, adminUid, request.data);
      return { employee: profile };
    } catch (e) {
      // Log a non-secret classification only (never request data, passwords or tokens).
      logger.warn(`${name} failed`, { reason: describeForLog(e) });
      throw toHttpsError(e);
    }
  });
}

export const createEmployeeFn = secured('createEmployee', createEmployee);
export const updateEmployeeFn = secured('updateEmployee', updateEmployee);
export const setEmployeeActiveFn = secured('setEmployeeActive', setEmployeeActive);
