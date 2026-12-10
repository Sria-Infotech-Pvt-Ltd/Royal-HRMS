// Live speech-to-text for one utterance over ws/voice/stt/ (plan Phase 2D). Used by captureAndTranscribeViaSarvam when
// streaming is on: the microphone is streamed as 16 kHz PCM16 while the person speaks, and the utterance ends as soon
// as Sarvam reports the final transcript (its own voice-activity detection) instead of after a fixed recording time.
// Returns null on ANY failure (socket refused, no mic, no final text) so the caller falls back to the upload path.
import { PcmFramer, toPcm16 } from "./pcm";
import { voiceSocketUrl } from "./config";

export interface StreamedTranscript {
  transcript: string;
  languageProbability: number | null;
  detectedLanguage: "en" | "hi" | null;
}

export interface SttServerMessage {
  type?: string;
  text?: unknown;
  language?: unknown;
  language_confidence?: unknown;
}

/** Interprets one server message: the final transcript, a terminal failure, or nothing to act on. */
export function readSttMessage(message: SttServerMessage): { final?: StreamedTranscript; failed?: boolean } {
  if (message.type === "final" && typeof message.text === "string" && message.text.trim()) {
    const language = typeof message.language === "string" ? message.language : "";
    const confidence = typeof message.language_confidence === "number" ? message.language_confidence : null;
    return {
      final: {
        transcript: message.text.trim(),
        languageProbability: confidence,
        detectedLanguage: language.startsWith("hi") ? "hi" : language.startsWith("en") ? "en" : null,
      },
    };
  }
  if (message.type === "error" || message.type === "end") return { failed: true };
  return {};
}

const MAX_UTTERANCE_MS = 8_000;
const FINAL_GRACE_MS = 4_000;
const BUFFER_SIZE = 4096;

interface Capture { stop: () => void }

async function startCapture(onFrame: (frame: ArrayBuffer) => void): Promise<Capture | null> {
  if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia || typeof window === "undefined") return null;
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  } catch {
    return null;
  }
  const AudioContextCtor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  const context = new AudioContextCtor();
  const source = context.createMediaStreamSource(stream);
  // ScriptProcessorNode: deprecated but available in every browser, and needs no separately served worklet file.
  const processor = context.createScriptProcessor(BUFFER_SIZE, 1, 1);
  const framer = new PcmFramer();
  processor.onaudioprocess = (event) => {
    for (const frame of framer.push(toPcm16(event.inputBuffer.getChannelData(0), context.sampleRate))) onFrame(frame);
  };
  source.connect(processor);
  processor.connect(context.destination); // required for onaudioprocess to fire; the output buffer stays silent
  return {
    stop: () => {
      const rest = framer.flush();
      if (rest) onFrame(rest);
      processor.disconnect();
      source.disconnect();
      void context.close().catch(() => undefined);
      stream.getTracks().forEach((track) => track.stop());
    },
  };
}

export function streamUtterance(language: "en" | "hi" | "auto" = "auto"): Promise<StreamedTranscript | null> {
  const url = voiceSocketUrl("stt", `lang=${language}`);
  if (!url || typeof WebSocket === "undefined") return Promise.resolve(null);
  return new Promise((resolve) => {
    let capture: Capture | null = null;
    let settled = false;
    const timers: ReturnType<typeof setTimeout>[] = [];
    const socket = new WebSocket(url);
    socket.binaryType = "arraybuffer";
    const finish = (result: StreamedTranscript | null) => {
      if (settled) return;
      settled = true;
      timers.forEach(clearTimeout);
      capture?.stop();
      capture = null;
      if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) socket.close();
      resolve(result);
    };
    const endAudio = () => {
      capture?.stop();
      capture = null;
      if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "end" }));
      timers.push(setTimeout(() => finish(null), FINAL_GRACE_MS));
    };
    socket.onopen = () => {
      void startCapture((frame) => { if (socket.readyState === WebSocket.OPEN) socket.send(frame); }).then((started) => {
        if (!started) return finish(null);
        if (settled) return started.stop();
        capture = started;
        timers.push(setTimeout(endAudio, MAX_UTTERANCE_MS));
      });
    };
    socket.onmessage = (event) => {
      let message: SttServerMessage;
      try { message = JSON.parse(String(event.data)) as SttServerMessage; } catch { return; }
      const outcome = readSttMessage(message);
      if (outcome.final) finish(outcome.final);
      else if (outcome.failed) finish(null);
    };
    socket.onerror = () => finish(null);
    socket.onclose = () => finish(null);
  });
}
