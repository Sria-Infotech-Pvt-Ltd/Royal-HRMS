// The live-speech switch an admin turns on and off in the app (Settings -> Voice assistant), as handed to this browser
// by GET /voice/switches/. Off until loaded, and off when the request fails (config.ts isVoiceStreamingEnabled).
import { API } from "@/lib/api/endpoints";
import { createSwitchStore } from "@/lib/runtimeSwitchStore";

export interface VoiceRuntimeSwitches {
  streaming: boolean;
}

export const VOICE_SWITCHES_OFF: VoiceRuntimeSwitches = { streaming: false };

export function parseVoiceSwitches(raw: unknown): VoiceRuntimeSwitches {
  const data = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  return { streaming: data.streaming === true };
}

export const voiceSwitchStore = createSwitchStore(API.voice.switches, VOICE_SWITCHES_OFF, parseVoiceSwitches);
