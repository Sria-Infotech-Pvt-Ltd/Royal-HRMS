import axios, { AxiosError, type AxiosInstance, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { API } from "@/lib/api/endpoints";
import { onMasterDataCreated } from "./masterDataEvents";
import { watchMasterDataWrites, writeState } from "./masterDataWrites";

const QUIET_MS = 1000;

function answer(config: InternalAxiosRequestConfig, status: number): AxiosResponse {
  return { data: {}, status, statusText: "", headers: {}, config };
}

/** A client whose every request ends with `status`, or waits for `release`. */
function clientThat(status: () => number, wait?: Promise<void>): AxiosInstance {
  const client = axios.create({
    adapter: async config => {
      await wait;
      const response = answer(config, status());
      if (response.status >= 400) throw new AxiosError("refused", undefined, config, undefined, response);
      return response;
    },
  });
  watchMasterDataWrites(client);
  return client;
}

const later = () => Date.now() + QUIET_MS + 1;

describe("watchMasterDataWrites", () => {
  const heard = vi.fn();
  beforeEach(() => heard.mockReset());

  it("announces the record a successful save created, and nothing for a refused one or for reading", async () => {
    const stop = onMasterDataCreated(heard);
    await clientThat(() => 201).post(API.branches.list, {});
    expect(heard).toHaveBeenCalledExactlyOnceWith("branch", true);

    heard.mockReset();
    await clientThat(() => 400).post(API.branches.list, {}).catch(() => undefined);
    await clientThat(() => 200).get(API.branches.list);
    expect(heard).not.toHaveBeenCalled();

    stop();
    await clientThat(() => 201).post(API.branches.list, {});
    expect(heard).not.toHaveBeenCalled();
  });

  it("is busy while a save runs and for a moment after it, then settled", async () => {
    let release: () => void = () => undefined;
    const wait = new Promise<void>(resolve => { release = resolve; });
    const running = clientThat(() => 200, wait).patch(API.branches.detail("1"), {});
    await Promise.resolve();
    await Promise.resolve();
    expect(writeState(QUIET_MS, later())).toBe("busy");
    release();
    await running;
    expect(writeState(QUIET_MS)).toBe("busy");
    expect(writeState(QUIET_MS, later())).toBe("settled");
  });

  it("says so when the last save failed, but not for a login that is being renewed", async () => {
    await clientThat(() => 400).post(API.branches.list, {}).catch(() => undefined);
    expect(writeState(QUIET_MS, later())).toBe("failed");
    await clientThat(() => 401).post(API.branches.list, {}).catch(() => undefined);
    expect(writeState(QUIET_MS, later())).toBe("settled");
  });
});
