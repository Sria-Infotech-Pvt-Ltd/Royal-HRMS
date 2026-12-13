/**
 * Operator-only, idempotent: records a BASELINE eligibility state for employees that predate the eligibility history.
 *
 *   FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 GCLOUD_PROJECT=demo-geo-attendance \
 *     node build/src/scripts/migrate_employee_eligibility.js
 *
 * Refuses anything but a `demo-*` project on a LOCAL Firestore emulator, with NO override of any kind: this repository
 * cannot run it against production. Production migration is a separate, documented, explicitly approved procedure
 * (docs/architecture/employee_eligibility_history.md). It prints counts only, never identities.
 */
import { getFirestore } from 'firebase-admin/firestore';
import { initializeApp } from 'firebase-admin/app';
import { migrateEligibility } from '../employees/eligibility_migration';

export function assertDemoEmulatorOnly(env: NodeJS.ProcessEnv): string {
  const project = env.GCLOUD_PROJECT ?? env.GOOGLE_CLOUD_PROJECT;
  if (!project) throw new Error('Refusing: GCLOUD_PROJECT is not set.');
  if (!project.startsWith('demo-')) throw new Error(`Refusing: "${project}" is not a demo emulator project.`);
  const host = env.FIRESTORE_EMULATOR_HOST;
  if (!host) throw new Error('Refusing: FIRESTORE_EMULATOR_HOST is not set.');
  const h = host.replace(/^https?:\/\//, '').split(':')[0];
  if (!['localhost', '127.0.0.1', '::1', '0.0.0.0'].includes(h)) throw new Error('Refusing: not a local emulator host.');
  if (env.GOOGLE_APPLICATION_CREDENTIALS) throw new Error('Refusing: service-account credentials must not be present.');
  return project;
}

if (require.main === module) {
  (async () => {
    try {
      initializeApp({ projectId: assertDemoEmulatorOnly(process.env) });
      const r = await migrateEligibility({ db: getFirestore() });
      console.log(`employee eligibility migration: ${r.employees} employees, ${r.created} baselines recorded, ${r.skipped} unchanged, ${r.inconsistent} inconsistent`);
      if (r.inconsistent > 0) process.exitCode = 2;
    } catch (e) {
      console.error((e as Error).message);
      process.exit(1);
    }
  })();
}
