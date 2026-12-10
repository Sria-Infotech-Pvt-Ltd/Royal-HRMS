// The Face ID upgrade switches an admin turns on and off in the app (Settings -> Attendance Rules -> Face ID upgrades),
// as handed to this browser by GET /attendance/face-capture-switches/. All off until loaded, and off when the request
// fails. distanceConfig.ts / flowConfig.ts read them; a NEXT_PUBLIC_FACE_* value baked into the build still wins.
import { useEffect, useSyncExternalStore } from "react";
import { API } from "@/lib/api/endpoints";
import { createSwitchStore } from "@/lib/runtimeSwitchStore";

export interface FaceRuntimeSwitches {
  hdCamera: boolean;
  roiDetect: boolean;
  pixelGate: boolean;
  autoZoom: boolean;
  /** The server face check is on (record or enforce): send the face picture and show the v3 consent wording. */
  serverCrop: boolean;
  /** This person was registered under the older (v2) notice and has not yet agreed to the v3 one: the punch shows it
   *  once, before the camera (lib/faceApi/serverCheckNotice.ts). Always false while the server face check is off. */
  serverCheckNoticeNeeded: boolean;
}

export const FACE_SWITCHES_OFF: FaceRuntimeSwitches = {
  hdCamera: false, roiDetect: false, pixelGate: false, autoZoom: false, serverCrop: false, serverCheckNoticeNeeded: false,
};

export function parseFaceSwitches(raw: unknown): FaceRuntimeSwitches {
  // Only a literal true switches anything on - a missing or malformed field stays off.
  const data = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  return {
    hdCamera: data.hd_camera === true,
    roiDetect: data.roi_detect === true,
    pixelGate: data.pixel_gate === true,
    autoZoom: data.auto_zoom === true,
    serverCrop: data.server_crop === true,
    serverCheckNoticeNeeded: data.server_check_notice_needed === true,
  };
}

export const faceSwitchStore = createSwitchStore(API.attendance.faceCaptureSwitches, FACE_SWITCHES_OFF, parseFaceSwitches);

/** For components whose output depends on a switch (the auto-zoom layer, the consent wording): loads the switches
 *  once and re-renders when they change. */
export function useFaceRuntimeSwitches(): FaceRuntimeSwitches {
  useEffect(() => { void faceSwitchStore.load(); }, []);
  return useSyncExternalStore(faceSwitchStore.subscribe, faceSwitchStore.get, () => FACE_SWITCHES_OFF);
}
