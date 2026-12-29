// "A new master record was saved", told to every open form: in this tab directly, and in the person's other tabs of the app
// through a BroadcastChannel (the form that asked for the record waits in another tab). Only the kind is sent, never the record.

import { isMasterKind, type MasterKind } from "@/lib/masterData";

const CHANNEL_NAME = "aira-master-data";

/** `isHere` is true when the record was saved in this same tab. */
export type MasterCreatedListener = (kind: MasterKind, isHere: boolean) => void;

const listeners = new Set<MasterCreatedListener>();
let channel: BroadcastChannel | null = null;

function notify(kind: MasterKind, isHere: boolean): void {
  [...listeners].forEach(listener => listener(kind, isHere));
}

function openChannel(): BroadcastChannel | null {
  if (channel || typeof window === "undefined" || typeof BroadcastChannel === "undefined") return channel;
  channel = new BroadcastChannel(CHANNEL_NAME);
  channel.onmessage = (event: MessageEvent<unknown>) => { if (isMasterKind(event.data)) notify(event.data, false); };
  return channel;
}

/** Calls `listener` each time a master record is created, in any tab. Returns an unsubscribe. */
export function onMasterDataCreated(listener: MasterCreatedListener): () => void {
  openChannel();
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function announceMasterDataCreated(kind: MasterKind): void {
  notify(kind, true);
  openChannel()?.postMessage(kind);
}
