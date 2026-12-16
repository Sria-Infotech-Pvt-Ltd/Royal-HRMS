// @vitest-environment jsdom
// Plan Phase 2D: PCM conversion, message parsing, the switch, the fall-back order, and both sockets against a fake.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const fetchSpeechAudio = vi.fn();
vi.mock("@/lib/voiceTts", () => ({ fetchSpeechAudio: (...args: unknown[]) => fetchSpeechAudio(...args) }));
vi.mock("@/lib/config", () => ({ API_URL: "http://localhost:8000" }));
// The in-app switch (GET /voice/switches/): off unless a test says otherwise.
const clientGet = vi.fn();
vi.mock("@/lib/clientApi", () => ({ default: { get: (...args: unknown[]) => clientGet(...args) } }));

import { FRAME_BYTES, PcmFramer, toPcm16 } from "./pcm";
import { isVoiceStreamingEnabled, voiceSocketUrl } from "./config";
import { readSttMessage } from "./sttStream";
import { decodeBase64, openStreamingSpeech, readTtsMessage } from "./ttsStream";
import { openSpeechSource } from "./speechSource";
import { parseVoiceSwitches, voiceSwitchStore } from "./runtimeSwitch";

class FakeSocket {
  static last: FakeSocket | null = null;
  static OPEN = 1;
  static CONNECTING = 0;
  readyState = 0;
  sent: unknown[] = [];
  binaryType = "";
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: (() => void) | null = null;
  constructor(public url: string) { FakeSocket.last = this; }
  send(data: unknown) { this.sent.push(data); }
  close() { this.readyState = 3; }
  open() { this.readyState = 1; this.onopen?.(); }
  receive(message: object) { this.onmessage?.({ data: JSON.stringify(message) }); }
}

