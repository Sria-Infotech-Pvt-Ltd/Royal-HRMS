// Audit M2: the one-tap updated notice at a punch - when it is shown, and when the face picture may be sent.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args), get: vi.fn() } }));

import { API } from "@/lib/api/endpoints";
import { agreeToServerCheckNotice, needsServerCheckNotice, resetServerCheckNotice, shouldSendFaceCrop } from "./serverCheckNotice";
import { FACE_SWITCHES_OFF, faceSwitchStore } from "./runtimeSwitches";

function useSwitches(serverCrop: boolean, serverCheckNoticeNeeded: boolean): void {
  vi.spyOn(faceSwitchStore, "get").mockReturnValue({ ...FACE_SWITCHES_OFF, serverCrop, serverCheckNoticeNeeded });
}

beforeEach(() => {
  post.mockReset();
  resetServerCheckNotice();
  vi.stubEnv("NEXT_PUBLIC_FACE_SERVER_CROP", "");
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
});

describe("serverCheckNotice", () => {
  it("does nothing while the server check is off", () => {
    useSwitches(false, true);
    expect(needsServerCheckNotice()).toBe(false);
    expect(shouldSendFaceCrop()).toBe(false);
  });

  it("sends the picture when the check is on and no notice is needed", () => {
    useSwitches(true, false);
    expect(needsServerCheckNotice()).toBe(false);
    expect(shouldSendFaceCrop()).toBe(true);
  });

  it("shows the notice and holds the picture back until the person agrees", () => {
    useSwitches(true, true);
    expect(needsServerCheckNotice()).toBe(true);
    expect(shouldSendFaceCrop()).toBe(false);
  });

  it("agreeing never waits, records v3 on the server and lets the picture go from then on", () => {
    useSwitches(true, true);
    post.mockReturnValue(new Promise(() => {}));            // the request never answers: nothing waits for it
    agreeToServerCheckNotice();
    expect(post).toHaveBeenCalledWith(API.attendance.faceRegistration.acknowledgeNotice, { consent_text_version: "v3" });
    expect(needsServerCheckNotice()).toBe(false);
    expect(shouldSendFaceCrop()).toBe(true);
  });

  it("a failed agreement brings the notice back next time", async () => {
    useSwitches(true, true);
    post.mockRejectedValue(new Error("offline"));
    agreeToServerCheckNotice();
    await vi.waitFor(() => expect(needsServerCheckNotice()).toBe(true));
  });
});
