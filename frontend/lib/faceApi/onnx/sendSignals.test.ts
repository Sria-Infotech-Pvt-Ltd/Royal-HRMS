import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args) } }));

import { hasSignals, sendCaptureSignals } from "./sendSignals";
import { API } from "@/lib/api/endpoints";

beforeEach(() => { post.mockReset(); });
afterEach(() => { vi.useRealTimers(); });

describe("sendCaptureSignals", () => {
  it("posts the signals for the capture session", async () => {
    post.mockResolvedValue({});
    expect(await sendCaptureSignals("sess-1", { passiveLivenessScore: 0.9, passiveLivenessModel: "fas" })).toBe(true);
    expect(post).toHaveBeenCalledWith(API.attendance.faceCaptureSignals, {
      capture_session_id: "sess-1", passive_liveness_score: 0.9, passive_liveness_model: "fas",
      shadow_embedding: null, shadow_model_version: "",
    });
  });

  it("sends nothing when there is nothing to send", async () => {
    expect(hasSignals({})).toBe(false);
    expect(await sendCaptureSignals("sess-1", {})).toBe(true);
    expect(post).not.toHaveBeenCalled();
  });

  it("reports a failure or a timeout instead of throwing", async () => {
    post.mockRejectedValueOnce(new Error("500"));
    expect(await sendCaptureSignals("s", { passiveLivenessScore: 0.5 })).toBe(false);
    vi.useFakeTimers();
    post.mockReturnValueOnce(new Promise(() => undefined));
    const pending = sendCaptureSignals("s", { shadowEmbedding: [1], shadowModelVersion: "v" });
    await vi.advanceTimersByTimeAsync(4100);
    expect(await pending).toBe(false);
  });
});
