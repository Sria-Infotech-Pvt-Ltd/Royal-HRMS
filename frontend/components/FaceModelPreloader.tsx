"use client";

// Starts downloading + warming the face models once the dashboard has opened after login, for every employee whose
// organisation has face verification switched on - not only on pages that render the punch button. By the time
// someone clicks Punch In the models are normally already loaded and warm, so the camera opens straight away.
// Renders nothing. The timing (wait for the page load, then a few seconds, then an idle moment, so the dashboard's
// own requests get the connection first) lives in the one shared scheduler, lib/faceApi/preload.ts.
import { useEffect } from "react";
import { useFaceVerificationStatus } from "@/hooks/useFaceVerificationStatus";
import { scheduleFaceModelPreload } from "@/lib/faceApi/preload";
import { faceSwitchStore } from "@/lib/faceApi/runtimeSwitches";

export { START_DELAY_MS } from "@/lib/faceApi/preload";

export default function FaceModelPreloader() {
  const { isMandatory } = useFaceVerificationStatus({ asSignedInUser: true });

  useEffect(() => {
    if (!isMandatory) return;
    // The in-app Face ID upgrade switches too (one small request), so the first Punch In does not wait for them.
    void faceSwitchStore.load();
    return scheduleFaceModelPreload("background");
  }, [isMandatory]);

  return null;
}
