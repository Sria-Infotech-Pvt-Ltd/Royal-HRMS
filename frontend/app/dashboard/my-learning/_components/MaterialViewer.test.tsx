// @vitest-environment jsdom
// HLS playback of uploaded training videos: start at the lowest quality, quality menu, reload on expired
// links / session (same position), MP4 fallback, native HLS, and no player rebuild on progress updates.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { Material } from "@/lib/training";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

type Handler = (event: string, data: unknown) => void;

const fake = vi.hoisted(() => {
  const instances: FakeHlsT[] = [];
  interface FakeHlsT {
    config: Record<string, unknown>; source: string; media: HTMLVideoElement | null; destroyed: boolean;
    nextLevel: number; levels: { width: number; height: number }[];
    emit(event: string, data: unknown): void; recoverMediaError: () => void;
  }
  class FakeHls implements FakeHlsT {
    static supported = true;
    static isSupported() { return FakeHls.supported; }
    static Events = { MANIFEST_PARSED: "manifestParsed", LEVEL_SWITCHED: "levelSwitched",
                      FRAG_BUFFERED: "fragBuffered", ERROR: "error" };
    static ErrorTypes = { MEDIA_ERROR: "mediaError", NETWORK_ERROR: "networkError", OTHER_ERROR: "otherError" };
    config: Record<string, unknown>;
    source = "";
    media: HTMLVideoElement | null = null;
    destroyed = false;
    nextLevel = -1;
    levels: { width: number; height: number }[] = [];
    handlers: Record<string, Handler[]> = {};
    recoverMediaError = () => {};
    constructor(config: Record<string, unknown>) { this.config = config; instances.push(this); }
    on(event: string, fn: Handler) { (this.handlers[event] ||= []).push(fn); }
    emit(event: string, data: unknown) { (this.handlers[event] ?? []).forEach(fn => fn(event, data)); }
    loadSource(url: string) { this.source = url; }
    attachMedia(video: HTMLVideoElement) { this.media = video; }
    destroy() { this.destroyed = true; }
  }
  return { FakeHls, instances };
});
vi.mock("hls.js", () => ({ default: fake.FakeHls }));

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/clientApi", () => ({ default: api }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: () => {} }) }));

import MaterialViewer from "./MaterialViewer";

const LEVELS = [{ width: 640, height: 360 }, { width: 854, height: 480 }, { width: 1280, height: 720 }];
const video: Material = {
  id: "m1", title: "Skill Up", description: "", material_type: "video", order: 1, is_required: true,
  file_format: "mp4", file_size: 1, original_name: "s.mp4", provider: "", embed_id: "", external_url: "",
  duration_seconds: 216, min_view_seconds: 0, allow_manual_completion: false, is_tracked: true, is_archived: false,
  video_storage: "minio", hls_status: "ready", hls_qualities: ["360p", "480p", "720p"],
  progress: { opened_at: "2026-12-01T00:00:00Z", watched_seconds: 0, last_position_seconds: 0, duration_seconds: 216,
              completed_at: null, completion_method: "" },
};

let root: Root;
let host: HTMLDivElement;
const flush = async () => { for (let i = 0; i < 5; i++) await act(async () => { await Promise.resolve(); }); };

function source(hls: { qualities: string[] } | null) {
  api.get.mockResolvedValue({ data: { data: { url: "https://storage.test/v.mp4?sig=1", hls } } });
}

async function mount(onProgress = () => {}) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<MaterialViewer assignmentId="a1" material={video} disabled={false} onProgress={onProgress} />); });
  await flush();
}

const el = () => host.querySelector("video") as HTMLVideoElement;
function setTime(v: HTMLVideoElement, t: number, paused = false) {
  Object.defineProperty(v, "currentTime", { value: t, writable: true, configurable: true });
  Object.defineProperty(v, "paused", { value: paused, configurable: true });
}

beforeEach(() => {
  fake.instances.length = 0;
  fake.FakeHls.supported = true;
  api.get.mockReset();
  api.post.mockReset();
  api.post.mockResolvedValue({ data: { data: { material: video } } });
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
});
afterEach(() => { act(() => root.unmount()); host.remove(); vi.restoreAllMocks(); });

