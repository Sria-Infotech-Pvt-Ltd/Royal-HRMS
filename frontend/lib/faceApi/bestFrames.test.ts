import { describe, expect, it, vi } from "vitest";
import { captureBestDescriptors, type BestFrameDeps, type ScannedFrame } from "./bestFrames";

type Frame = { id: string };

const pass = (id: string, score: number): ScannedFrame<Frame> => ({ frame: { id }, score, reasons: [], codes: [] });
const reject = (codes: string[], reasons: string[] = []): ScannedFrame<Frame> => ({ frame: null, score: 0, reasons, codes });

interface DepOverrides {
  describeImpl?: (frame: Frame) => Promise<number[] | null>;
  isStale?: () => boolean;
}

function deps(scans: ScannedFrame<Frame>[], overrides: DepOverrides = {}) {
  const queue = [...scans];
  const scan = vi.fn(async (): Promise<ScannedFrame<Frame>> => queue.shift() ?? reject(["no_face"]));
  const describe = vi.fn(overrides.describeImpl ?? (async (frame: Frame): Promise<number[] | null> => [frame.id.length, 0.5]));
  const sleep = vi.fn(async (): Promise<void> => undefined);
  const all: BestFrameDeps<Frame> = { scan, describe, sleep, isStale: overrides.isStale ?? (() => false) };
  return { ...all, scan, describe, sleep };
}

const OPTIONS = { framesToCapture: 3, maxScans: 12, intervalMs: 250, spare: 1 };

