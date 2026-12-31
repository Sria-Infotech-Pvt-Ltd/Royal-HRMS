"use client";

import type { RefObject } from "react";
import { GUIDE } from "@/lib/faceApi/guide";
import { FACE_FLOW_V2 } from "@/lib/faceApi/flowConfig";
import { flowParams } from "@/lib/faceApi/flowParams";
import { tr } from "@/lib/i18n/tr";
import { turnInstruction } from "@/lib/faceApi/turnChallenge";
import type { TurnDirection } from "@/lib/faceApi/liveness";
import { isAutoZoomEnabled } from "@/lib/faceApi/distanceConfig";
import { useFaceRuntimeSwitches } from "@/lib/faceApi/runtimeSwitches";

// Dotted oval + reminder line + "inside the dotted lines" prompt: flow V2 only.
const GUIDE_OVAL = flowParams(FACE_FLOW_V2).guideOval;

interface FaceCaptureStageProps {
  videoRef:  RefObject<HTMLVideoElement | null>;
  canvasRef: RefObject<HTMLCanvasElement | null>;
  // Deliberately a plain string, not a specific hook's phase union - this
  // component is shared by every face-capture flow (registration enrollment,
  // punch verification, ...), each with its own extra phases layered on
  // top of the common "detecting"/"liveness_checking" pair used below.
  phase: string;
  /** Live framing/lighting guidance ("Move closer", ...). Overrides the default line while framing. */
  hint?: string | null;
  /** Which liveness signals were already seen - turns "blink AND turn" into "now turn your head". */
  progress?: { blink: boolean; turn: boolean } | null;
  /** "turn_only": liveness is just a slight head turn, so the prompt never mentions blinking. */
  livenessMode?: "blink_and_turn" | "turn_only";
  /** Directed head-turn challenge (punch only): which way to turn. Omitted/null = either way. */
  turnDirection?: TurnDirection | null;
}

const INSTRUCTION: Partial<Record<string, string>> = {
  detecting:         GUIDE_OVAL ? "Put your face exactly inside the dotted lines" : "Center your face in the frame",
  liveness_checking: "Please blink naturally AND turn your head slightly",
  // Liveness already passed at this point - the instruction shifts from
  // "prove you're live" to "stay put while we get a clean capture".
  capturing_multi:   "Hold still — capturing a clear frame",
};

function instructionFor(
  phase: string, hint?: string | null, progress?: { blink: boolean; turn: boolean } | null, turnOnly?: boolean,
  turnDirection?: TurnDirection | null,
): string | undefined {
  // Hints during liveness: "look straight" after the turn passed, or "other way" during a directed turn.
  if (phase === "liveness_checking" && hint) return tr(hint);
  if (phase === "liveness_checking" && turnOnly && turnDirection) return tr(turnInstruction(turnDirection));
  if (phase === "liveness_checking" && turnOnly) return tr("Slowly turn your head to one side, then back");
  if (phase === "liveness_checking" && progress) {
    if (progress.blink && !progress.turn) return tr("Blink ✓ — now turn your head slightly");
    if (progress.turn && !progress.blink) return tr("Head turn ✓ — now blink naturally");
  }
  if (phase === "capturing_multi" && hint) return tr(hint);
  if (phase === "detecting" && hint) return hint;
  // The constant keeps the English; it is translated here, where it is shown.
  const text = INSTRUCTION[phase];
  return text ? tr(text) : undefined;
}

interface PreviewLayersProps {
  videoRef: RefObject<HTMLVideoElement | null>;
  canvasRef: RefObject<HTMLCanvasElement | null>;
}

/** The mirrored video and its detection-box canvas, always inside the layer auto-zoom moves (plan Phase 1D). */
function PreviewLayers({ videoRef, canvasRef }: PreviewLayersProps) {
  return (
    <>
      <video ref={videoRef} muted playsInline className="w-full h-full object-cover" style={{ transform: "scaleX(-1)" }} />
      <canvas
        ref={canvasRef}
        className="absolute inset-0 w-full h-full pointer-events-none"
        style={{ transform: "scaleX(-1)" }}
      />
    </>
  );
}

// The <video>/<canvas> pair here is mounted for the whole lifetime of the
// modal that uses it (see FaceRegistrationModal / FaceVerificationModal) so
// their refs exist before the very first getUserMedia call resolves - this
// component just controls what's shown over them once the stream is live.
export default function FaceCaptureStage({ videoRef, canvasRef, phase, hint, progress, livenessMode, turnDirection }: FaceCaptureStageProps) {
  const instruction = instructionFor(phase, hint, progress, livenessMode === "turn_only", turnDirection);
  // Plan Phase 1D: the video and its detection box sit in one layer the preview loop zooms (useLivenessPreview reads
  // the layer as the video's parent and zooms it only while it is marked data-face-zoom). Needs the oval it centres
  // the face in. Follows the in-app switch, re-rendering when it is loaded or changes - only the marker changes, never
  // the video element, so the live camera stream stays on screen.
  useFaceRuntimeSwitches();
  const autoZoom = GUIDE_OVAL && isAutoZoomEnabled();
  return (
    <div className="mx-auto" style={{ width: 320 }}>
      {GUIDE_OVAL && (
        // Standing reminder above the preview; the live prompts below it change with the person's movements.
        <p
          className="text-center text-xs font-medium rounded-lg px-3 py-2 mb-2"
          style={{ background: "rgba(245,158,11,0.12)", color: "#92400e", border: "1px solid rgba(245,158,11,0.35)" }}
        >
          {tr("Make sure you place your face inside the frame")}
        </p>
      )}
      <div
        className="relative rounded-2xl overflow-hidden mx-auto"
        style={{ width: 320, height: 240, background: "#111" }}
      >
        {/* Mirrored (scaleX(-1)) on both layers together so the overlay box stays aligned with the visual preview. */}
        {/* ONE video element for the whole capture, zoom on or off: the camera stream is attached to it once, so the
            switches arriving late (or changing) can never leave the stream on a removed element. Off = the layer is
            just a plain box (no transform), exactly the old preview. */}
        <div
          data-face-zoom={autoZoom ? "1" : undefined} className="absolute inset-0"
          style={autoZoom ? { transformOrigin: "50% 50%", willChange: "transform" } : { transform: "none" }}
        >
          <PreviewLayers videoRef={videoRef} canvasRef={canvasRef} />
        </div>
        {GUIDE_OVAL && (
          // Dotted guide: standing so the face fills this oval gives the camera enough real pixels
          // without anyone having to judge distance. Drawn in the same fractions faceInsideGuide() checks.
          <svg
            className="absolute inset-0 w-full h-full pointer-events-none"
            viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"
          >
            {/* ONE dashed ellipse (white) with a soft dark shadow so it reads on bright and dark camera images
                alike. (An earlier version stacked a second, dark ellipse under it; the two dash patterns did not
                line up on screen and looked like a doubled line.) */}
            <ellipse
              cx="50" cy="50" rx={GUIDE.widthFraction * 50} ry={GUIDE.heightFraction * 50}
              fill="none" stroke="#fff" strokeWidth="2.5" strokeDasharray="8 6"
              vectorEffect="non-scaling-stroke"
              style={{ filter: "drop-shadow(0 0 1.5px rgba(0,0,0,0.9))" }}
            />
          </svg>
        )}
        {instruction && (
          <div
            className="absolute bottom-0 left-0 right-0 text-center text-white text-xs py-2 px-3"
            style={{ background: "rgba(0,0,0,0.6)" }}
          >
            {instruction}
          </div>
        )}
      </div>
    </div>
  );
}
