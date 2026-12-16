// Live text-to-speech over ws/voice/tts/ (plan Phase 2D): MP3 chunks are appended to a MediaSource as they arrive, so
// playback can start at the first chunk instead of after the whole answer is synthesised. Browsers without
// MediaSource "audio/mpeg" support collect the chunks and play them as one file. Returns null when nothing usable
// arrived (socket refused, error before the first chunk, timeout) so the caller falls back to POST /voice/speak/.
import { voiceSocketUrl } from "./config";

export interface SpeechSource {
  url: string;
  release: () => void;
}

export interface TtsServerMessage {
  type?: string;
  audio?: unknown;
}

const FIRST_CHUNK_TIMEOUT_MS = 6_000;
const MP3 = "audio/mpeg";

export function decodeBase64(data: string): Uint8Array {
  const binary = atob(data);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

/** Audio bytes of one server message, "done", "error", or null for anything else. */
export function readTtsMessage(message: TtsServerMessage): Uint8Array | "done" | "error" | null {
  if (message.type === "audio" && typeof message.audio === "string") {
    try { return decodeBase64(message.audio); } catch { return "error"; }
  }
  if (message.type === "done") return "done";
  if (message.type === "error") return "error";
  return null;
}

function canStreamMp3(): boolean {
  return typeof MediaSource !== "undefined" && MediaSource.isTypeSupported(MP3);
}

/** Appends chunks to a SourceBuffer one at a time (appendBuffer is refused while an update is running). */
class ChunkAppender {
  private queue: Uint8Array[] = [];
  private ended = false;

  constructor(private readonly mediaSource: MediaSource, private readonly buffer: SourceBuffer) {
    buffer.addEventListener("updateend", () => this.pump());
  }

  push(chunk: Uint8Array): void { this.queue.push(chunk); this.pump(); }
  end(): void { this.ended = true; this.pump(); }

  private pump(): void {
    if (this.buffer.updating || this.mediaSource.readyState !== "open") return;
    const next = this.queue.shift();
    if (next) {
      this.buffer.appendBuffer(next.slice().buffer);
      return;
    }
    if (this.ended) this.mediaSource.endOfStream();
  }
}

export function openStreamingSpeech(text: string, language: "en" | "hi"): Promise<SpeechSource | null> {
  const url = voiceSocketUrl("tts");
  if (!url || typeof WebSocket === "undefined" || typeof URL.createObjectURL !== "function") return Promise.resolve(null);
  return new Promise((resolve) => {
    const socket = new WebSocket(url);
    const chunks: Uint8Array[] = [];
    const progressive = canStreamMp3();
    const mediaSource = progressive ? new MediaSource() : null;
    let appender: ChunkAppender | null = null;
    let sourceUrl: string | null = mediaSource ? URL.createObjectURL(mediaSource) : null;
    let resolved = false;
    const release = () => { if (sourceUrl) URL.revokeObjectURL(sourceUrl); sourceUrl = null; };
    const settle = (value: SpeechSource | null) => {
      if (resolved) return;
      resolved = true;
      clearTimeout(timer);
      if (!value) release();
      resolve(value);
    };
    const timer = setTimeout(() => { socket.close(); settle(null); }, FIRST_CHUNK_TIMEOUT_MS);
    mediaSource?.addEventListener("sourceopen", () => {
      appender = new ChunkAppender(mediaSource, mediaSource.addSourceBuffer(MP3));
      chunks.splice(0).forEach((chunk) => appender?.push(chunk));
    });
    socket.onopen = () => socket.send(JSON.stringify({ type: "speak", text, language }));
    socket.onmessage = (event) => {
      let message: TtsServerMessage;
      try { message = JSON.parse(String(event.data)) as TtsServerMessage; } catch { return; }
      const outcome = readTtsMessage(message);
      if (outcome instanceof Uint8Array) {
        if (appender) appender.push(outcome); else chunks.push(outcome);
        if (progressive && sourceUrl) settle({ url: sourceUrl, release });
      } else if (outcome === "done") {
        socket.close();
        if (appender) appender.end();
        if (!progressive && chunks.length) {
          const blobUrl = URL.createObjectURL(new Blob(chunks.map((c) => c.slice().buffer), { type: MP3 }));
          settle({ url: blobUrl, release: () => URL.revokeObjectURL(blobUrl) });
        } else if (!resolved) settle(null);
      } else if (outcome === "error") {
        socket.close();
        if (appender && resolved) appender.end(); else settle(null);
      }
    };
    socket.onerror = () => settle(null);
    socket.onclose = () => { if (appender && resolved) appender.end(); else settle(null); };
  });
}