describe("captureBestDescriptors", () => {
  it("scans until it has the frames plus one spare, then describes only the best ones", async () => {
    const d = deps([pass("a", 0.70), pass("b", 0.95), pass("c", 0.80), pass("d", 0.90), pass("never", 1)]);
    const outcome = await captureBestDescriptors(d, OPTIONS);
    expect(outcome.kind).toBe("ok");
    expect(d.scan).toHaveBeenCalledTimes(4);                         // stops at 3 + 1 spare
    expect(d.describe.mock.calls.map(([frame]: [Frame]) => frame.id)).toEqual(["b", "d", "c"]); // weakest ("a") dropped
    expect(d.sleep).toHaveBeenCalledTimes(3);                        // no pause before the first scan
  });

  it("the recognition network runs only on the chosen frames, never on rejected ones", async () => {
    const d = deps([reject(["detection_low"]), pass("a", 0.8), reject(["not_frontal"]), pass("b", 0.8), pass("c", 0.8), pass("d", 0.8)]);
    await captureBestDescriptors(d, OPTIONS);
    expect(d.describe).toHaveBeenCalledTimes(3);
  });

  it("reports every rejected scan's codes, with no_face when a scan found nothing", async () => {
    const d = deps([reject(["detection_low", "not_frontal"]), reject([]), pass("a", 1), pass("b", 1), pass("c", 1), pass("d", 1)]);
    const outcome = await captureBestDescriptors(d, OPTIONS);
    expect(outcome.kind === "ok" && outcome.rejectedCodes).toEqual([["detection_low", "not_frontal"], ["no_face"]]);
  });

  it("the spare covers a frame whose descriptor step finds no single face", async () => {
    const d = deps([pass("a", 0.9), pass("b", 0.8), pass("c", 0.7), pass("d", 0.6)], {
      describeImpl: async (frame: Frame) => (frame.id === "b" ? null : [1, 2]),
    });
    const outcome = await captureBestDescriptors(d, OPTIONS);
    expect(outcome.kind).toBe("ok");
    expect(outcome.kind === "ok" && outcome.descriptors).toHaveLength(3);
    expect(outcome.kind === "ok" && outcome.rejectedCodes).toEqual([["describe_failed"]]);
  });

  describe("with a time limit (punch in/out)", () => {
    const FAST = { framesToCapture: 3, maxScans: 20, intervalMs: 250, spare: 0, timeLimitMs: 3000, minFrames: 2 };
    /** Each scan takes a second. */
    const slowClock = () => { let now = 0; return vi.spyOn(performance, "now").mockImplementation(() => now += 500); };

    it("takes all three pictures when there is time", async () => {
      const d = deps([pass("a", 1), pass("b", 1), pass("c", 1), pass("d", 1)]);
      const outcome = await captureBestDescriptors(d, FAST);
      expect(outcome.kind === "ok" && outcome.descriptors).toHaveLength(3);
      expect(d.scan).toHaveBeenCalledTimes(3);
    });

    it("goes on with two once the time is up", async () => {
      const clock = slowClock();
      const d = deps([pass("a", 1), pass("b", 1), ...Array.from({ length: 18 }, () => reject(["detection_low"]))]);
      const outcome = await captureBestDescriptors(d, FAST);
      clock.mockRestore();
      expect(outcome.kind === "ok" && outcome.descriptors).toHaveLength(2);
      expect(d.scan.mock.calls.length).toBeLessThan(8);
    });

    it("never goes on with one, however long it takes", async () => {
      const clock = slowClock();
      const outcome = await captureBestDescriptors(deps([pass("a", 1)]), FAST);
      clock.mockRestore();
      expect(outcome.kind).toBe("not_enough");
      expect(outcome.kind === "not_enough" && outcome.scans).toBe(20);
    });

    it("a picture whose descriptor step fails leaves two, which is enough", async () => {
      const d = deps([pass("a", 1), pass("b", 1), pass("c", 1)], { describeImpl: async f => (f.id === "b" ? null : [1, 2]) });
      expect((await captureBestDescriptors(d, FAST)).kind).toBe("ok");
    });
  });

  it("succeeds without the spare when the scan budget runs out with exactly enough frames", async () => {
    const d = deps([pass("a", 1), pass("b", 1), pass("c", 1)]);
    const outcome = await captureBestDescriptors(d, { ...OPTIONS, maxScans: 3 });
    expect(outcome.kind).toBe("ok");
  });

  it("not enough passing frames: returns the user-facing reasons and never describes anything partial", async () => {
    const d = deps([pass("a", 1), reject(["too_dark"], ["Lighting too dark"]), reject(["no_face"])]);
    const outcome = await captureBestDescriptors(d, { ...OPTIONS, maxScans: 3 });
    expect(outcome.kind).toBe("not_enough");
    expect(outcome.kind === "not_enough" && outcome.reasonsPerAttempt).toEqual([["Lighting too dark"], []]);
    expect(outcome.kind === "not_enough" && outcome.scans).toBe(3);
  });

  it("names the best frame once, after scanning and before any descriptor", async () => {
    const order: string[] = [];
    const d = deps([pass("a", 0.7), pass("b", 0.95), pass("c", 0.8)], { describeImpl: async f => { order.push(`describe ${f.id}`); return [1]; } });
    await captureBestDescriptors({ ...d, onBest: f => order.push(`best ${f.id}`) }, { ...OPTIONS, spare: 0 });
    expect(order).toEqual(["best b", "describe b", "describe c", "describe a"]);
  });

  it("names no best frame and describes nothing when there are too few pictures", async () => {
    const d = deps([pass("a", 1), reject(["too_dark"])]);
    const onBest = vi.fn();
    expect((await captureBestDescriptors({ ...d, onBest }, { ...OPTIONS, maxScans: 2 })).kind).toBe("not_enough");
    expect(onBest).not.toHaveBeenCalled();
    expect(d.describe).not.toHaveBeenCalled();
  });

  it("not enough descriptors after the describe step is a failure too", async () => {
    const d = deps([pass("a", 1), pass("b", 1), pass("c", 1), pass("d", 1)], { describeImpl: async () => null });
    expect((await captureBestDescriptors(d, OPTIONS)).kind).toBe("not_enough");
  });

  it("a closed session (stale) stops at once and never describes", async () => {
    let stale = false;
    const d = deps([pass("a", 1), pass("b", 1), pass("c", 1), pass("d", 1)], { isStale: () => stale });
    d.scan.mockImplementationOnce(async () => { stale = true; return pass("a", 1); });
    expect((await captureBestDescriptors(d, OPTIONS)).kind).toBe("stale");
    expect(d.describe).not.toHaveBeenCalled();
  });

  it("a session closed during the describe step is stale too", async () => {
    let stale = false;
    const d = deps([pass("a", 1), pass("b", 1), pass("c", 1), pass("d", 1)], {
      isStale: () => stale,
      describeImpl: async () => { stale = true; return [1]; },
    });
    expect((await captureBestDescriptors(d, OPTIONS)).kind).toBe("stale");
  });
});