beforeEach(() => {
  vi.stubGlobal("WebSocket", FakeSocket);
  fetchSpeechAudio.mockReset();
  clientGet.mockReset();
  clientGet.mockResolvedValue({ data: { data: { streaming: false } } });
  voiceSwitchStore.reset();
  URL.createObjectURL = vi.fn(() => "blob:fake");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

describe("toPcm16 / PcmFramer", () => {
  it("down-samples 48 kHz to 16 kHz and converts to 16-bit", () => {
    const pcm = toPcm16(new Float32Array([1, 1, 1, -1, -1, -1, 0, 0, 0]), 48_000);
    expect(Array.from(pcm)).toEqual([32767, -32768, 0]);
  });
  it("clamps out-of-range samples and handles empty input", () => {
    expect(Array.from(toPcm16(new Float32Array([5, -5]), 16_000))).toEqual([32767, -32768]);
    expect(toPcm16(new Float32Array(0), 48_000).length).toBe(0);
  });
  it("hands out whole frames of FRAME_BYTES and flushes the rest", () => {
    const framer = new PcmFramer();
    const frames = framer.push(new Int16Array(FRAME_BYTES / 2 + 10));
    expect(frames.map((f) => f.byteLength)).toEqual([FRAME_BYTES]);
    expect(framer.flush()?.byteLength).toBe(20);
    expect(framer.flush()).toBeNull();
  });
});

describe("config", () => {
  it("is off unless exactly 1", () => {
    for (const value of [undefined, "", "0", "true"]) expect(isVoiceStreamingEnabled(value)).toBe(false);
    expect(isVoiceStreamingEnabled("1")).toBe(true);
  });
  it("follows the in-app switch when the build leaves it unset, and the build value wins when set", () => {
    expect(isVoiceStreamingEnabled(undefined, true)).toBe(true);
    expect(isVoiceStreamingEnabled("", true)).toBe(true);
    expect(isVoiceStreamingEnabled("0", true)).toBe(false);
    expect(isVoiceStreamingEnabled("1", false)).toBe(true);
  });
  it("reads only a literal true from the server as on", () => {
    expect(parseVoiceSwitches({ streaming: true })).toEqual({ streaming: true });
    for (const raw of [{ streaming: "true" }, { streaming: 1 }, null, "x", undefined]) expect(parseVoiceSwitches(raw)).toEqual({ streaming: false });
  });
  it("derives the socket URL from the API URL", () => {
    expect(voiceSocketUrl("stt", "lang=hi", "https://api.example/")).toBe("wss://api.example/ws/voice/stt/?lang=hi");
    expect(voiceSocketUrl("tts", "", "http://localhost:8000")).toBe("ws://localhost:8000/ws/voice/tts/");
    expect(voiceSocketUrl("tts", "", "")).toBeNull();
  });
});

describe("message parsing", () => {
  it("reads the final transcript with its language", () => {
    expect(readSttMessage({ type: "final", text: " mera leave ", language: "hi-IN", language_confidence: 0.9 }).final)
      .toEqual({ transcript: "mera leave", languageProbability: 0.9, detectedLanguage: "hi" });
    expect(readSttMessage({ type: "partial", text: "mera" })).toEqual({});
    expect(readSttMessage({ type: "final", text: "  " })).toEqual({});
    expect(readSttMessage({ type: "error" }).failed).toBe(true);
    expect(readSttMessage({ type: "end" }).failed).toBe(true);
  });
  it("reads audio chunks, done and errors", () => {
    expect(Array.from(decodeBase64("QUJD"))).toEqual([65, 66, 67]);
    expect(readTtsMessage({ type: "audio", audio: "QUJD" })).toBeInstanceOf(Uint8Array);
    expect(readTtsMessage({ type: "done" })).toBe("done");
    expect(readTtsMessage({ type: "error" })).toBe("error");
    expect(readTtsMessage({ type: "audio", audio: "%%%" })).toBe("error");
    expect(readTtsMessage({ type: "other" })).toBeNull();
  });
});

describe("openStreamingSpeech (no MediaSource: collects the chunks)", () => {
  it("plays the collected chunks once done", async () => {
    const pending = openStreamingSpeech("Hello", "en");
    const socket = FakeSocket.last as FakeSocket;
    expect(socket.url).toBe("ws://localhost:8000/ws/voice/tts/");
    socket.open();
    expect(JSON.parse(socket.sent[0] as string)).toEqual({ type: "speak", text: "Hello", language: "en" });
    socket.receive({ type: "audio", audio: "QUJD" });
    socket.receive({ type: "done" });
    const source = await pending;
    expect(source?.url).toBe("blob:fake");
  });
  it("gives null on an error before any audio (caller falls back)", async () => {
    const pending = openStreamingSpeech("Hello", "en");
    (FakeSocket.last as FakeSocket).open();
    (FakeSocket.last as FakeSocket).receive({ type: "error", code: "unavailable" });
    expect(await pending).toBeNull();
  });
  it("gives null when the socket is refused", async () => {
    const pending = openStreamingSpeech("Hello", "en");
    (FakeSocket.last as FakeSocket).onclose?.();
    expect(await pending).toBeNull();
  });
});

/** The socket the code under test opened (a reset to null above narrows FakeSocket.last, so read it through this). */
function lastSocket(): FakeSocket {
  if (!FakeSocket.last) throw new Error("no socket was opened");
  return FakeSocket.last;
}

describe("openSpeechSource", () => {
  it("with streaming off uses only POST /voice/speak/ (as before)", async () => {
    vi.stubEnv("NEXT_PUBLIC_VOICE_STREAMING", "");
    fetchSpeechAudio.mockResolvedValue(new Blob(["x"]));
    FakeSocket.last = null;
    const source = await openSpeechSource("Hi", "en");
    expect(FakeSocket.last).toBeNull();
    expect(fetchSpeechAudio).toHaveBeenCalledWith("Hi", "en");
    expect(source?.url).toBe("blob:fake");
    source?.release();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:fake");
  });
  it("with streaming on falls back to POST /voice/speak/ when the stream fails", async () => {
    vi.stubEnv("NEXT_PUBLIC_VOICE_STREAMING", "1");
    fetchSpeechAudio.mockResolvedValue(new Blob(["x"]));
    FakeSocket.last = null;
    const pending = openSpeechSource("Hi", "hi");
    await vi.waitFor(() => expect(FakeSocket.last).not.toBeNull());
    lastSocket().onerror?.();
    expect((await pending)?.url).toBe("blob:fake");
    expect(fetchSpeechAudio).toHaveBeenCalledWith("Hi", "hi");
  });
  it("streams when an admin switched live speech on in the app (no build value)", async () => {
    vi.stubEnv("NEXT_PUBLIC_VOICE_STREAMING", "");
    clientGet.mockResolvedValue({ data: { data: { streaming: true } } });
    fetchSpeechAudio.mockResolvedValue(new Blob(["x"]));
    FakeSocket.last = null;
    await voiceSwitchStore.load(); // what VoiceCommandButton does when it mounts
    const pending = openSpeechSource("Hi", "en");
    await vi.waitFor(() => expect(FakeSocket.last).not.toBeNull());
    lastSocket().onerror?.();
    expect((await pending)?.url).toBe("blob:fake");
  });
  it("never waits for a switch that is not known yet: the old path at once, live speech from the next reply", async () => {
    vi.stubEnv("NEXT_PUBLIC_VOICE_STREAMING", "");
    clientGet.mockReturnValue(new Promise(() => {})); // the switch request has not answered
    fetchSpeechAudio.mockResolvedValue(new Blob(["x"]));
    FakeSocket.last = null;
    expect((await openSpeechSource("Hi", "en"))?.url).toBe("blob:fake");
    expect(FakeSocket.last).toBeNull();
    expect(clientGet).toHaveBeenCalledTimes(1);
  });
  it("stays on the old path when the switch request fails", async () => {
    vi.stubEnv("NEXT_PUBLIC_VOICE_STREAMING", "");
    clientGet.mockRejectedValue(new Error("offline"));
    fetchSpeechAudio.mockResolvedValue(new Blob(["x"]));
    FakeSocket.last = null;
    expect((await openSpeechSource("Hi", "en"))?.url).toBe("blob:fake");
    expect(FakeSocket.last).toBeNull();
  });
  it("is null when both paths fail", async () => {
    vi.stubEnv("NEXT_PUBLIC_VOICE_STREAMING", "");
    fetchSpeechAudio.mockResolvedValue(null);
    expect(await openSpeechSource("Hi", "en")).toBeNull();
  });
});
