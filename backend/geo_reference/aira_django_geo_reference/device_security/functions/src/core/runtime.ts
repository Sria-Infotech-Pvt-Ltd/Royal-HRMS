import type { Firestore } from 'firebase-admin/firestore';

/** The pieces every trusted service needs. Test seams are optional and never set in production. */
export interface BaseDeps {
  db: Firestore;
  now?: () => Date;
  /** Overrides the runtime project id (tests only). */
  projectId?: string;
  failpoint?: (step: string) => void | Promise<void>;
}

export const nowOf = (d: BaseDeps): Date => (d.now ? d.now() : new Date());

/**
 * The project this backend actually runs in, from TRUSTED runtime configuration (never from a
 * request). Cloud Functions and the emulators set GCLOUD_PROJECT / GOOGLE_CLOUD_PROJECT.
 */
export function serverProjectId(d?: BaseDeps): string {
  const id = d?.projectId ?? process.env.GCLOUD_PROJECT ?? process.env.GOOGLE_CLOUD_PROJECT;
  if (!id) throw new Error('The runtime project id is not configured.');
  return id;
}

/** `demo-*` projects are emulator-only; everything else is production. There is no other mode. */
export function serverEnvironment(d?: BaseDeps): 'production' | 'emulator' {
  return serverProjectId(d).startsWith('demo-') ? 'emulator' : 'production';
}
