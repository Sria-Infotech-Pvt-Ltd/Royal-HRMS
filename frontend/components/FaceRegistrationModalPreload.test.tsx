// @vitest-environment jsdom
// Slow camera screen fix (Dec 2026): the registration window starts the face model download + warm-up the moment it
// opens - while the consent text is on screen - so pressing Start no longer waits for the models (measured: first
// instruction 0.6 s after Start instead of 24-29 s).
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const schedule = vi.fn((_priority: string) => cancel);
const cancel = vi.fn();
vi.mock("@/lib/faceApi/preload", () => ({ scheduleFaceModelPreload: (priority: string) => schedule(priority) }));
vi.mock("@/lib/faceApi/runtimeSwitches", () => ({ useFaceRuntimeSwitches: () => ({ serverCrop: false }) }));
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }));
vi.mock("@/hooks/useModelLoadMessage", () => ({ useModelLoadMessage: () => null }));
vi.mock("@/hooks/useFaceRegistrationCapture", () => ({
  useFaceRegistrationCapture: () => ({
    phase: "idle", errorMessage: null, submittedRequest: null, modelProgress: null, liveHint: null, lowLight: false,
    livenessProgress: { blink: false, turn: false }, videoRef: { current: null }, canvasRef: { current: null },
    start: vi.fn(), retry: vi.fn(), stop: vi.fn(),
  }),
}));

import FaceRegistrationModal from "./FaceRegistrationModal";

afterEach(() => { cleanup(); schedule.mockClear(); cancel.mockClear(); });

describe("FaceRegistrationModal model preload", () => {
  it("schedules the 'soon' preload when it opens and cancels only the pending timer when it closes", () => {
    const { unmount } = render(<FaceRegistrationModal onClose={() => undefined} />);
    expect(schedule).toHaveBeenCalledTimes(1);
    expect(schedule).toHaveBeenCalledWith("soon");
    expect(cancel).not.toHaveBeenCalled();
    unmount();
    expect(cancel).toHaveBeenCalledTimes(1);
  });
});
