"use client";

import { useSyncExternalStore } from "react";
import { getModelLoadInfo, modelLoadingMessage, subscribeModelLoadState, type ModelLoadPhase } from "@/lib/faceApi/loadModels";

const SERVER_PHASE: ModelLoadPhase = "preparing";

/**
 * Text for the face-model loading panel that reflects what the loader is really doing: "Downloading…" only while model
 * bytes are being fetched, "Preparing…" while they initialise / warm up (including when the files came straight from
 * the browser cache). With NEXT_PUBLIC_FACE_LOADER_V2=0 it returns the original wording. English source text: the
 * caller passes it through t() so a translated wording is used where one exists.
 */
export function useModelLoadMessage(): string {
  const phase = useSyncExternalStore(subscribeModelLoadState, () => getModelLoadInfo().phase, () => SERVER_PHASE);
  return modelLoadingMessage(phase);
}
