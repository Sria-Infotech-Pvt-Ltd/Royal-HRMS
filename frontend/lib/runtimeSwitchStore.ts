// Per-tab store for on/off switches an admin sets in the app (Settings) and the server hands to every signed-in
// browser - the Face ID upgrades (lib/faceApi/runtimeSwitches.ts) and live voice (lib/voiceStream/runtimeSwitch.ts).
//
// Safe by construction: every switch starts OFF and stays off when the request fails, so a missing or unreachable
// server behaves exactly like "switched off". Screens re-render through subscribe() when a value changes.
//
// NEVER ON THE CRITICAL PATH (user rule, Dec 2026: no latency versus production): a camera opening or a voice command
// calls refresh(), which never waits - it uses the values already here (fetched at login / when a screen opens) and
// asks the server again in the background once they are older than MAX_AGE_MS. load() waits only when NOTHING has
// been loaded yet; once values are known (even old ones) it answers at once and refreshes in the background.
// A SLOW answer is never thrown away: it is applied - and subscribers told - whenever it arrives.
import clientApi from "@/lib/clientApi";

export const SWITCH_MAX_AGE_MS = 60_000;
/** How long load() waits by default before going on with the current values (the request itself carries on). */
export const SWITCH_LOAD_TIMEOUT_MS = 2_500;

export interface SwitchStore<T> {
  /** The current values (the defaults until a load succeeded). */
  get(): T;
  /** Fetches the values unless fresh ones are already there; never rejects. Waits (up to `waitMs`) only when nothing
   *  was loaded yet; with values already known it resolves with them at once and refreshes in the background. */
  load(waitMs?: number): Promise<T>;
  /** Never waits: asks the server in the background unless the values are fresh. For the camera / voice hot paths. */
  refresh(): void;
  subscribe(listener: () => void): () => void;
  /** Tests only: back to the defaults, nothing loaded. */
  reset(): void;
}

/** A value baked into the build (NEXT_PUBLIC_*) wins when it is set: exactly "1" = on, anything else = off. Unset or
 *  empty = the in-app switch decides. */
export function resolveSwitch(buildValue: string | undefined, runtimeValue: boolean): boolean {
  if (buildValue !== undefined && buildValue !== "") return buildValue === "1";
  return runtimeValue;
}

function sameValues<T extends object>(a: T, b: T): boolean {
  const keys = Object.keys(a) as (keyof T)[];
  return keys.length === Object.keys(b).length && keys.every(key => a[key] === b[key]);
}

export function createSwitchStore<T extends object>(url: string, defaults: T, parse: (raw: unknown) => T): SwitchStore<T> {
  let current = defaults;
  let loadedAt = 0;
  let inFlight: Promise<T> | null = null;
  let generation = 0; // reset() makes an answer to an older request stale
  const listeners = new Set<() => void>();

  /** The request itself: no time limit of its own, never rejects, applies the values whenever they arrive. */
  async function request(): Promise<T> {
    const started = generation;
    try {
      const response = await clientApi.get(url);
      if (started !== generation) return current;
      // The standard envelope: { status, message, data }.
      const next = parse((response.data as { data?: unknown } | undefined)?.data);
      loadedAt = Date.now();
      if (!sameValues(current, next)) {
        current = next;
        listeners.forEach(listener => listener());
      }
    } catch {
      // Keep what we have (the defaults = off, or the last good values); try again on the next load().
    }
    return current;
  }

  const isFresh = () => loadedAt > 0 && Date.now() - loadedAt < SWITCH_MAX_AGE_MS;

  /** The shared request (one at a time). */
  function startRequest(): Promise<T> {
    if (!inFlight) {
      const started = request();
      inFlight = started;
      void started.finally(() => { if (inFlight === started) inFlight = null; });
    }
    return inFlight;
  }

  return {
    get: () => current,
    refresh() {
      if (!isFresh()) void startRequest();
    },
    load(waitMs = SWITCH_LOAD_TIMEOUT_MS) {
      if (isFresh()) return Promise.resolve(current);
      const answer = startRequest();
      if (loadedAt > 0) return Promise.resolve(current); // known but old: answer now, the refresh runs on
      let timer: ReturnType<typeof setTimeout> | undefined;
      const waitOver = new Promise<T>(resolve => { timer = setTimeout(() => resolve(current), waitMs); });
      return Promise.race([answer, waitOver]).finally(() => clearTimeout(timer));
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    reset() {
      generation += 1;
      current = defaults;
      loadedAt = 0;
      inFlight = null;
      listeners.clear();
    },
  };
}
