import { afterEach, describe, expect, it, vi } from "vitest";
import { createRef } from "react";
import { renderToStaticMarkup } from "react-dom/server";

// Plan Phase 1D: the layer is marked for zooming only when auto-zoom is on (and flow V2 is on); the video element is
// the same either way (see FaceCaptureStageLateSwitch.test.tsx). Each case stubs the build switches and imports a
// fresh copy.
async function render(v2: boolean, zoom: boolean): Promise<string> {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_FACE_FLOW_V2", v2 ? "1" : "0");
  vi.stubEnv("NEXT_PUBLIC_FACE_AUTO_ZOOM", zoom ? "1" : "");
  const { default: Stage } = await import("./FaceCaptureStage");
  return renderToStaticMarkup(
    <Stage videoRef={createRef<HTMLVideoElement>()} canvasRef={createRef<HTMLCanvasElement>()} phase="detecting" />,
  );
}

afterEach(() => { vi.unstubAllEnvs(); vi.resetModules(); });

describe("FaceCaptureStage auto-zoom layer", () => {
  it("is not marked with the switch off - a plain, unmoved layer around the same video", async () => {
    const html = await render(true, false);
    expect(html).not.toContain("data-face-zoom");
    expect(html).toContain("transform:none");
    expect(html.match(/<video/g)?.length).toBe(1);
    expect(html.indexOf("<video")).toBeLessThan(html.indexOf("<ellipse"));
  });

  it("wraps the mirrored video and its detection canvas together when on", async () => {
    const html = await render(true, true);
    expect(html).toContain("data-face-zoom=\"1\"");
    const layer = html.slice(html.indexOf("data-face-zoom"), html.indexOf("<svg"));
    expect(layer).toContain("<video");
    expect(layer).toContain("<canvas");
    expect((layer.match(/scaleX\(-1\)/g) ?? []).length).toBe(2);
    expect(html.match(/<video/g)?.length).toBe(1);
    expect(html.match(/<canvas/g)?.length).toBe(1);
    expect(html).toContain("<ellipse"); // the oval stays outside the zoomed layer
  });

  it("is never used without flow V2 (no oval to centre in)", async () => {
    const html = await render(false, true);
    expect(html).not.toContain("data-face-zoom");
  });
});