describe("HLS training video player", () => {
  it("plays the stream starting at the lowest quality and offers Auto / 360p / 480p / 720p", async () => {
    source({ qualities: ["360p", "480p", "720p"] });
    await mount();
    expect(fake.instances).toHaveLength(1);
    const hls = fake.instances[0];
    expect(hls.config.startLevel).toBe(0);
    expect(hls.source).toBe("/api/training/materials/m1/hls/master.m3u8");
    expect(hls.media).toBe(el());
    await act(async () => { hls.levels = LEVELS; hls.emit("manifestParsed", { levels: LEVELS }); });
    const select = host.querySelector("select") as HTMLSelectElement;
    expect(Array.from(select.options).map(o => o.textContent)).toEqual(["Auto", "360p", "480p", "720p"]);
    await act(async () => { hls.emit("levelSwitched", { level: 1 }); });
    expect(select.options[0].textContent).toBe("Auto (480p)");
    await act(async () => { select.value = "2"; select.dispatchEvent(new Event("change", { bubbles: true })); });
    expect(hls.nextLevel).toBe(2);
    await act(async () => { select.value = "-1"; select.dispatchEvent(new Event("change", { bubbles: true })); });
    expect(hls.nextLevel).toBe(-1);
  });

  it("reloads the stream at the same position when links or the session expire, without reporting position 0", async () => {
    source({ qualities: ["360p", "480p"] });
    await mount();
    const v = el();
    setTime(v, 95);
    await act(async () => { v.dispatchEvent(new Event("pause")); });
    const beats = api.post.mock.calls.filter(c => String(c[0]).endsWith("/progress/"));
    expect(beats.at(-1)?.[1]).toMatchObject({ position: 95 });
    const getsBefore = api.get.mock.calls.length;
    await act(async () => { fake.instances[0].emit("error", { fatal: false, type: "networkError", response: { code: 403 } }); });
    await flush();
    expect(api.get.mock.calls.length).toBe(getsBefore + 1);           // sign-in renewed first
    expect(fake.instances).toHaveLength(2);
    expect(fake.instances[0].destroyed).toBe(true);
    expect(fake.instances[1].config.startPosition).toBe(95);           // same position
    const before = api.post.mock.calls.length;
    setTime(v, 0);
    await act(async () => { v.dispatchEvent(new Event("timeupdate")); });
    expect(api.post.mock.calls.length).toBe(before);                   // nothing reported while reloading
  });

  it("falls back to the MP4 at the same position when the stream can't be recovered", async () => {
    source({ qualities: ["360p"] });
    await mount();
    setTime(el(), 40);
    await act(async () => { el().dispatchEvent(new Event("pause")); });
    for (let i = 0; i < 4; i++) {
      const last = fake.instances.at(-1)!;
      await act(async () => { last.emit("error", { fatal: true, type: "networkError", response: { code: 403 } }); });
      await flush();
      await act(async () => { el()?.dispatchEvent(new Event("canplay")); });
    }
    expect(fake.instances.length).toBeLessThanOrEqual(4);              // bounded reloads
    const v = el();
    expect(v.getAttribute("src")).toBe("https://storage.test/v.mp4?sig=1");
    expect(host.querySelector('[data-testid="hls-video"]')).toBeNull();
  });

  it("a removed or switched-off stream (404) goes straight to the MP4", async () => {
    source({ qualities: ["360p"] });
    await mount();
    await act(async () => { fake.instances[0].emit("error", { fatal: true, type: "networkError", response: { code: 404 } }); });
    await flush();
    expect(fake.instances).toHaveLength(1);
    expect(el().getAttribute("src")).toBe("https://storage.test/v.mp4?sig=1");
  });

  it("uses native HLS where hls.js isn't supported (Safari / iOS)", async () => {
    fake.FakeHls.supported = false;
    vi.spyOn(HTMLMediaElement.prototype, "canPlayType").mockImplementation(t =>
      t === "application/vnd.apple.mpegurl" ? "maybe" : "");
    source({ qualities: ["360p"] });
    await mount();
    expect(fake.instances).toHaveLength(0);
    expect(el().src).toContain("/api/training/materials/m1/hls/master.m3u8");
    await act(async () => { el().dispatchEvent(new Event("error")); });
    await flush();
    expect(el().src).toContain("master.m3u8?r=1");                    // reloaded with fresh links
  });

  it("plays the MP4 when no stream is ready", async () => {
    source(null);
    await mount();
    expect(fake.instances).toHaveLength(0);
    expect(el().getAttribute("src")).toBe("https://storage.test/v.mp4?sig=1");
  });

  it("progress updates never rebuild the player", async () => {
    source({ qualities: ["360p", "480p"] });
    const onProgress = vi.fn();
    await mount(onProgress);
    api.post.mockResolvedValue({ data: { data: { material: { ...video, progress: { ...video.progress!,
      watched_seconds: 200, completed_at: "2026-12-01T00:05:00Z" } } } } });
    const v = el();
    for (const t of [10, 25, 60]) {
      setTime(v, t);
      await act(async () => { v.dispatchEvent(new Event("pause")); });
      await flush();
    }
    expect(onProgress).toHaveBeenCalled();
    expect(fake.instances).toHaveLength(1);
    expect(fake.instances[0].destroyed).toBe(false);
  });
});
