/**
 * Operator-only, idempotent migration: initialize office history for an office that predates it.
 *
 *   FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 GCLOUD_PROJECT=demo-geo-attendance \
 *     node build/src/scripts/migrate_office_history.js
 *
 * Refuses anything but a `demo-*` project on a local Firestore emulator. Production execution is
 * deliberately NOT possible without an explicit, documented override that this repository never sets.
 * It never prints coordinates or other office values (only the action taken and version numbers).
 */
import { getFirestore } from 'firebase-admin/firestore';
import { initializeApp } from 'firebase-admin/app';
import { migrateOfficeHistory } from '../office/office_service';

export function assertSafeEnvironment(env: NodeJS.ProcessEnv): string {
  const project = env.GCLOUD_PROJECT ?? env.GOOGLE_CLOUD_PROJECT;
  if (!project) throw new Error('Refusing: GCLOUD_PROJECT is not set.');
  const override = env.ALLOW_PRODUCTION_OFFICE_MIGRATION === 'I-UNDERSTAND-THIS-WRITES-PRODUCTION';
  if (!project.startsWith('demo-') && !override) {
    throw new Error(`Refusing: "${project}" is not a demo emulator project.`);
  }
  const host = env.FIRESTORE_EMULATOR_HOST;
  if (project.startsWith('demo-')) {
    if (!host) throw new Error('Refusing: FIRESTORE_EMULATOR_HOST is not set for the demo project.');
    const h = host.replace(/^https?:\/\//, '').split(':')[0];
    if (!['localhost', '127.0.0.1', '::1', '0.0.0.0'].includes(h)) throw new Error('Refusing: not a local emulator host.');
  }
  if (env.GOOGLE_APPLICATION_CREDENTIALS && project.startsWith('demo-')) {
    throw new Error('Refusing: service-account credentials must not be present for an emulator run.');
  }
  return project;
}

if (require.main === module) {
  (async () => {
    try {
      const project = assertSafeEnvironment(process.env);
      initializeApp({ projectId: project });
      const report = await migrateOfficeHistory({ db: getFirestore() });
      console.log(`office history migration: ${report.status}${report.currentVersion ? ` (current version ${report.currentVersion}, first known ${report.firstKnownVersion})` : ''}`);
    } catch (e) {
      console.error((e as Error).message);
      process.exit(1);
    }
  })();
}
