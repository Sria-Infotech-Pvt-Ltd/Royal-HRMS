// @vitest-environment jsdom
// Plan Phase 3: the face picture for the server's own check - geometry, encoding limits, how it is sent, the switch,
// and which consent wording the registration screens show.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { post: (...args: unknown[]) => post(...args) } }));

import { CROP_MARGIN, CROP_SIZE, MAX_CROP_BASE64_CHARS, encodeFaceCrop, faceCropRect } from "./faceCrop";
import { hasSignals, sendCaptureSignals } from "./onnx/sendSignals";
import { isServerCropEnabled } from "./flowConfig";
import {
  CONSENT_VERSION_BASE, CONSENT_VERSION_SERVER_CHECK, employeeConsent, employeeConsentNotice, hrConsent, hrConsentNotice,
  isConsentOutdatedError,
} from "./consentNotice";
import {
  FACE_CONSENT_NOTICE_EMPLOYEE, FACE_CONSENT_NOTICE_EMPLOYEE_V3, FACE_CONSENT_NOTICE_HR, FACE_CONSENT_NOTICE_HR_V3,
} from "./consentText";

beforeEach(() => post.mockReset());
afterEach(() => vi.restoreAllMocks());

describe("faceCropRect", () => {
  it("is a square around the face, grown by the margin", () => {
    expect(faceCropRect({ x: 200, y: 100, width: 100, height: 120 }, { width: 640, height: 480 }))
      .toEqual({ x: 154, y: 64, width: 120 * CROP_MARGIN, height: 120 * CROP_MARGIN });
  });
  it("stays inside the frame near an edge", () => {
    const rect = faceCropRect({ x: 0, y: 0, width: 100, height: 100 }, { width: 640, height: 480 });
    expect(rect).toMatchObject({ x: 0, y: 0 });
  });
  it("never exceeds the frame", () => {
    expect(faceCropRect({ x: 0, y: 0, width: 600, height: 470 }, { width: 640, height: 480 })?.width).toBe(480);
  });
  it("is null without a usable box or frame", () => {
    expect(faceCropRect({ x: 0, y: 0, width: 0, height: 10 }, { width: 640, height: 480 })).toBeNull();
    expect(faceCropRect({ x: 0, y: 0, width: 10, height: 10 }, { width: 0, height: 0 })).toBeNull();
  });
});

describe("encodeFaceCrop", () => {
  function frame(): HTMLCanvasElement {
    return { width: 640, height: 480 } as unknown as HTMLCanvasElement; // only the size is read before drawing
  }
  function fakeCanvas(dataUrl: string) {
    const drawImage = vi.fn();
    const canvas = { width: 0, height: 0, getContext: () => ({ drawImage }), toDataURL: () => dataUrl };
    vi.spyOn(document, "createElement").mockReturnValue(canvas as unknown as HTMLElement);
    return { canvas, drawImage };
  }

  it("draws the face into a 160x160 JPEG and strips the data-URL prefix", () => {
    const { canvas, drawImage } = fakeCanvas("data:image/jpeg;base64,QUJD");
    expect(encodeFaceCrop(frame(), { x: 200, y: 100, width: 100, height: 120 })).toBe("QUJD");
    expect([canvas.width, canvas.height]).toEqual([CROP_SIZE, CROP_SIZE]);
    expect(drawImage).toHaveBeenCalledOnce();
  });
  it("refuses a browser that cannot make a JPEG, or a picture over the server's limit", () => {
    fakeCanvas("data:image/png;base64,QUJD");
    expect(encodeFaceCrop(frame(), { x: 200, y: 100, width: 100, height: 120 })).toBeNull();
    vi.restoreAllMocks();
    fakeCanvas(`data:image/jpeg;base64,${"A".repeat(MAX_CROP_BASE64_CHARS + 1)}`);
    expect(encodeFaceCrop(frame(), { x: 200, y: 100, width: 100, height: 120 })).toBeNull();
  });
});

describe("sending the picture", () => {
  it("is a signal on its own and goes out as face_crop", async () => {
    post.mockResolvedValue({});
    expect(hasSignals({ faceCrop: "QUJD" })).toBe(true);
    expect(await sendCaptureSignals("session-1", { faceCrop: "QUJD" })).toBe(true);
    expect(post.mock.calls[0][1]).toMatchObject({ capture_session_id: "session-1", face_crop: "QUJD" });
  });
  it("without a picture the request is exactly as before (no face_crop key)", async () => {
    post.mockResolvedValue({});
    await sendCaptureSignals("session-2", { passiveLivenessScore: 0.9 });
    expect(post.mock.calls[0][1]).not.toHaveProperty("face_crop");
    expect(hasSignals({})).toBe(false);
  });
});

describe("switch and consent wording", () => {
  it("is off unless exactly 1", () => {
    for (const value of [undefined, "", "0", "true"]) expect(isServerCropEnabled(value)).toBe(false);
    expect(isServerCropEnabled("1")).toBe(true);
  });
  it("shows today's wording with the switch off and the v3 wording with it on", () => {
    expect(employeeConsentNotice(false)).toBe(FACE_CONSENT_NOTICE_EMPLOYEE);
    expect(hrConsentNotice(false)).toBe(FACE_CONSENT_NOTICE_HR);
    expect(employeeConsentNotice(true)).toBe(FACE_CONSENT_NOTICE_EMPLOYEE_V3);
    expect(hrConsentNotice(true)).toBe(FACE_CONSENT_NOTICE_HR_V3);
    // Audit M3: the picture is held encrypted for up to 3 minutes (services_face_signals), so never "never stored".
    for (const notice of [FACE_CONSENT_NOTICE_EMPLOYEE_V3, FACE_CONSENT_NOTICE_HR_V3]) {
      expect(notice).toContain("kept encrypted for at most 3 minutes for the check, then deleted");
      expect(notice).toContain("never saved to the database or to logs");
      expect(notice).not.toMatch(/never stored|deleted straight/);
    }
  });
  it("pairs each wording with the version the browser sends", () => {
    expect(employeeConsent(false)).toEqual({ text: FACE_CONSENT_NOTICE_EMPLOYEE, version: CONSENT_VERSION_BASE });
    expect(employeeConsent(true)).toEqual({ text: FACE_CONSENT_NOTICE_EMPLOYEE_V3, version: CONSENT_VERSION_SERVER_CHECK });
    expect(hrConsent(false).version).toBe("v2");
    expect(hrConsent(true)).toEqual({ text: FACE_CONSENT_NOTICE_HR_V3, version: "v3" });
  });
  it("recognises the server's out-of-date notice refusal and nothing else", () => {
    const refusal = { response: { data: { data: { code: "consent_notice_outdated", consent_text_version: "v3" } } } };
    expect(isConsentOutdatedError(refusal)).toBe(true);
    for (const other of [null, "x", new Error("x"), { response: { data: { data: { code: "other" } } } }, { response: {} }]) {
      expect(isConsentOutdatedError(other)).toBe(false);
    }
  });
});
