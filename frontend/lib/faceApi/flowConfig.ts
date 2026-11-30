// Kill switch for the face-flow reliability changes: the dotted-guide framing
// hints, the readiness gate before liveness, the white screen fill light, the
// camera brightness boost and the faster frame spacing.
//
// Defaults to ON. Set NEXT_PUBLIC_FACE_FLOW_V2=0 at build time to fall back to
// the previous behaviour without a code change. Deliberately does NOT cover
// anything security-relevant: the liveness requirement (blink AND head turn at
// registration, head turn at punch), the per-frame quality gate, the
// multi-frame consistency check and the backend match threshold behave
// identically with the switch on or off. Model loading, the wake lock and
// telemetry are performance/diagnostic plumbing and are not switched either.
export const FACE_FLOW_V2: boolean = process.env.NEXT_PUBLIC_FACE_FLOW_V2 !== "0";

// Model-loading reliability layer (lib/faceApi/loadModels.ts): observable load state, recognition download
// overlapping the detector warm-up, a 30 s no-progress timeout with one automatic retry per file, a recognition
// self-test, and loading text that says "Downloading" only while bytes are really moving.
//
// Defaults to ON in Aira (Royal shipped it OFF). Set NEXT_PUBLIC_FACE_LOADER_V2=0 at build time to fall back to the
// previous loader without a code change. It never touches thresholds, liveness, the quality gate or anything the
// backend matches on. The final 128-value descriptor check is NOT behind this switch: it can only stop a malformed
// vector, never a valid one.
//
// A function (not a module constant) so tests can flip it at runtime; Next still inlines the literal
// `process.env.NEXT_PUBLIC_...` reference at build time.
export function isFaceLoaderV2(): boolean {
  return process.env.NEXT_PUBLIC_FACE_LOADER_V2 !== "0";
}
