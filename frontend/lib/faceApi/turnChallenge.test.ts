import { beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args) } }));

import { randomDirection, requestTurnChallenge, turnInstruction, wrongWayHint } from "./turnChallenge";
import { isDirectedTurnEnabled } from "./flowConfig";
import { API } from "@/lib/api/endpoints";

beforeEach(() => { post.mockReset(); });

describe("requestTurnChallenge", () => {
  it("uses the server's direction for this capture session", async () => {
    post.mockResolvedValue({ data: { data: { direction: "right", expires_in: 180 } } });
    expect(await requestTurnChallenge("session-1")).toEqual({ direction: "right", fromServer: true });
    expect(post).toHaveBeenCalledWith(API.attendance.faceChallenge, { capture_session_id: "session-1" });
  });

  it("falls back to a local direction when the server cannot be reached or answers nonsense", async () => {
    post.mockRejectedValueOnce(new Error("offline"));
    const offline = await requestTurnChallenge("s");
    expect(offline.fromServer).toBe(false);
    expect(["left", "right"]).toContain(offline.direction);
    post.mockResolvedValueOnce({ data: { data: { direction: "up" } } });
    expect((await requestTurnChallenge("s")).fromServer).toBe(false);
  });
});

describe("randomDirection and wording", () => {
  it("maps the random draw to both directions", () => {
    expect(randomDirection(() => 0.1)).toBe("left");
    expect(randomDirection(() => 0.9)).toBe("right");
  });

  it("names the direction from the person's own point of view", () => {
    expect(turnInstruction("left")).toContain("your LEFT");
    expect(turnInstruction("right")).toContain("your RIGHT");
    expect(wrongWayHint("left")).toContain("LEFT");
  });
});

describe("isDirectedTurnEnabled", () => {
  it("is on only with exactly 1", () => {
    expect(isDirectedTurnEnabled("1")).toBe(true);
    for (const value of [undefined, "", "0", "true", "yes", " 1"]) expect(isDirectedTurnEnabled(value)).toBe(false);
  });
});
