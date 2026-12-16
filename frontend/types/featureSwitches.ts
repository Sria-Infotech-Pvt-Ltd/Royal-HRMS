// In-app switches for the Face ID upgrades and the AI voice assistant (Settings screens).
// Backend: apps/attendance/services_face_switches.py, apps/voice_commands/assistant_switches.py.

export type ServerCheckMode = "off" | "record" | "enforce";
export type FaceDistanceSwitch = "hd_camera" | "roi_detect" | "pixel_gate" | "auto_zoom";

/** GET/PATCH /attendance/face-capture-switches/admin/ */
export interface FaceCaptureSwitchesAdmin {
  hd_camera: boolean;
  roi_detect: boolean;
  pixel_gate: boolean;
  auto_zoom: boolean;
  server_check: ServerCheckMode;
  server_check_available: boolean;
  server_check_unavailable_reason: string;
  server_check_effective: ServerCheckMode;
  server_check_overridden_by_server: boolean;
  /** The FACE_SERVER_CROP_CHECK value when it is not off / record / enforce (so it is ignored); '' or absent = fine. */
  server_check_override_invalid?: string;
  /** record / enforce asked for by FACE_SERVER_CROP_CHECK while the check is not released (so not applied); '' or absent = fine. */
  server_check_override_locked?: string;
}

export type VoiceAssistantMode = "off" | "shadow" | "on";

/** GET/PATCH /voice/switches/admin/ */
export interface VoiceSwitchesAdmin {
  assistant_mode: VoiceAssistantMode;
  streaming: boolean;
  assistant_mode_effective: VoiceAssistantMode;
  assistant_mode_overridden_by_server: boolean;
  streaming_effective: boolean;
  streaming_overridden_by_server: boolean;
  assistant_seats: number;
}
