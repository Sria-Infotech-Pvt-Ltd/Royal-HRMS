// Microphone samples -> what Sarvam's realtime speech-to-text expects: 16 kHz mono signed 16-bit PCM (plan Phase 2D).
// Pure functions - testable in plain Node.

export const TARGET_SAMPLE_RATE = 16_000;
/** Bytes per WebSocket frame: 250 ms of audio, under the server's 16,000-byte frame cap. */
export const FRAME_BYTES = 8_000;

/** Down-samples (by averaging each output sample's window) and converts to PCM16, clamping to [-1, 1]. */
export function toPcm16(input: Float32Array, inputRate: number, targetRate: number = TARGET_SAMPLE_RATE): Int16Array {
  if (input.length === 0 || inputRate <= 0) return new Int16Array(0);
  const ratio = inputRate / targetRate;
  const length = ratio > 1 ? Math.floor(input.length / ratio) : input.length;
  const output = new Int16Array(length);
  for (let i = 0; i < length; i += 1) {
    const start = ratio > 1 ? Math.floor(i * ratio) : i;
    const end = ratio > 1 ? Math.min(input.length, Math.floor((i + 1) * ratio)) : i + 1;
    let sum = 0;
    for (let j = start; j < end; j += 1) sum += input[j];
    const sample = Math.max(-1, Math.min(1, sum / Math.max(1, end - start)));
    output[i] = sample < 0 ? Math.round(sample * 0x8000) : Math.round(sample * 0x7fff);
  }
  return output;
}

/** Accumulates PCM16 samples and hands out whole frames of FRAME_BYTES (little-endian, as Int16Array buffers are). */
export class PcmFramer {
  private pending: number[] = [];

  push(samples: Int16Array): ArrayBuffer[] {
    for (const sample of samples) this.pending.push(sample);
    const frames: ArrayBuffer[] = [];
    const perFrame = FRAME_BYTES / 2;
    while (this.pending.length >= perFrame) frames.push(Int16Array.from(this.pending.splice(0, perFrame)).buffer);
    return frames;
  }

  /** Whatever is left (always a whole number of samples), or null. */
  flush(): ArrayBuffer | null {
    if (this.pending.length === 0) return null;
    const frame = Int16Array.from(this.pending).buffer;
    this.pending = [];
    return frame;
  }
}
