// @vitest-environment jsdom
// The precompile must be invisible when it cannot run or fails: it answers false, never throws, and always leaves
// TensorFlow on the backend it found. (Speed and identical descriptors are browser facts - see TEAM_CONTEXT.)
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const tf = vi.hoisted(() => ({
  backend: "webgl",
  registered: [] as string[],
  removed: [] as string[],
}));
const runJob = vi.hoisted(() => vi.fn());

vi.mock("face-api.js", () => ({
  tf: {
    ENV: { getNumber: () => 2 },
    getBackend: () => tf.backend,
    setBackend: (name: string) => { tf.backend = name; return Promise.resolve(true); },
    registerBackend: (name: string) => { tf.registered.push(name); },
    removeBackend: (name: string) => { tf.removed.push(name); },
    getKernelsForBackend: () => [{ kernelName: "FromPixels", backendName: "webgl" }],
    registerKernel: vi.fn(), unregisterKernel: vi.fn(),
    webgl: {},
  },
  loadWeightMap: async () => ({}),
  toNetInput: async () => ({}),
}));

import { precompileShaders, type PrecompileJob } from "./shaderPrecompile";

const job: PrecompileJob = { modelName: "m", inputSize: 8, run: runJob };
const makeInput = () => document.createElement("canvas");

/** A gl object just complete enough: `pollsUntilCompiled` status reads answer "not yet" first. */
function fakeGl(pollsUntilCompiled = 0, withExtension = true) {
  let polls = 0;
  const loseContext = vi.fn();
  const gl = {
    linkProgram: vi.fn(), uniform1f: vi.fn(), drawElements: vi.fn(),
    getProgramParameter: vi.fn(() => ++polls > pollsUntilCompiled),
    getExtension: (name: string) => (name === "WEBGL_lose_context" ? { loseContext } : withExtension ? { COMPLETION_STATUS_KHR: 1 } : null),
  };
  vi.stubGlobal("OffscreenCanvas", class { getContext() { return gl; } });
  return { gl, loseContext, status: gl.getProgramParameter, draw: gl.drawElements };
}

beforeEach(() => {
  tf.backend = "webgl"; tf.registered = []; tf.removed = [];
  runJob.mockReset();
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

describe("precompileShaders", () => {
  it("hands the programs over on the scratch backend, waits for them, and restores the real backend", async () => {
    const { gl, loseContext, status, draw } = fakeGl(3);
    runJob.mockImplementation(() => {
      expect(tf.backend).toBe("webgl-precompile");
      gl.linkProgram({}); gl.drawElements();
    });
    await expect(precompileShaders([job], makeInput)).resolves.toBe(true);
    expect(status.mock.calls.length).toBeGreaterThan(3);   // really polled
    expect(draw).not.toHaveBeenCalled();                    // nothing is drawn
    expect(tf.backend).toBe("webgl");
    expect(tf.removed).toEqual(["webgl-precompile"]);
    expect(loseContext).toHaveBeenCalled();
  });

  it("a failing model run is swallowed and the real backend is back", async () => {
    const { loseContext } = fakeGl();
    runJob.mockImplementation(() => { throw new Error("boom"); });
    await expect(precompileShaders([job], makeInput)).resolves.toBe(false);
    expect(tf.backend).toBe("webgl");
    expect(loseContext).toHaveBeenCalled();
  });

  it("does nothing without WebGL or without parallel compilation", async () => {
    fakeGl(0, false);
    await expect(precompileShaders([job], makeInput)).resolves.toBe(false);
    tf.backend = "cpu";
    await expect(precompileShaders([job], makeInput)).resolves.toBe(false);
    vi.unstubAllGlobals(); // no OffscreenCanvas at all
    tf.backend = "webgl";
    await expect(precompileShaders([job], makeInput)).resolves.toBe(false);
    expect(runJob).not.toHaveBeenCalled();
    expect(tf.registered).toEqual([]);
  });
});
