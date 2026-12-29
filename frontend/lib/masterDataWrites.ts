// Watches the app's own API calls so that saving a master record announces itself: no maintenance page has to do anything.
// It also knows whether a save is still running, because some pages save in two steps (a Company Code, then its admin) and the
// tab must not be closed between them.

import type { AxiosError, AxiosInstance } from "axios";
import { kindsCreatedBy } from "@/lib/masterData";
import { announceMasterDataCreated } from "@/lib/masterDataEvents";

let runningWrites = 0;
let lastWriteEndedAt = 0;
let hasLastWriteFailed = false;

const isWrite = (method: string | undefined): boolean => (method ?? "get").toLowerCase() !== "get";

function endWrite(hasFailed: boolean): void {
  runningWrites = Math.max(0, runningWrites - 1);
  lastWriteEndedAt = Date.now();
  hasLastWriteFailed = hasFailed;
}

/** "settled" once nothing has been saving for `quietMs`; "failed" when the last save did not go through. */
export function writeState(quietMs: number, now: number = Date.now()): "busy" | "settled" | "failed" {
  if (runningWrites > 0) return "busy";
  if (hasLastWriteFailed) return "failed";
  return now - lastWriteEndedAt >= quietMs ? "settled" : "busy";
}

/** Must be registered before clientApi's own response handling, which reshapes a failure so that it no longer names its request. */
export function watchMasterDataWrites(client: AxiosInstance): void {
  client.interceptors.request.use(config => {
    if (isWrite(config.method)) runningWrites += 1;
    return config;
  });
  client.interceptors.response.use(
    response => {
      const { method, url } = response.config;
      if (isWrite(method)) endWrite(false);
      if (method && url) kindsCreatedBy(method, url).forEach(announceMasterDataCreated);
      return response;
    },
    (failure: AxiosError) => {
      // A 401 is not the end of it: clientApi renews the login and sends the same request again, which is counted anew.
      if (failure.config && isWrite(failure.config.method)) endWrite(failure.response?.status !== 401);
      return Promise.reject(failure);
    },
  );
}
