"use client";

// The consent screen in front of a Face ID registration (self-service FaceRegistrationModal and HR-witnessed
// HRFaceCaptureModal): which notice is shown, and the version of THAT notice once it is agreed - the capture hooks
// send it as consent_text_version, so the server records exactly what was on screen.
//
// If the server refuses the registration because the notice shown is out of date (its server face check was switched
// on meanwhile), requireUpdatedNotice() asks the switches again and puts the v3 notice back on screen to be agreed.
import { useCallback, useState } from "react";
import { employeeConsent, hrConsent, type ConsentNotice } from "@/lib/faceApi/consentNotice";
import { isServerCropEnabled } from "@/lib/faceApi/flowConfig";
import { faceSwitchStore, useFaceRuntimeSwitches } from "@/lib/faceApi/runtimeSwitches";

export interface ConsentStep {
  /** The notice on screen now. */
  notice: ConsentNotice;
  /** The version of the notice the person agreed to; null until they agree (the camera stays closed until then). */
  agreedVersion: string | null;
  /** The server asked for the updated notice: shown with a short explanation. */
  isOutdated: boolean;
  agree: () => void;
  requireUpdatedNotice: () => void;
}

export function useConsentStep(audience: "employee" | "hr"): ConsentStep {
  // The wording follows the server face check (v3 while it is on); re-renders once the switches are known.
  // isServerCropEnabled(undefined, ...): undefined = a build-time NEXT_PUBLIC_FACE_SERVER_CROP still wins.
  const { serverCrop } = useFaceRuntimeSwitches();
  const [agreedVersion, setAgreedVersion] = useState<string | null>(null);
  const [isOutdated, setIsOutdated] = useState(false);
  const pickNotice = audience === "hr" ? hrConsent : employeeConsent;
  const notice = pickNotice(isOutdated || isServerCropEnabled(undefined, serverCrop));
  const noticeVersion = notice.version;

  const agree = useCallback(() => setAgreedVersion(noticeVersion), [noticeVersion]);
  const requireUpdatedNotice = useCallback(() => {
    faceSwitchStore.refresh();
    setIsOutdated(true);
    setAgreedVersion(null);
  }, []);

  return { notice, agreedVersion, isOutdated, agree, requireUpdatedNotice };
}
